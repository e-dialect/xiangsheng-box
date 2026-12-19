from datetime import timedelta
from django.contrib import admin
from django.contrib.auth.models import User
from django.test import Client, RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase
from guantou.models import Dialect
from siteconfig.models import RegionalGrant
from siteconfig.stations import root_for
from .models import Attempt, Question, Certificate


class TestWorkflow(APITestCase):
    def setUp(self):
        self.root = root_for("pxm")
        self.owner = User.objects.create_user("tester")
        self.staff = User.objects.create_user("issuer", is_staff=True)
        self.client.credentials(HTTP_X_BOX_STATION="pxm")

    def test_snapshot_and_revoke(self):
        self.assertEqual(
            self.client.post("/exams/start/", {}, format="json").status_code, 503
        )
        Question.objects.bulk_create(
            [
                Question(
                    question=f"test {i}", options=["甲", "乙"], answer=0, visible=True
                )
                for i in range(21)
            ]
        )
        data = self.client.post("/exams/start/", {}, format="json").json()
        self.assertEqual(len(data["questions"]), 20)
        self.assertNotIn("answer", data["questions"][0])
        token = data["token"]
        self.assertNotEqual(Attempt.objects.get().digest, token)
        Question.objects.update(answer=1)
        answers = {str(q["id"]): 0 for q in data["questions"]}
        self.assertEqual(
            self.client.post(
                "/exams/submit/", {"token": token, "answers": {}}, format="json"
            ).status_code,
            400,
        )
        result = self.client.post(
            "/exams/submit/", {"token": token, "answers": answers}, format="json"
        ).json()
        self.assertEqual(result["score"], 100)
        self.assertEqual(
            self.client.post("/exams/submit/", {"token": token}, format="json").json(),
            result,
        )
        self.assertFalse(Certificate.objects.exists())
        alias = self.client.post(
            "/exams/share/", {"token": token, "enabled": True}, format="json"
        ).json()["share_id"]
        self.assertNotEqual(alias, token)
        self.assertEqual(self.client.get(f"/exams/reports/{alias}/").json(), result)
        self.assertEqual(
            self.client.post(
                "/exams/resume/", {"token": alias}, format="json"
            ).status_code,
            404,
        )
        self.client.post(
            "/exams/share/", {"token": token, "enabled": False}, format="json"
        )
        self.assertEqual(self.client.get(f"/exams/reports/{alias}/").status_code, 404)

    def test_issuer_and_public_verification(self):
        model_admin = admin.site._registry[Certificate]
        request = RequestFactory().post("/admin/")
        request.user = self.staff
        self.assertFalse(model_admin.has_add_permission(request))
        RegionalGrant.objects.create(
            dialect=self.root,
            role="issuer",
            user=self.staff,
            valid_until=timezone.now() + timedelta(days=1),
            reason="测试",
        )
        self.assertTrue(model_admin.has_add_permission(request))
        cert = Certificate(
            name="测试用户",
            user=self.owner,
            place="馆",
            level=1,
            grade="甲",
            scores=[20, 20, 20, 20],
        )
        model_admin.save_model(request, cert, None, False)
        path = f"/exams/certificates/{cert.number}/"
        self.assertEqual(self.client.get(path).json()["name_masked"], "测**")
        self.assertNotIn("scores", self.client.get(path).json())
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(path).json()["scores"], cert.scores)
        cert.reason = "录入有误"
        model_admin.save_model(request, cert, None, True)
        self.assertEqual(self.client.get(path).json()["status"], "revoked")
        self.assertFalse(model_admin.has_change_permission(request, cert))

    def test_administration_requires_the_issuer_role_in_the_current_station(self):
        outside = Dialect.objects.create(name="合成站外地区", code="exam-qa-outside")
        site = Client(enforce_csrf_checks=True)
        site.force_login(self.staff)
        issue_path = reverse("admin:exams_certificate_add")
        self.assertEqual(site.get(issue_path).status_code, 403)
        RegionalGrant.objects.create(
            dialect=self.root,
            role="issuer",
            user=self.staff,
            valid_until=timezone.now() + timedelta(days=1),
            reason="合成验收",
        )
        self.assertEqual(site.get(issue_path).status_code, 200)
        fields = {
            "user": self.owner.pk,
            "name": "合成持证人",
            "place": "验收考点",
            "level": 1,
            "grade": "甲",
            "sequence": 1,
            "scores": "[20, 21, 22, 23]",
            "confirm": "on",
            "csrfmiddlewaretoken": site.cookies["csrftoken"].value,
        }
        with override_settings(
            BOX_STATION_HOSTS={"outside.example.test": "exam-outside"},
            BOX_STATION_ROOTS={
                "pxm": self.root.qualified_code,
                "exam-outside": outside.qualified_code,
            },
        ):
            response = site.post(issue_path, fields, HTTP_HOST="outside.example.test")
            self.assertEqual(response.status_code, 403)
            self.assertFalse(Certificate.objects.exists())
        self.assertEqual(site.post(issue_path, fields).status_code, 302)
        cert = Certificate.objects.get()
        self.assertEqual(cert.issuer, self.staff)
        self.assertEqual(cert.user, self.owner)
        verify_path = f"/exams/certificates/{cert.number}/"
        self.assertEqual(self.client.get(verify_path).json()["status"], "valid")
        self.assertNotIn("scores", self.client.get(verify_path).json())
        revoke_path = reverse("admin:exams_certificate_change", args=[cert.pk])
        self.assertEqual(site.get(revoke_path).status_code, 200)
        revoked = site.post(
            revoke_path,
            {
                "reason": "合成撤销验证",
                "confirm": "on",
                "csrfmiddlewaretoken": site.cookies["csrftoken"].value,
            },
        )
        self.assertEqual(revoked.status_code, 302)
        self.assertEqual(self.client.get(verify_path).json()["status"], "revoked")

    def test_historical_certificate_number_still_has_a_public_record(self):
        cert = Certificate.objects.create(
            number="PLPT9012345678",
            name="历史查验样本",
            place="历史考点",
            level=2,
            grade="甲",
            scores=[21, 22, 23, 20],
            user=self.owner,
        )
        path = f"/exams/certificates/{cert.number}/"
        public = self.client.get(path).json()
        self.assertEqual(
            set(public), {"id", "level", "status", "issued_at", "name_masked"}
        )
        self.assertEqual(public["name_masked"], "历**")
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(path).json()["name"], cert.name)
