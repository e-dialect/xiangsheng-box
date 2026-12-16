from unittest.mock import patch
from urllib.parse import urlsplit

import requests
from django.core.cache import caches
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from localtools.city_speech import SUPPORT_CACHE

VERSION = "a" * 64
URL = "/local-tools/city-speech/"
CHECK_URL = "/local-tools/city-speech/check/"


def provider(body, status=200, **headers):
    response = requests.Response()
    response.status_code = status
    if isinstance(body, bytes):
        response._content = body
    else:
        import json

        response._content = json.dumps(body).encode()
    response.headers.update(headers)
    return response


def planned():
    return provider({"version": VERSION, "count": 2, "ipa": "a533 pa11"})


def spoken(version=VERSION):
    return provider(
        b"ID3audio", **{"Content-Type": "audio/mpeg", "X-Hinghwa-TTS-Version": version}
    )


@override_settings(
    CITY_TTS_INTERNAL_URL="http://voice:8080",
    CITY_TTS_SHARED_KEY="key",
    PUBLIC_BACKEND_URL="https://api.pxm.test.example.invalid",
)
class CitySpeechTests(TestCase):
    def setUp(self):
        self.client = APIClient(HTTP_HOST="api.pxm.test.example.invalid")
        caches["default"].clear()
        caches["city_speech"].clear()
        SUPPORT_CACHE.clear()

    def post(self, **kwargs):
        return self.client.post(URL, kwargs, format="json")

    @patch("localtools.city_speech.requests.post")
    def test_anonymous_preview_is_opaque_seekable_and_expires(self, post):
        post.side_effect = [planned(), spoken()]
        response = self.post(text=" 阿爸 ")
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        self.assertEqual(body["ipa"], "a533 pa11")
        self.assertEqual(body["count"], 2)
        self.assertEqual(body["expires_in"], 900)
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(
            post.call_args_list[0].kwargs["json"],
            {"text": "阿爸", "notation": "text", "style": "connected"},
        )
        self.assertEqual(post.call_args_list[1].kwargs["json"]["version"], VERSION)
        self.assertFalse(post.call_args_list[1].kwargs["allow_redirects"])
        path = urlsplit(body["url"]).path
        self.assertRegex(path, r"^/local-tools/city-speech/[0-9a-f-]{36}\.mp3$")
        self.assertEqual(self.client.get(path).content, b"ID3audio")
        self.assertEqual(self.client.head(path)["Content-Length"], "8")
        for value, payload in (
            ("bytes=0-2", b"ID3"),
            ("bytes=5-", b"dio"),
            ("bytes=-2", b"io"),
        ):
            resp = self.client.get(path, HTTP_RANGE=value)
            self.assertEqual((resp.status_code, resp.content), (206, payload))
            self.assertIn("no-store", resp["Cache-Control"])
        self.assertEqual(
            self.client.get(path, HTTP_RANGE="bytes=9-")["Content-Range"], "bytes */8"
        )
        self.assertEqual(
            self.client.get(path, HTTP_HOST="box.test.example.invalid").status_code, 404
        )
        caches["city_speech"].clear()
        self.assertEqual(self.client.get(path).status_code, 410)
        self.assertEqual(post.call_count, 2)

    @patch("localtools.city_speech.requests.post")
    def test_validation_scope_and_notation(self, post):
        for body in (
            {},
            {"text": " "},
            {"text": "月" * 257},
            {"text": "x", "notation": []},
            {"text": "字", "style": "guess"},
        ):
            self.assertEqual(self.post(**body).status_code, 400)
        self.assertEqual(
            self.client.post(
                URL, {"text": "阿爸"}, format="json", HTTP_HOST="box.test.example.invalid"
            ).status_code,
            503,
        )
        with override_settings(CITY_TTS_SHARED_KEY=""):
            self.assertEqual(self.post(text="字").status_code, 503)
        post.assert_not_called()
        for notation, term in (("pinyin", "a1 ma3"), ("ipa", "a533 pa11")):
            post.side_effect = [planned(), spoken()]
            self.assertEqual(self.post(notation=notation, text=term).status_code, 200)
            self.assertEqual(post.call_args.kwargs["json"]["style"], "citation")

    @patch("localtools.city_speech.requests.post")
    def test_missing_glyphs_are_actionable_and_provider_errors_do_not_leak(self, post):
        post.return_value = provider({"message": "缺少读音", "missing": ["𰻞"]}, 422)
        response = self.post(text="𰻞")
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json(), {"detail": "缺少读音", "missing": ["𰻞"]})
        for result in (
            [planned(), spoken("b" * 64)],
            [provider({})],
            [requests.Timeout("private-origin")],
            [provider({"message": "private-origin"}, 500)],
        ):
            post.side_effect = result
            resp = self.post(text="示例甲")
            self.assertEqual(resp.status_code, 503)
            self.assertNotIn(b"private-origin", resp.content)

    @patch("localtools.city_speech.requests.post")
    def test_support_check_plans_only_and_caches_by_exact_citation(self, post):
        post.return_value = provider(
            {"version": VERSION, "count": 2, "ipa": "tshai55 ua533"}
        )
        params = {"notation": "pinyin", "style": "citation", "text": " CAI4  gua1 "}
        response = self.client.post(CHECK_URL, params, format="json")
        self.assertEqual(response.json(), {"supported": True})
        self.assertIn("no-store", response.headers["Cache-Control"])
        self.assertEqual(
            self.client.post(
                CHECK_URL, {**params, "text": "cai4 gua1"}, format="json"
            ).json(),
            {"supported": True},
        )
        self.assertEqual(post.call_count, 1)
        self.assertTrue(post.call_args.args[0].endswith("/plan"))
        self.assertEqual(
            post.call_args.kwargs["json"],
            {"notation": "pinyin", "style": "citation", "text": "cai4 gua1"},
        )
        self.assertNotIn("url", response.json())

    @patch("localtools.city_speech.requests.post")
    def test_missing_moon_citation_is_unavailable_without_text_fallback(self, post):
        post.return_value = provider(
            {"message": "缺少读音", "missing": ["kuai21"]}, 422
        )
        params = {"notation": "pinyin", "style": "citation", "text": "ga2 na2"}
        for _ in range(2):
            self.assertEqual(
                self.client.post(CHECK_URL, params, format="json").json(),
                {"supported": False, "reason": "missing"},
            )
        self.assertEqual(post.call_count, 1)
        self.assertTrue(post.call_args.args[0].endswith("/plan"))
        self.assertEqual(post.call_args.kwargs["json"], params)

    @patch("localtools.city_speech.requests.post")
    def test_support_cache_compares_each_requested_ipa_separately(self, post):
        post.return_value = planned()
        params = {"notation": "pinyin", "style": "citation", "text": "a1 ba3"}
        self.assertEqual(
            self.client.post(
                CHECK_URL, {**params, "expected_ipa": "a533\tpa11"}, format="json"
            ).json(),
            {"supported": True},
        )
        self.assertEqual(
            self.client.post(
                CHECK_URL, {**params, "expected_ipa": "a533 pa21"}, format="json"
            ).json(),
            {"supported": False, "reason": "mismatch"},
        )
        self.assertEqual(post.call_count, 1)

    @patch("localtools.city_speech.requests.post")
    def test_exact_synthesis_rechecks_a_mismatched_plan_before_rendering(self, post):
        post.return_value = provider(
            {"version": VERSION, "count": 2, "ipa": "kue11 niaŋ13"}
        )
        response = self.post(
            notation="pinyin",
            text="ga2 na2",
            style="citation",
            exact_citation=True,
            expected_ipa="kuai21 niau13",
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["reason"], "mismatch")
        self.assertEqual(post.call_count, 1)
        self.assertTrue(post.call_args.args[0].endswith("/plan"))

    @patch("localtools.city_speech.requests.post")
    def test_check_accepts_only_public_city_citation_requests(self, post):
        params = {"notation": "pinyin", "style": "citation", "text": "ga2 na2"}
        for change in ({"notation": "text"}, {"style": "connected"}, {"text": "示例甲"}):
            self.assertEqual(
                self.client.post(
                    CHECK_URL, {**params, **change}, format="json"
                ).status_code,
                400,
            )
        self.assertEqual(
            self.client.post(
                CHECK_URL, params, format="json", HTTP_HOST="box.test.example.invalid"
            ).status_code,
            503,
        )
        post.assert_not_called()

    @patch("localtools.city_speech.requests.post")
    def test_support_check_never_caches_a_provider_outage(self, post):
        post.side_effect = [requests.Timeout(), planned()]
        params = {"notation": "pinyin", "style": "citation", "text": "a1 ba3"}
        self.assertEqual(
            self.client.post(CHECK_URL, params, format="json").status_code, 503
        )
        self.assertEqual(
            self.client.post(CHECK_URL, params, format="json").json(),
            {"supported": True},
        )
        self.assertEqual(post.call_count, 2)

    @patch("localtools.city_speech.requests.post")
    def test_match_is_rendered_only_when_the_listener_requests_it(self, post):
        cai_gua = provider({"version": VERSION, "count": 2, "ipa": "tshai55 ua533"})
        post.side_effect = [cai_gua, cai_gua, spoken()]
        payload = {"notation": "pinyin", "style": "citation", "text": "cai4 gua1"}
        check = self.client.post(CHECK_URL, payload, format="json")
        self.assertEqual(check.json(), {"supported": True})
        self.assertEqual(post.call_count, 1)
        audio = self.post(**payload, exact_citation=True)
        self.assertEqual(audio.status_code, 200, audio.content)
        self.assertEqual(audio.json()["ipa"], "tshai55 ua533")
        self.assertEqual(
            [call.args[0].rsplit("/", 1)[1] for call in post.call_args_list],
            ["plan", "plan", "speak"],
        )
        self.assertEqual(post.call_args.kwargs["json"], {**payload, "version": VERSION})

    @patch("localtools.city_speech.requests.post")
    def test_exact_connected_observation_checked_before_speaking_without_new_sandhi(
        self, post
    ):
        ipa = "tsʰai55 ua533"
        data = dict(
            notation="ipa", style="citation", text=ipa, expected_ipa=ipa, exact_ipa=True
        )
        plan = provider({"version": VERSION, "count": 2, "ipa": ipa})
        changed = provider({"version": VERSION, "count": 2, "ipa": "tsʰai42 kua533"})
        post.side_effect = [plan, changed, plan, spoken()]
        self.assertEqual(
            self.client.post(CHECK_URL, data, format="json").json(), {"supported": True}
        )
        refused = self.post(**data)
        self.assertEqual(refused.status_code, 422)
        self.assertEqual(refused.json()["reason"], "mismatch")
        self.assertEqual(post.call_count, 2)
        accepted = self.post(**data)
        self.assertEqual(accepted.status_code, 200, accepted.content)
        self.assertEqual(accepted.json()["ipa"], ipa)
        self.assertEqual(
            post.call_args.kwargs["json"],
            {"notation": "ipa", "style": "citation", "text": ipa, "version": VERSION},
        )

    @patch("localtools.city_speech.requests.post")
    def test_exact_source_ipa_accepts_superscripts_without_changing_the_contour(
        self, post
    ):
        ipa = "ŋø¹³tʰiŋ⁵³³"
        post.side_effect = [
            provider({"version": VERSION, "ipa": "ŋø13 tʰiŋ533", "count": 2}),
            spoken(),
        ]
        response = self.post(
            notation="ipa", style="citation", text=ipa, exact_ipa=True, expected_ipa=ipa
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(post.call_args_list[0].kwargs["json"]["text"], "ŋø13 tʰiŋ533")
        post.side_effect = [
            provider({"version": VERSION, "ipa": "ŋø24 tʰiŋ533", "count": 2})
        ]
        refused = self.post(
            notation="ipa", style="citation", text=ipa, exact_ipa=True, expected_ipa=ipa
        )
        self.assertEqual(refused.json()["reason"], "mismatch")
        self.assertEqual(post.call_count, 3)

    @patch("localtools.city_speech.requests.post")
    def test_no_mixed_or_unpaired_ipa_mode(self, post):
        data = dict(
            notation="ipa",
            style="citation",
            text="kuai21 niau13",
            expected_ipa="kuai21 niau13",
            exact_ipa=True,
        )
        for updates in (
            {"expected_ipa": ""},
            {"text": "kuai13 niau13"},
            {"notation": "pinyin"},
            {"exact_citation": True},
            {"style": "connected"},
            {"exact_ipa": "true"},
            {"text": "示例甲", "expected_ipa": "示例甲"},
        ):
            invalid = {**data, **updates}
            self.assertEqual(self.post(**invalid).status_code, 400)
            self.assertEqual(
                self.client.post(CHECK_URL, invalid, format="json").status_code, 400
            )
        post.assert_not_called()
