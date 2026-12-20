from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone

from exams.models import Question
from guantou.models import Dialect
from heritage.models import Reading
from localtools.models import MaterialPack, MaterialRevision
from siteconfig.models import SiteSettings
from .capabilities import voice_files_present
from .testing import add_test_localities


@override_settings(
    BOX_STATION_ROOTS={"pxm": "闽.莆仙"},
    CITY_TTS_INTERNAL_URL="",
    CITY_TTS_SHARED_KEY="",
)
class CapabilityTests(TestCase):
    def setUp(self):
        self.root = Dialect.objects.get(code="莆仙", parent__code="闽")
        self.outside = Dialect.objects.create(code="empty", name="空范围")
        self.url = "/lexicon/capabilities/"

    def get(self, station="pxm", **params):
        response = self.client.get(self.url, params, HTTP_X_BOX_STATION=station)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def test_regional_defaults_and_all_never_widen_site_or_enable_missing_packs(self):
        item = SiteSettings.get_solo()
        item.remote_capabilities = {"article_read": False}
        item.save()
        current = self.get()
        self.assertEqual(current["dialect"]["id"], self.root.pk)
        self.assertFalse(current["hasReadingScheme"])
        self.assertFalse(current["hasCityTts"])
        self.assertFalse(current["hasArticleRead"])
        self.assertFalse(current["hasArticleWrite"])
        self.assertTrue(current["hasRewards"])
        self.assertFalse(current["hasSelfTest"])
        self.assertEqual(self.get(dialect="all"), current)
        for code in ("empty", "invalid"):
            self.assertFalse(any(self.get(dialect=code).values()))
        general = self.get(station="general", dialect="all")
        self.assertIsNone(general["dialect"])
        self.assertFalse(general["hasTtsVoices"])
        self.assertFalse(general["hasArticleRead"])
        outside = self.get(station="general", dialect="empty")
        self.assertEqual(outside.pop("dialect")["id"], self.outside.pk)
        self.assertFalse(any(outside.values()))

    def test_voice_lookup_requires_the_complete_external_manifest(self):
        request = SimpleNamespace(station_key="pxm")
        with TemporaryDirectory() as folder, self.settings(
            HINGHWA_PHONE_MODEL_DIR=folder
        ), patch("lexicon.capabilities.shutil.which", return_value="ffmpeg"):
            files = {"tokens.txt": "a" * 64, "puxian-ctc.onnx": "b" * 64}
            for name in files:
                (Path(folder) / name).touch()
            for manifest in ({}, {"tokens.txt": "a" * 64}, []):
                with patch("heritage.phone_engine.PXM_FILES", manifest):
                    self.assertFalse(voice_files_present(request))
            with patch("heritage.phone_engine.PXM_FILES", files):
                self.assertTrue(voice_files_present(request))

    def test_self_test_needs_enough_published_questions(self):
        Question.objects.bulk_create(
            [
                Question(visible=True, question=str(n), options=["甲", "乙"], answer=1)
                for n in range(20)
            ]
        )
        self.assertTrue(self.get()["hasSelfTest"])
        self.assertFalse(self.get(station="general", dialect="empty")["hasSelfTest"])

    @patch("heritage.phone_search.runtime", return_value=("synthetic", "synthetic"))
    def test_lightweight_public_revisions_and_optional_voice_probe(self, probe):
        add_test_localities()
        pack = MaterialPack.objects.create(dialect=self.root, kind="pinyin")
        code = "闽.莆仙.莆田.城里"
        self.enterContext(
            patch.dict("lexicon.capabilities.CHARACTER_SITES", {"合成地": code})
        )
        revision = MaterialRevision.objects.create(
            pack=pack,
            version="example",
            available=True,
            payload={"also_for": [code]},
            published_at=timezone.now(),
        )
        pack.active_revision = revision
        pack.save()
        Reading.objects.create(
            character="甲", ipa="test", locality="合成地", source_id=999
        )
        with patch("lexicon.capabilities.voice_files_present", return_value=True):
            current = self.get(dialect=code)
        self.assertTrue(current["hasVoiceLookup"])
        self.assertTrue(current["hasReadingScheme"])
        self.assertTrue(current["hasCharacterReadings"])
        self.assertFalse(current["hasVoiceModel"])
        probe.assert_not_called()
        self.assertTrue(self.get(dialect=code, voice=1)["hasVoiceModel"])
        self.assertFalse(self.get(dialect="闽.莆仙.仙游")["hasCharacterReadings"])
        revision.withdraw()
        self.assertFalse(self.get(dialect=code)["hasReadingScheme"])
