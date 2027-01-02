import json

from django.contrib import admin
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import RequestFactory, TestCase

from guantou.models import (
    Concept,
    Dialect,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    WritingForm,
)
from .admin import MaterialRevisionAdmin
from .kinship_review import MappingForm, prepare_mapping
from .models import MaterialPack, MaterialRevision, RegionalMaintainer
from .public import public_material
from .views import LocalToolPacks


class ReviewTests(TestCase):
    def setUp(self):
        self.editor = User.objects.create_user("point-editor", is_staff=True)
        self.root = Dialect.objects.create(name="样例", code="sample")
        self.point = Dialect.objects.create(name="东", code="east", parent=self.root)
        self.other = Dialect.objects.create(name="西", code="west", parent=self.root)
        self.pack = MaterialPack.objects.create(dialect=self.point, kind="kinship")
        self.base = MaterialRevision.objects.create(
            pack=self.pack,
            version="base",
            accent="local",
            source="fixture",
            title="kinship",
            rights="internal",
            payload={
                "schema": 1,
                "selfId": "self",
                "nodes": [
                    dict(id="self", label="我", relations={"mu": "mother"}),
                    dict(
                        id="mother",
                        label="母亲",
                        concept_code="sample-mother",
                        relations={},
                        terms=[dict(text="原称", status="missingWord")],
                    ),
                ],
            },
        )
        self.base.publish()
        self.base.refresh_from_db()
        self.entry = Entry.objects.create(
            usage_dialect=self.point, visibility=True, status="reviewed"
        )
        self.sense = EntrySense.objects.create(
            entry=self.entry, gloss="本人的母亲", status="reviewed"
        )
        self.link = EntrySenseConcept.objects.create(
            sense=self.sense,
            concept=Concept.objects.create(code="sample-mother", label="母亲"),
        )
        self.writing = EntryWriting.objects.create(
            entry=self.entry,
            writing=WritingForm.objects.create(text="新称"),
            status="reviewed",
            relation_type="primary",
        )
        self.data = dict(
            base="base",
            version="next",
            role="mother",
            sense=self.sense.pk,
            gloss=self.sense.gloss,
            text="新称",
            usage="背称",
            evidence="private-ref",
            cleared=True,
        )
        self.admin = MaterialRevisionAdmin(MaterialRevision, admin.site)

    def prepare(self, **changes):
        return prepare_mapping(
            self.base, MappingForm({**self.data, **changes}), self.editor
        )

    def public(self):
        request = RequestFactory().get(
            "/local-tools/", {"dialect": self.point.qualified_code}
        )
        request.station_scope_ids = {self.point.pk}
        return LocalToolPacks.as_view()(request).data["packs"]["kinship"]

    def test_review_draft_publish_and_restore(self):
        before = self.public()
        draft, created = self.prepare()
        self.assertTrue(created)
        self.assertEqual(self.prepare(), (draft, False))
        self.assertEqual(self.public(), before)
        draft.publish()
        current = self.public()
        terms = current["content"]["nodes"][1]["terms"]
        self.assertEqual([t["text"] for t in terms], ["原称", "新称"])
        self.assertEqual(terms[1]["sense_id"], self.sense.pk)
        self.assertEqual(terms[1]["usage"], "背称")
        self.assertNotIn("_reviewed_gloss", json.dumps(current))
        self.assertNotIn("private-ref", json.dumps(current))
        self.base.publish()
        self.assertEqual(self.public(), before)

    def test_two_drafts_based_on_same_snapshot(self):
        winner, _ = self.prepare()
        stale, _ = self.prepare(version="other")
        winner.publish()
        with self.assertRaises(ValidationError):
            stale.publish()
        self.assertEqual(self.public()["version"], "next")
        stale.refresh_from_db()
        self.assertFalse(stale.available)

    def test_withdrawal_hides_text_and_blocks_restore(self):
        draft, _ = self.prepare()
        draft.publish()
        self.entry.visibility = False
        self.entry.save()
        self.assertNotIn("新称", str(self.public()))
        self.base.publish()
        with self.assertRaises(ValidationError):
            draft.publish()

    def test_current_gloss_and_permission(self):
        for patch in [
            dict(gloss="另一义项"),
            dict(role="self"),
            dict(cleared=False),
            dict(evidence=""),
            dict(text="近似称"),
        ]:
            with self.subTest(patch=patch), self.assertRaises(ValidationError):
                self.prepare(**patch)
        draft, _ = self.prepare()
        self.sense.gloss = "已改"
        self.sense.save()
        with self.assertRaises(ValidationError):
            draft.publish()

    def test_wrong_subarea_or_nonexact_relation(self):
        self.entry.usage_dialect = self.other
        self.entry.save()
        with self.assertRaises(ValidationError):
            self.prepare()
        self.entry.usage_dialect = self.point
        self.entry.save()
        self.link.relation_type = "broader"
        self.link.save()
        with self.assertRaises(ValidationError):
            self.prepare()

    def test_no_draft_anchors_or_unreviewed_writing(self):
        for obj in [self.entry, self.sense, self.writing]:
            obj.status = "draft"
            obj.save()
            with self.subTest(obj=obj.pk), self.assertRaises(ValidationError):
                self.prepare()
            obj.status = "reviewed"
            obj.save()

    def test_admin_permission_and_receipt(self):
        request = RequestFactory().post("/", self.data)
        request.user = self.editor
        request.station_scope_ids = {self.point.pk}
        RegionalMaintainer.objects.create(user=self.editor, dialect=self.root)
        with self.assertRaises(PermissionDenied):
            self.admin.review_mapping(request, self.base.pk)
        RegionalMaintainer.objects.create(user=self.editor, dialect=self.point)
        request.station_scope_ids = {self.other.pk}
        with self.assertRaises(PermissionDenied):
            self.admin.review_mapping(request, self.base.pk)
        request.station_scope_ids = {self.point.pk}
        self.assertEqual(
            self.admin.review_mapping(request, self.base.pk).status_code, 302
        )
        draft = MaterialRevision.objects.get(pack=self.pack, version="next")
        self.assertFalse(self.admin.has_change_permission(request, draft))
        self.assertIsNone(draft.published_at)
        self.assertEqual(self.public()["version"], "base")

    def test_mail_replay_review_receipts_and_rollback(self):
        from inbox.views import Notifications
        from inbox.models import Notification
        from user.tokens import generate_token
        from utils.exceptions.types.bad_request import BadRequestException

        sender = User.objects.create_user("speaker")
        self.editor.is_superuser = True
        self.editor.save()
        another = User.objects.create_user(
            "other-reviewer", is_staff=True, is_superuser=True
        )

        def post(point):
            request = RequestFactory().post(
                "/notifications",
                data={
                    "recipients": ["-1"],
                    "kinship_dialect": self.point.qualified_code,
                    "title": "补充当地亲戚称谓",
                    "content": "另一说法，背称",
                },
                content_type="application/json",
                HTTP_AUTHORIZATION="Bearer " + generate_token(sender),
            )
            request.station_scope_ids = {point.pk}
            return json.loads(Notifications.as_view()(request).content)["notifications"]

        with self.assertRaises(BadRequestException):
            post(self.other)
        ids = post(self.point)
        self.assertEqual(set(post(self.point)), set(ids))
        letters = Notification.objects.filter(pk__in=ids, public=False)
        mail = letters.get(recipient=self.editor)
        sibling = letters.get(recipient=another)
        with self.assertRaises(ValidationError):
            self.prepare(mail=sibling.pk)
        draft, created = self.prepare(mail=mail.pk)
        self.assertTrue(created)
        self.assertEqual(self.prepare(mail=mail.pk), (draft, False))
        with self.assertRaises(ValidationError):
            prepare_mapping(
                self.base,
                MappingForm({**self.data, "mail": sibling.pk, "version": "copy"}),
                another,
            )
        draft.publish(actor=self.editor)
        draft.publish(actor=self.editor)
        self.base.publish(actor=self.editor)
        receipts = Notification.objects.filter(
            recipient=sender, verb=Notification.Verb.CURATION_REVIEW
        ).order_by("pk")
        self.assertEqual(
            [m.metadata["status"] for m in receipts],
            ["mapped", "published", "reverted"],
        )
        self.assertTrue(
            all(not m.public and "private-ref" not in m.description for m in receipts)
        )

    def test_return_is_private_and_terminal(self):
        from inbox.models import Notification
        from .kinship_review import ReturnForm, return_lead

        sender = User.objects.create_user("contributor")
        lead = Notification.objects.create(
            actor=sender,
            recipient=self.editor,
            public=False,
            metadata={"kinship_ticket": "test", "kinship_point": self.point.pk},
        )
        form = ReturnForm({"mail": lead.pk, "reason": "请补充使用地区"})
        return_lead(self.base, form, self.editor)
        with self.assertRaises(ValidationError):
            return_lead(self.base, form, self.editor)
        with self.assertRaises(ValidationError):
            self.prepare(mail=lead.pk)
        result = Notification.objects.get(recipient=sender)
        self.assertFalse(result.public)
        self.assertIn("请补充使用地区", result.description)
        self.assertEqual(self.pack.materialrevision_set.count(), 1)

    def test_sibling_points_are_not_authorized_to_publish(self):
        draft, _ = self.prepare()
        request = RequestFactory().post("/")
        request.user = self.editor
        RegionalMaintainer.objects.create(user=self.editor, dialect=self.other)
        with self.assertRaises(PermissionDenied):
            self.admin.publish(request, MaterialRevision.objects.filter(pk=draft.pk))
        self.assertEqual(self.public()["version"], "base")

    def test_paper_source_requires_reviewed_sense_before_binding(self):
        self.sense.status = "draft"
        self.sense.save()
        with self.assertRaises(ValidationError):
            self.prepare(evidence="示例纸本 1 页")
        self.sense.status = "reviewed"
        self.sense.save()
        draft, _ = self.prepare(evidence="示例纸本 1 页")
        self.assertNotIn("新称", str(self.public()))
        draft.publish()
        self.assertIn("新称", str(self.public()))
        self.assertNotIn("示例纸本", str(self.public()))
        self.base.publish()
        self.assertNotIn("新称", str(self.public()))

    def test_reference_is_labeled_and_does_not_imply_local_proof(self):
        child = Dialect.objects.create(name="村", code="village", parent=self.point)
        other = MaterialRevision.objects.create(
            pack=self.pack,
            version="reference",
            accent="local",
            source="fixture",
            title="kinship",
            rights="internal",
            payload={**self.base.payload, "allow_as_reference": True},
        )
        other.publish()
        request = RequestFactory().get(
            "/local-tools/", {"dialect": child.qualified_code}
        )
        request.station_scope_ids = {self.point.pk, child.pk}
        result = LocalToolPacks.as_view()(request).data["packs"]["kinship"]
        self.assertEqual(result["reference_dialect_code"], self.point.qualified_code)
        request.station_scope_ids = {child.pk}
        self.assertNotIn("kinship", LocalToolPacks.as_view()(request).data["packs"])

    def test_only_bound_reviewed_reading_at_exact_point(self):
        from guantou.models import PronunciationVariant

        draft, _ = self.prepare()
        draft.publish()

        def readings():
            return self.public()["content"]["nodes"][1]["terms"][1].get(
                "pronunciation_variants", []
            )

        variant = PronunciationVariant.objects.create(
            entry=self.entry,
            dialect=self.point,
            plan_romanization="sample",
            ipa="a",
            plan_version="test",
            status="reviewed",
        )
        self.assertEqual(readings(), [])
        self.sense.bound_pronunciation = variant
        self.sense.save()
        self.assertEqual([r["id"] for r in readings()], [variant.pk])
        variant.status = "draft"
        variant.save()
        self.assertEqual(readings(), [])
        variant.status = "reviewed"
        variant.dialect = self.other
        variant.save()
        self.assertEqual(readings(), [])
