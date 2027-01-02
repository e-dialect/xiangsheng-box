from unittest.mock import patch
from urllib.parse import urlsplit

import requests
from django.core.cache import caches
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from guantou.models import (
    Dialect,
    Entry,
    EntrySense,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    PronunciationVariant,
    WritingForm,
)
from heritage.models import Reading
from lexicon.models import DictionaryEdition, SourceRecord
from lexicon.sources import DICTIONARY, LITERARY
from lexicon.testing import add_test_localities, use_test_rules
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
        add_test_localities()
        use_test_rules(self)
        self.client = APIClient(HTTP_HOST="api.pxm.test.example.invalid")
        caches["default"].clear()
        caches["city_speech"].clear()
        SUPPORT_CACHE.clear()

    def post(self, **kwargs):
        return self.client.post(URL, kwargs, format="json")

    def _micro_book(self):
        point = Dialect.objects.get(code="城里", parent__code="莆田")
        root = parent = point.parent.parent
        for code in ["洋面", "城里", "荔城"]:
            parent = Dialect.objects.create(code=code, name=code, parent=parent)
        point.parent = parent
        point.aliases = ["闽.莆仙.莆田.城里"]
        point.save()
        edition = DictionaryEdition.objects.create(
            edition="register",
            source=LITERARY,
            public=True,
            scope=root,
        )
        for i, (char, sound, plain) in enumerate(
            [("大", "tai11", "tua11"), ("学", "haʔ4", "o13")]
        ):
            Reading.objects.create(
                source_id=201 + i,
                character=char,
                ipa=plain,
                reading_type="白",
                locality="莆田 城里",
            )
            entry = Entry.objects.create(
                summary=char, usage_dialect=root, status="reviewed"
            )
            EntryWriting.objects.create(
                entry=entry,
                writing=WritingForm.objects.create(text=char),
                relation_type="primary",
                status="reviewed",
            )
            EntrySense.objects.create(entry=entry, gloss=char, status="reviewed")
            spelling = ("dai5", "ha7")[i]
            variant = PronunciationVariant.objects.create(
                surface_romanization=spelling,
                entry=entry,
                dialect=parent,
                ipa=sound,
                ipa_context="citation",
                status="reviewed",
                reading_type="literary",
            )
            evidence = EvidenceRecord.objects.create(
                source_type="book",
                original_gloss=char,
                original_writing=char,
                original_pronunciation=spelling,
            )
            SourceRecord.objects.create(
                edition=edition,
                entry=entry,
                evidence=evidence,
                source_key=f"fixture-{i}",
                raw={"文白读": "文", "方言拼音": spelling},
                headword=char,
                kind="reading",
            )
            EvidenceLink.objects.create(
                evidence=evidence, pronunciation_variant=variant
            )
        return point, edition

    @patch("localtools.city_speech.requests.post")
    def test_city_literary_pair_uses_checked_join_only_for_connected_text(self, post):
        self._micro_book()
        for style, sound in [("connected", "tai11 aʔ4"), ("citation", "tai11 haʔ4")]:
            post.reset_mock()
            plan = provider({"version": VERSION, "ipa": sound, "count": 2})
            post.side_effect = [plan, plan, spoken()]
            args = dict(text="大学", notation="text", style=style)
            check = self.client.post(
                CHECK_URL, {**args, "include_plan": True}, format="json"
            )
            self.assertEqual(check.json()["ipa"], sound)
            r = self.post(**args)
            self.assertEqual(r.status_code, 200, r.content)
            self.assertEqual(r.json()["literary_fallback"], ["大", "学"])
            self.assertEqual(bool(r.json()["connected_rule"]), style == "connected")
            self.assertEqual(
                post.call_args.kwargs["json"],
                dict(notation="ipa", style=style, text=sound, version=VERSION),
            )

    @patch("localtools.city_speech.requests.post")
    def test_local_join_retries_the_same_ipa_only_after_a_plan_miss(self, post):
        self._micro_book()
        sound = "tai11 aʔ4"
        exact = provider({"version": VERSION, "ipa": sound, "count": 2})
        changed = provider({"version": VERSION, "ipa": "tai11 haʔ4", "count": 2})
        incomplete = provider({"version": VERSION, "ipa": sound, "count": 1})
        for miss in (provider({}, 422), changed, incomplete):
            post.reset_mock()
            post.side_effect = [miss, exact, miss, exact, spoken()]
            check = self.client.post(
                CHECK_URL, {"text": "大学", "include_plan": True}, format="json"
            )
            self.assertTrue(check.json()["supported"], check.content)
            self.assertEqual(check.json()["ipa"], sound)
            result = self.post(text="大学")
            self.assertEqual(result.status_code, 200, result.content)
            self.assertEqual(result.json()["ipa"], sound)
            self.assertEqual(result.json()["connected_rule"], "city-open-h-57")
            compact = dict(text=sound, notation="ipa", style="connected")
            verbatim = {**compact, "style": "citation"}
            self.assertEqual(
                [call.kwargs["json"] for call in post.call_args_list],
                [
                    compact,
                    verbatim,
                    compact,
                    verbatim,
                    {**verbatim, "version": VERSION},
                ],
            )
        post.reset_mock()
        post.side_effect = [changed, incomplete]
        result = self.post(text="大学")
        self.assertEqual(result.status_code, 422)
        self.assertEqual(result.json()["reason"], "mismatch")
        self.assertEqual(post.call_count, 2)

    @patch("localtools.city_speech.requests.post")
    def test_precomputed_colloquial_tokens_render_verbatim(self, post):
        for i, (char, ipa) in enumerate([("甲", "a533"), ("乙", "pa11")]):
            Reading.objects.create(
                source_id=201 + i,
                character=char,
                ipa=ipa,
                reading_type="白",
                locality="莆田 城里",
            )
        post.side_effect = [planned(), spoken()]
        response = self.post(text="甲乙")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["literary_fallback"], [])
        payload = dict(text="a533 pa11", notation="ipa", style="citation")
        self.assertEqual(
            [call.kwargs["json"] for call in post.call_args_list],
            [payload, {**payload, "version": VERSION}],
        )

    def test_moved_point_protects_whole_words_single_and_private_book(self):
        from .synthesis_plan import automatic_reading

        _, edition = self._micro_book()

        def plan(text, code="闽.莆仙.莆田.城里"):
            return automatic_reading(
                text,
                code,
                ("莆田 城里",),
                "connected",
                native_word=lambda *_: "",
            )

        self.assertIsNone(plan("大"))
        self.assertEqual(plan("大学", "闽.莆仙.仙游.城关").ipa, "tua11 o13")
        self.assertFalse(plan("大，学").connected_rule)
        edition.public = False
        edition.save()
        self.assertIsNone(plan("学大"))

    def test_city_book_readings_require_current_public_evidence(self):
        from .synthesis_plan import _city_book_letters

        point, edition = self._micro_book()
        source = edition.records.get(headword="大")
        link = source.evidence.claim_links.get()

        def rows():
            return _city_book_letters({"大"}, point)

        self.assertEqual(rows()["大"], [("tai11", True)])
        scope = {point.pk, point.parent_id, edition.scope_id}
        self.assertTrue(_city_book_letters({"大"}, point, scope))
        for pk in scope:
            self.assertFalse(_city_book_letters({"大"}, point, scope - {pk}))
        link.pronunciation_variant.surface_romanization = "other"
        link.pronunciation_variant.save()
        self.assertFalse(rows())
        link.pronunciation_variant.surface_romanization = "dai5"
        link.pronunciation_variant.save()
        self.assertTrue(rows())
        source.entry.senses.update(gloss="其他释义")
        self.assertFalse(rows())
        source.entry.senses.update(gloss="大")
        source.entry.entry_writings.update(is_current=False)
        self.assertFalse(rows())
        source.entry.entry_writings.update(is_current=True)
        self.assertTrue(rows())
        EvidenceLink.objects.create(
            evidence=source.evidence,
            pronunciation_variant=link.pronunciation_variant,
            relation_type="disputes",
        )
        self.assertFalse(rows())

    @patch("localtools.city_speech.requests.post")
    def test_moved_point_prefers_real_reviewed_word_query(self, post):
        point, _ = self._micro_book()
        entry = Entry.objects.create(
            usage_dialect=point, summary="口语", status="reviewed"
        )
        EntryWriting.objects.create(
            entry=entry,
            writing=WritingForm.objects.create(text="大学"),
            relation_type="primary",
            status="reviewed",
        )
        variant = PronunciationVariant.objects.create(
            entry=entry,
            dialect=point,
            status="reviewed",
            ipa_context="connected",
            reading_type="colloquial",
            ipa="tua11 o13",
        )
        for register, sound in [("colloquial", "tua11 o13"), ("general", "tua11 aʔ4")]:
            variant.reading_type = register
            variant.ipa = sound
            variant.save()
            post.reset_mock()
            plan = provider({"version": VERSION, "ipa": sound, "count": 2})
            post.side_effect = [plan, plan, spoken()]
            args = dict(text="大学", notation="text", style="connected")
            check = self.client.post(
                CHECK_URL, {**args, "include_plan": True}, format="json"
            )
            self.assertEqual(
                post.call_args.kwargs["json"],
                dict(text=sound, notation="ipa", style="citation"),
            )
            self.assertEqual(check.json()["reading_strategy"], "whole_word")
            result = self.post(**args)
            self.assertEqual(result.status_code, 200, result.content)
            self.assertEqual(result.json()["reading_strategy"], "whole_word")
            self.assertEqual(
                post.call_args.kwargs["json"],
                dict(text=sound, notation="ipa", style="citation", version=VERSION),
            )
        PronunciationVariant.objects.create(
            entry=entry,
            dialect=point,
            status="reviewed",
            ipa_context="connected",
            reading_type="colloquial",
            ipa="tua11 o13",
        )
        post.reset_mock()
        response = self.post(**args)
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["reason"], "ambiguous")
        post.assert_not_called()
        entry.visibility = False
        entry.save()
        post.side_effect = [
            provider({"version": VERSION, "ipa": "tai11 aʔ4", "count": 2}),
            spoken(),
        ]
        self.assertEqual(self.post(**args).json()["ipa"], "tai11 aʔ4")

    @patch("localtools.city_speech.requests.post")
    def test_uses_literary_fallback_only_after_the_attested_word(self, post):
        point = Dialect.objects.get(code="城里", parent__code="莆田")
        entry = Entry.objects.create(summary="组词测试", usage_dialect=point)
        EntryWriting.objects.create(
            entry=entry,
            writing=WritingForm.objects.create(text="甲乙"),
            relation_type="primary",
            status="reviewed",
        )
        variant = PronunciationVariant.objects.create(
            entry=entry,
            dialect=point,
            ipa="a533 pa11",
            ipa_context="connected",
            status="reviewed",
        )
        evidence = EvidenceRecord.objects.create(source_type="book")
        edition = DictionaryEdition.objects.create(
            edition="synthesis-test",
            source=DICTIONARY,
            public=True,
            scope=point,
        )
        SourceRecord.objects.create(
            edition=edition,
            entry=entry,
            evidence=evidence,
            source_key="synthesis-fixture",
            raw={"莆田IPA": "a533 pa11"},
            headword="甲乙",
            kind="entry",
        )
        EvidenceLink.objects.create(evidence=evidence, pronunciation_variant=variant)
        for id, character, ipa, register, locality in (
            (201, "甲", "ka44", "文读", "莆田 城里"),
            (202, "丙", "ki44", "文读", "莆田 城里"),
            (203, "丙", "pi44", "colloquial", "莆田 城里"),
            (204, "丙", "ti544", "literary", "仙游 城关"),
        ):
            Reading.objects.create(
                source_id=id,
                character=character,
                ipa=ipa,
                locality=locality,
                reading_type=register,
            )
        post.side_effect = [planned(), spoken()]
        response = self.post(text="甲乙")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(post.call_args_list[0].kwargs["json"]["notation"], "text")
        self.assertNotIn("reading_strategy", response.json())
        post.reset_mock()
        post.side_effect = [
            provider({"version": VERSION, "ipa": "a533 pa11 ki44", "count": 3}),
            spoken(),
        ]
        response = self.post(text="甲乙丙")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["literary_fallback"], ["丙"])
        self.assertEqual(
            post.call_args_list[0].kwargs["json"],
            {
                "notation": "ipa",
                "style": "citation",
                "text": "a533 pa11 ki44",
            },
        )

    @patch("localtools.city_speech.requests.post")
    def test_ambiguous_literary_sounds_do_not_fall_through_to_colloquial(self, post):
        for id, ipa, register in (
            (201, "ki44", "literary"),
            (202, "pi44", "文"),
            (203, "ti44", "白读"),
        ):
            Reading.objects.create(
                source_id=id,
                character="丙",
                ipa=ipa,
                locality="莆田 城里",
                reading_type=register,
            )
        response = self.post(text="丙")
        self.assertEqual(response.status_code, 422, response.content)
        self.assertEqual(response.json()["reason"], "ambiguous")
        self.assertEqual(response.json()["missing"], ["丙"])
        post.assert_not_called()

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
                URL,
                {"text": "阿爸"},
                format="json",
                HTTP_HOST="box.test.example.invalid",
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

    @patch("localtools.city_speech.uuid4")
    @patch("localtools.city_speech.requests.post")
    def test_text_check_uses_the_selected_plan_without_speaking(self, post, ticket):
        post.return_value = planned()
        for style in ("citation", "connected"):
            params = dict(notation="text", style=style, text="甲乙")
            response = self.client.post(
                CHECK_URL, {**params, "include_plan": True}, format="json"
            )
            self.assertEqual(
                response.json(), {"supported": True, "ipa": "a533 pa11", "count": 2}
            )
            self.assertIn("no-store", response.headers["Cache-Control"])
            self.assertEqual(post.call_args.kwargs["json"], params)
        self.assertEqual(post.call_count, 2)
        self.assertTrue(all(c.args[0].endswith("/plan") for c in post.call_args_list))
        ticket.assert_not_called()

    @patch("localtools.city_speech.requests.post")
    def test_full_check_keeps_exact_ipa_and_service_failures_unavailable(self, post):
        data = dict(
            text="a1 ba3",
            notation="pinyin",
            exact_citation=True,
            expected_ipa="a533 pa21",
            include_plan=True,
        )
        post.side_effect = [planned(), requests.Timeout(), provider({}, 403)]
        for status in (200, 503, 503):
            response = self.client.post(CHECK_URL, data, format="json")
            self.assertEqual(response.status_code, status)
            self.assertFalse(response.json().get("supported"))
        self.assertTrue(all(c.args[0].endswith("/plan") for c in post.call_args_list))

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
            {"message": "缺少读音", "missing": ["puai21"]}, 422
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
            {"version": VERSION, "count": 2, "ipa": "pue11 niaŋ13"}
        )
        response = self.post(
            notation="pinyin",
            text="ga2 na2",
            style="citation",
            exact_citation=True,
            expected_ipa="puai21 tiau13",
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["reason"], "mismatch")
        self.assertEqual(post.call_count, 1)
        self.assertTrue(post.call_args.args[0].endswith("/plan"))

    @patch("localtools.city_speech.requests.post")
    def test_check_accepts_only_public_city_citation_requests(self, post):
        params = {"notation": "pinyin", "style": "citation", "text": "ga2 na2"}
        for change in (
            {"notation": "text"},
            {"style": "connected"},
            {"text": "示例甲"},
        ):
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
            text="puai21 tiau13",
            expected_ipa="puai21 tiau13",
            exact_ipa=True,
        )
        for updates in (
            {"expected_ipa": ""},
            {"text": "puai13 tiau13"},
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

    def make_jmch(self, word, plan, ipa):
        from guantou.reading_scheme import VERSION as PLAN
        from lexicon.reading_plans import JMCH_NOTE
        from lexicon.sources import JMCH

        point = Dialect.objects.get(code="城里", parent__code="莆田")
        entry = Entry.objects.create(
            summary="校对用", usage_dialect=point, visibility=True
        )
        evidence = EvidenceRecord.objects.create(source_type="book")
        edition = DictionaryEdition.objects.create(
            source=JMCH, edition="sample", scope=point, public=True
        )
        source = SourceRecord.objects.create(
            edition=edition,
            evidence=evidence,
            entry=entry,
            raw={"ipa": ipa, "py": plan.replace(" ", "")},
            headword=word,
            source_key="test",
            kind="entry",
        )
        variant = PronunciationVariant.objects.create(
            entry=entry,
            dialect=point,
            ipa=ipa,
            ipa_context="citation" if len(word) == 1 else "connected",
            status="reviewed",
            usage_note=JMCH_NOTE,
            plan_version=PLAN,
            plan_romanization=plan,
            base_romanization=source.raw["py"],
        )
        EvidenceLink.objects.create(evidence=evidence, pronunciation_variant=variant)
        return source, {"variant_id": variant.pk, "writing": word, "spelling": plan}

    @patch("localtools.city_speech.requests.post")
    def test_city_conversion_rechecks_original_before_using_cached_plan_or_speech(
        self, post
    ):
        source, ref = self.make_jmch("甲乙", "buai2 diao2", "puai21tiau13")
        original = "puai21 tiau13"
        target = "pue11 tieu13"
        args = dict(
            notation="ipa",
            style="citation",
            text=original,
            expected_ipa=original,
            exact_ipa=True,
            reference=ref,
        )
        plan = provider({"ipa": target, "version": VERSION, "count": 2})
        miss = provider({}, 422)
        post.side_effect = [miss, plan, miss, plan, spoken()]
        checked = self.client.post(CHECK_URL, args, format="json").json()
        self.assertEqual(
            checked, dict(supported=True, source_ipa=original, city_ipa=target)
        )
        audio = self.post(**args).json()
        self.assertEqual(
            (audio["source_ipa"], audio["city_ipa"], audio["ipa"]),
            (original, target, target),
        )
        for call in post.call_args_list:
            self.assertNotIn("reference", call.kwargs["json"])
        self.assertEqual(post.call_args_list[-1].kwargs["json"]["text"], target)
        post.reset_mock()
        source.raw["py"] = "buai2diao4"
        source.save(update_fields=["raw"])
        self.assertEqual(
            self.client.post(CHECK_URL, args, format="json").json()["reason"],
            "source_conflict",
        )
        self.assertEqual(self.post(**args).status_code, 422)
        source.edition.public = False
        source.edition.save(update_fields=["public"])
        self.assertEqual(self.post(**args).status_code, 422)
        post.assert_not_called()

    @patch("localtools.city_speech.requests.post")
    def test_jmch_single_tone_is_not_a_global_ipa_replacement(self, post):
        _, ref = self.make_jmch("甲", "ba5", "pa21")
        args = dict(
            notation="pinyin",
            text="ba5",
            style="citation",
            exact_citation=True,
            expected_ipa="pa21",
        )
        post.return_value = provider({"ipa": "pa11", "version": VERSION, "count": 1})
        checked = self.client.post(
            CHECK_URL, {**args, "reference": ref, "include_plan": True}, format="json"
        ).json()
        self.assertEqual(checked["city_ipa"], "pa11")
        self.assertEqual(checked["source_ipa"], "pa21")
        self.assertEqual(self.post(**args).status_code, 422)
        self.assertEqual(
            self.post(**args, reference={**ref, "writing": "乙"}).status_code, 422
        )
        self.assertEqual(
            self.post(**args, reference={**ref, "variant_id": True}).status_code, 422
        )

    @patch("localtools.city_speech.requests.post")
    def test_native_miss_uses_only_unique_verified_city_word(self, post):
        self.make_jmch("甲乙", "buai2 diao2", "puai21tiau13")
        target = "pue11 tieu13"
        plan = provider({"ipa": target, "count": 2, "version": VERSION})
        miss = provider({"missing": ["甲乙"]}, 422)
        post.side_effect = [miss, plan, miss, plan, spoken(), miss]
        checked = self.client.post(
            CHECK_URL, dict(text="甲乙", include_plan=True), format="json"
        ).json()
        self.assertEqual(checked["city_ipa"], target)
        self.assertEqual(self.post(text="甲乙").json()["ipa"], target)
        self.assertEqual(self.post(text="甲乙", style="citation").status_code, 422)
        self.assertEqual(
            [call.kwargs["json"]["text"] for call in post.call_args_list],
            ["甲乙", target, "甲乙", target, target, "甲乙"],
        )

    @patch("localtools.city_speech.requests.post")
    def test_reviewed_plan_repair_rechecks_the_unchanged_raw_columns(self, post):
        source, ref = self.make_jmch("甲", "ba5", "pa21")
        source.raw["py"] = "ba21"
        source.save(update_fields=["raw"])
        variants = PronunciationVariant.objects.filter(pk=ref["variant_id"])
        variants.update(base_romanization="ba21", plan_version="pxm-jmch-repair-v1")
        post.return_value = provider({"ipa": "pa11", "version": VERSION, "count": 1})
        args = dict(
            reference=ref,
            notation="pinyin",
            text="ba5",
            style="citation",
            expected_ipa="pa21",
        )
        self.assertEqual(
            self.client.post(CHECK_URL, args, format="json").json()["city_ipa"], "pa11"
        )
        for fields in (
            {"base_romanization": ""},
            {"ipa": "pa11"},
            {"status": "draft"},
            {"plan_version": "other"},
            {"plan_romanization": "ba4"},
        ):
            with self.subTest(fields=fields):
                previous = variants.values(*fields).get()
                variants.update(**fields)
                self.assertEqual(
                    self.client.post(CHECK_URL, args, format="json").json()["reason"],
                    "source_conflict",
                )
                variants.update(**previous)
        post.assert_called_once()
