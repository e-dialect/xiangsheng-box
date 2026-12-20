from django.test import TestCase

from guantou.models import (
    Concept,
    Dialect,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    PronunciationVariant,
    WritingForm,
)

from .models import ConceptProfile


class ConceptRegionComparisonTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.local_region = Dialect.objects.get(code="莆仙")
        cls.other_region = Dialect.objects.create(
            name="对照地区",
            code="comparison-other",
            parent=cls.local_region.parent,
        )
        cls.concept = Concept.objects.create(
            code="comparison-sample", label="示例概念", definition="公开定义"
        )
        ConceptProfile.objects.create(
            concept=cls.concept, scope=cls.local_region, public=True
        )
        local_entry, _ = cls.add_entry(
            "本地说法", cls.local_region, "本地读音", concept=cls.concept
        )
        cls.public_entry, cls.public_variant = cls.add_entry(
            "外地说法", cls.other_region, "mai⁵", concept=cls.concept
        )
        cls.public_variant.base_romanization = "mái"
        cls.public_variant.plan_version = "puxian-plan-v1"
        cls.public_variant.plan_romanization = "mái-plan"
        cls.public_variant.plan_note = "方案注记"
        cls.public_variant.ipa_context = PronunciationVariant.IPAContext.CONNECTED
        cls.public_variant.save(
            update_fields=[
                "base_romanization",
                "plan_version",
                "plan_romanization",
                "plan_note",
                "ipa_context",
            ]
        )
        cls.hidden_entry, _ = cls.add_entry(
            "隐藏说法",
            cls.other_region,
            "hidden-reading",
            concept=cls.concept,
            visible=False,
        )
        cls.pending_entry, pending_sense = cls.add_entry(
            "待审说法",
            cls.other_region,
            "pending-reading",
            concept=cls.concept,
            sense_status=EntrySense.Status.DRAFT,
        )
        cls.pending_variant = PronunciationVariant.objects.create(
            entry=cls.pending_entry,
            dialect=cls.other_region,
            ipa="pending-reading",
            status=PronunciationVariant.Status.DRAFT,
        )
        # Keep references around to confirm cross-region concept links are
        # allowed by the existing schema and exact links are required here.
        cls.local_entry = local_entry
        cls.pending_sense = pending_sense

    @classmethod
    def add_entry(
        cls,
        writing,
        dialect,
        ipa,
        *,
        concept=None,
        visible=True,
        sense_status=EntrySense.Status.REVIEWED,
    ):
        entry = Entry.objects.create(
            usage_dialect=dialect,
            visibility=visible,
            summary=f"{writing}释义",
            status=Entry.Status.REVIEWED,
        )
        EntryWriting.objects.create(
            entry=entry,
            writing=WritingForm.objects.create(text=writing),
            relation_type=EntryWriting.RelationType.PRIMARY,
            status=EntryWriting.Status.REVIEWED,
        )
        sense = EntrySense.objects.create(
            entry=entry, gloss=f"{writing}义项", status=sense_status
        )
        if concept:
            EntrySenseConcept.objects.create(
                sense=sense,
                concept=concept,
                relation_type=EntrySenseConcept.RelationType.EXACT,
            )
        variant = None
        if visible and sense_status == EntrySense.Status.REVIEWED:
            variant = PronunciationVariant.objects.create(
                entry=entry,
                dialect=dialect,
                ipa=ipa,
                status=PronunciationVariant.Status.REVIEWED,
            )
        return entry, variant or sense

    def request(self, url, **params):
        return self.client.get(
            url,
            params,
            HTTP_X_BOX_STATION="pxm",
        )

    def test_only_a_user_opened_comparison_returns_reviewed_cross_region_reads(self):
        url = f"/concepts/{self.concept.pk}/compare/"
        choices = self.request(url)
        self.assertEqual(choices.status_code, 200)
        data = choices.json()
        self.assertEqual(data["concept"], {"id": self.concept.pk, "label": "示例概念"})
        self.assertEqual(
            [item["region"]["qualified_code"] for item in data["regions"]],
            [self.other_region.qualified_code],
        )
        self.assertEqual(data["selected_region"], None)
        self.assertEqual(data["dialects"], [])

        selected = self.request(url, region=self.other_region.qualified_code)
        self.assertEqual(selected.status_code, 200)
        result = selected.json()
        self.assertEqual(result["selected_region"], self.other_region.qualified_code)
        readings = result["dialects"][0]["readings"]
        self.assertEqual(len(readings), 1)
        self.assertEqual(readings[0]["writings"], ["外地说法"])
        self.assertEqual(readings[0]["ipa"], "mai⁵")
        self.assertEqual(readings[0]["romanization"], "mái")
        self.assertEqual(readings[0]["base_romanization"], "mái")
        self.assertEqual(readings[0]["surface_romanization"], "")
        self.assertEqual(readings[0]["plan_version"], "puxian-plan-v1")
        self.assertEqual(readings[0]["plan_romanization"], "mái-plan")
        self.assertEqual(readings[0]["plan_note"], "方案注记")
        self.assertEqual(readings[0]["ipa_context"], "connected")
        serialized = str(result)
        self.assertNotIn("hidden-reading", serialized)
        self.assertNotIn("pending-reading", serialized)
        self.assertNotIn("entry_id", serialized)
        self.assertNotIn("audio_url", serialized)

    def test_unknown_concepts_and_unavailable_roots_do_not_probe_other_regions(self):
        missing = self.request("/concepts/999999/compare/")
        self.assertEqual(missing.status_code, 404)
        invalid_region = self.request(
            f"/concepts/{self.concept.pk}/compare/", region="outside.private"
        )
        self.assertEqual(invalid_region.status_code, 404)

    def test_exact_concept_links_can_cross_entry_scopes_but_unpublished_reads_cannot(
        self,
    ):
        links = EntrySenseConcept.objects.filter(concept=self.concept)
        self.assertEqual(
            set(links.values_list("sense__entry__usage_dialect_id", flat=True)),
            {self.local_region.pk, self.other_region.pk},
        )
        response = self.request(
            f"/concepts/{self.concept.pk}/compare/",
            region=self.other_region.qualified_code,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["dialects"][0]["readings"][0]["ipa"], "mai⁵")

    def test_private_and_unreviewed_target_concepts_are_not_accessible(self):
        private = Concept.objects.create(code="comparison-private", label="私有概念")
        ConceptProfile.objects.create(
            concept=private, scope=self.local_region, public=False
        )
        self.assertEqual(
            self.request(f"/concepts/{private.pk}/compare/").status_code, 404
        )
