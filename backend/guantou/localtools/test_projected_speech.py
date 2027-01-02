import io
import wave
from unittest.mock import patch
from urllib.parse import urlsplit

from django.test import TestCase, override_settings
from rest_framework.test import APIClient


@override_settings(PUBLIC_BACKEND_URL="https://api.pxm.test.example.invalid")
class ProjectedSpeechTests(TestCase):
    url = "/local-tools/accent-speech/"
    payload = {
        "site": "projection-demo",
        "dialect_code": "闽.莆仙.示例片.乙区",
        "notation": "ipa",
        "style": "citation",
        "text": "te35",
        "expected_ipa": "te35",
    }

    def setUp(self):
        rules = {
            "projection-demo": {
                "station": "pxm",
                "target": "闽.莆仙.示例片.乙区",
                "basis": "虚构规则 v1",
                "ipa": "te35",
            }
        }
        self.enterContext(patch("localtools.accent_speech.PROJECTIONS", rules))
        self.client = APIClient(HTTP_HOST="api.pxm.test.example.invalid")

    def test_projected_citation_and_playable_wav(self):
        check = self.client.post(self.url + "check/", self.payload, format="json")
        self.assertEqual(check.json(), {"supported": True, "ipa": "te35", "count": 1})
        response = self.client.post(self.url, self.payload, format="json")
        self.assertEqual(response.status_code, 200)
        preview = response.json()
        self.assertEqual(preview["ipa"], "te35")
        self.assertEqual(preview["evidence_type"], "rule_projection")
        self.assertEqual(preview["audio_type"], "parametric_approximation")
        self.assertIs(preview["human_verified"], False)
        path = urlsplit(preview["url"]).path
        playback = self.client.get(path)
        self.assertEqual(playback.status_code, 200)
        with wave.open(io.BytesIO(playback.content)) as sound:
            self.assertEqual(sound.getframerate(), 16000)
            self.assertGreater(sound.getnframes(), 4000)
            self.assertTrue(any(sound.readframes(sound.getnframes())))
        self.assertEqual(APIClient().get(path).status_code, 404)

    def test_another_station_profile_cannot_enable_the_voice(self):
        rule = {
            "station": "other",
            "target": self.payload["dialect_code"],
            "ipa": "te35",
            "basis": "demo",
        }
        with patch("localtools.accent_speech.PROJECTIONS", {"projection-demo": rule}):
            result = self.client.post(self.url + "check/", self.payload, format="json")
        self.assertFalse(result.json()["supported"])

    def test_only_projected_scope_and_checked_ipa_are_allowed(self):
        for patch in (
            {"dialect_code": "闽.莆仙.示例片.乙区.乙点"},
            {"style": "connected"},
            {"site": "projection-unknown"},
            {"notation": "text"},
            {"expected_ipa": ""},
            {"text": "ta13", "expected_ipa": "ta13"},
        ):
            response = self.client.post(
                self.url, {**self.payload, **patch}, format="json"
            )
            self.assertEqual(response.status_code, 422)
        result = APIClient().post(self.url, self.payload, format="json")
        self.assertEqual(result.status_code, 404)
