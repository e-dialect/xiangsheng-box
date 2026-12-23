import os
import struct
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock, patch

from django.test import RequestFactory, SimpleTestCase, TestCase

from guantou.models import (
    Dialect,
    Entry,
    EntrySense,
    EntryWriting,
    PronunciationVariant,
    WritingForm,
)

from utils.exceptions.types.not_found import NotFoundException

from . import word_cards


def _make_sfnt(cmap_subtables, base_offset=0):
    """Build minimal valid SFNT bytes with a cmap table."""
    cmap_header = struct.pack(">HH", 0, len(cmap_subtables))
    offset = 4 + 8 * len(cmap_subtables)
    records = []
    bodies = []
    for platform_id, encoding_id, subtable in cmap_subtables:
        records.append(struct.pack(">HHI", platform_id, encoding_id, offset))
        bodies.append(subtable)
        offset += len(subtable)
    cmap_table = cmap_header + b"".join(records) + b"".join(bodies)
    sfnt_offset = base_offset + 12 + 16
    directory = struct.pack(">4sIII", b"cmap", 0, sfnt_offset, len(cmap_table))
    header = struct.pack(">4sHHHH", b"\x00\x01\x00\x00", 1, 16, 0, 0)
    return header + directory + cmap_table


def _format4_subtable(direct_segments, array_segments=None):
    """Create a cmap format 4 subtable covering BMP ranges."""
    array_segments = array_segments or []
    all_segs = sorted(
        [(s, e, d, None) for s, e, d in direct_segments]
        + [(s, e, d, glyphs) for s, e, d, glyphs in array_segments]
        + [(0xFFFF, 0xFFFF, 1, None)],
        key=lambda item: item[1],
    )
    seg_count = len(all_segs)
    end_codes = [s[1] for s in all_segs]
    start_codes = [s[0] for s in all_segs]
    deltas = [s[2] for s in all_segs]
    range_offsets = []
    glyph_words = []
    for i, (_start, _end, _delta, glyphs) in enumerate(all_segs):
        if glyphs is None:
            range_offsets.append(0)
        else:
            remaining_entries = seg_count - i
            offset_bytes = (remaining_entries + len(glyph_words)) * 2
            range_offsets.append(offset_bytes)
            glyph_words.extend(glyphs)
    length = 16 + seg_count * 8 + len(glyph_words) * 2
    parts = [
        struct.pack(">HHHHHHH", 4, length, 0, seg_count * 2, 0, 0, 0),
        struct.pack(f">{seg_count}H", *end_codes),
        struct.pack(">H", 0),
        struct.pack(f">{seg_count}H", *start_codes),
        struct.pack(f">{seg_count}h", *deltas),
        struct.pack(f">{seg_count}H", *range_offsets),
    ]
    if glyph_words:
        parts.append(struct.pack(f">{len(glyph_words)}H", *glyph_words))
    return b"".join(parts)


def _format12_subtable(groups):
    """Create a cmap format 12 subtable covering SMP/SIP ranges."""
    length = 16 + len(groups) * 12
    parts = [struct.pack(">HHIII", 12, 0, length, 0, len(groups))]
    for start_cp, end_cp, start_gid in groups:
        parts.append(struct.pack(">III", start_cp, end_cp, start_gid))
    return b"".join(parts)


def _coverage_for(path_str, chars):
    ranges = word_cards._merge_ranges([(ord(c), ord(c)) for c in chars])
    return word_cards.FontCoverage(path_str, ranges, tuple(r[0] for r in ranges))


class CmapParserAndFallbackTests(SimpleTestCase):
    def test_parse_format4_format12_and_ttc(self):
        f4 = _format4_subtable(
            direct_segments=[(0x0041, 0x0043, 1), (0x4E00, 0x4E02, 0)],
            array_segments=[(0x4D93, 0x4D94, 0, [10, 0])],
        )
        f12 = _format12_subtable([(0x24EFC, 0x24EFE, 0)])
        sfnt = _make_sfnt([(3, 1, f4), (3, 10, f12)])
        ranges = word_cards.parse_cmap_ranges(sfnt)
        cov = word_cards.FontCoverage("mem.ttf", ranges, tuple(r[0] for r in ranges))
        self.assertTrue(cov.covers("A"))
        self.assertTrue(cov.covers("䶓"))
        self.assertFalse(cov.covers(chr(0x4D94)))
        # start_gid == 0 skips start_cp (0x24EFC) while keeping 0x24EFD..0x24EFE.
        self.assertFalse(cov.covers(chr(0x24EFC)))
        self.assertTrue(cov.covers(chr(0x24EFD)))
        self.assertTrue(cov.covers(chr(0x24EFE)))

        f12_valid = _format12_subtable([(0x24EFC, 0x24EFC, 42)])
        ttc_sfnt = _make_sfnt([(0, 4, f12_valid)], base_offset=16)
        ttc = struct.pack(">4sHHI", b"ttcf", 1, 0, 1) + struct.pack(">I", 16) + ttc_sfnt
        ttc_ranges = word_cards.parse_cmap_ranges(ttc)
        ttc_cov = word_cards.FontCoverage(
            "mem.ttc", ttc_ranges, tuple(r[0] for r in ttc_ranges)
        )
        self.assertTrue(ttc_cov.covers("𤻼"))
        self.assertIsNone(word_cards.parse_cmap_ranges(b"not-a-font"))

    def test_available_fonts_priority_and_codepoints_intersection(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            primary = root / "wordcard.ttf"
            rare = root / "rare-han.ttf"
            env_font = root / "extra.ttf"
            ignored = root / "notes.txt"
            primary.write_bytes(
                _make_sfnt([(3, 1, _format4_subtable([(0x7532, 0x7533, 1)]))])
            )
            rare.write_bytes(
                _make_sfnt(
                    [
                        (3, 1, _format4_subtable([(0x4D93, 0x4D93, 1)])),
                        (3, 10, _format12_subtable([(0x24EFC, 0x24EFC, 5)])),
                    ]
                )
            )
            env_font.write_bytes(
                _make_sfnt([(3, 1, _format4_subtable([(0x0061, 0x007A, 1)]))])
            )
            ignored.write_text("nope", encoding="utf-8")
            # Restrict primary wordcard.ttf to exclude 乙 (0x7533).
            (root / "codepoints.txt").write_text("7532\n", encoding="utf-8")

            with patch.dict(
                os.environ,
                {
                    "BOX_PUBLIC_MATERIALS_DIR": tmp,
                    word_cards.FALLBACK_FONT_ENV: f"{env_font}{os.pathsep}{ignored}",
                },
                clear=False,
            ), patch.object(word_cards, "SYSTEM_FALLBACK_FONTS", ()):
                chain = word_cards.available_fonts()

            self.assertEqual(len(chain), 3)
            self.assertEqual(chain[0].path, str(primary.resolve()))
            self.assertEqual(chain[1].path, str(rare.resolve()))
            self.assertEqual(chain[2].path, str(env_font.resolve()))
            self.assertTrue(chain[0].covers("甲"))
            self.assertFalse(chain[0].covers("乙"))
            self.assertTrue(chain[1].covers("䶓"))
            self.assertTrue(chain[1].covers("𤻼"))
            self.assertFalse(chain[2].covers("甲"))
            self.assertTrue(chain[2].covers("a"))

    def test_mixed_runs_filtering_and_pinyin_alignment(self):
        primary = _coverage_for("primary.ttf", "甲乙丙丁a1234567ho k□")
        fallback = _coverage_for("fallback.ttf", "𤻼䶓")
        chain = (primary, fallback)

        # Control, format, surrogate, variation selector, and PUA characters are dropped.
        dirty = "甲\x00\u200b\u202e\ufe0f\U000e0101\ue000\ud800𤻼䶓乙"
        self.assertEqual(word_cards.readable(dirty, chain), "甲𤻼䶓乙")
        runs = word_cards.split_font_runs("甲𤻼䶓乙", chain)
        self.assertEqual(
            runs,
            [
                ("primary.ttf", "甲", False),
                ("fallback.ttf", "𤻼䶓", False),
                ("primary.ttf", "乙", False),
            ],
        )

        # Uncovered rare Han degrades single character to □ instead of truncating.
        empty_chain = (_coverage_for("basic.ttf", "甲□"),)
        self.assertEqual(word_cards.readable("𤻼甲", empty_chain), "□甲")

        card = word_cards.Card(
            brand="乡声集盒",
            location="莆田",
            headword="𤻼甲",
            plan=("ho1", "ka2"),
            gloss="测试",
            kind="",
        )
        draw = MagicMock()
        fake_font = MagicMock()
        fake_font.getlength.side_effect = lambda text: len(text) * 40
        fake_font.size = 40
        with patch.object(word_cards, "_load_font", return_value=fake_font):
            word_cards.draw_writing(draw, card, chain)

        drawn = [
            (call.args[1], call.kwargs.get("fill")) for call in draw.text.call_args_list
        ]
        texts = [item[0] for item in drawn]
        self.assertEqual(texts, ["ho1", "𤻼", "ka2", "甲"])
        xs = [call.args[0][0] for call in draw.text.call_args_list]
        # draw_runs aligns each single glyph with anchor="lm" so left edge = center - width / 2.
        self.assertEqual(round(xs[0]), round(xs[1] + 20))
        self.assertEqual(round(xs[2]), round(xs[3] + 20))


class WordCardEndpointTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.factory = RequestFactory()
        cls.station = Dialect.objects.get(code="莆仙", parent__code="闽")
        cls.writing = WritingForm.objects.create(text="𤻼甲")
        cls.entry = Entry.objects.create(
            usage_dialect=cls.station,
            summary="生僻字词义测试",
            status=Entry.Status.REVIEWED,
            visibility=True,
        )
        EntryWriting.objects.create(
            entry=cls.entry,
            writing=cls.writing,
            status="reviewed",
            relation_type=EntryWriting.RelationType.PRIMARY,
        )
        cls.sense = EntrySense.objects.create(
            entry=cls.entry,
            sense_number=1,
            gloss="生僻字词义测试",
            status=EntrySense.Status.REVIEWED,
        )
        cls.variant = PronunciationVariant.objects.create(
            entry=cls.entry,
            dialect=cls.station,
            base_romanization="ho1 ka2",
            plan_romanization="ho1 ka2",
            status=PronunciationVariant.Status.REVIEWED,
        )
        cls.private_entry = Entry.objects.create(
            usage_dialect=cls.station,
            summary="秘密",
            status=Entry.Status.REVIEWED,
            visibility=False,
        )

    def _request(self, params):
        req = self.factory.get("/lexicon/word-card.png", params)
        req.station_key = "pxm"
        return req

    def test_returns_503_when_no_fonts_exist(self):
        with patch.object(word_cards, "available_fonts", return_value=()):
            res = word_cards.word_card(
                self._request(
                    {"entry_id": str(self.entry.pk), "reading": str(self.variant.pk)}
                )
            )
        self.assertEqual(res.status_code, 503)

    def test_rejects_injected_font_or_path_parameters(self):
        res = word_cards.word_card(
            self._request({"entry_id": str(self.entry.pk), "font": "/etc/passwd"})
        )
        self.assertEqual(res.status_code, 400)

    def test_unpublished_or_only_filtered_chars_return_404(self):
        with patch.object(
            word_cards, "available_fonts", return_value=(_coverage_for("p.ttf", "甲□"),)
        ):
            with self.assertRaises(NotFoundException):
                word_cards.word_card(
                    self._request({"entry_id": str(self.private_entry.pk)})
                )

            dirty = Entry.objects.create(
                usage_dialect=self.station,
                summary="空",
                status=Entry.Status.REVIEWED,
                visibility=True,
            )
            w = WritingForm.objects.create(text="\x00\u200b\ue000")
            EntryWriting.objects.create(
                entry=dirty,
                writing=w,
                status="reviewed",
                relation_type=EntryWriting.RelationType.PRIMARY,
            )
            EntrySense.objects.create(
                entry=dirty,
                sense_number=1,
                gloss="空",
                status=EntrySense.Status.REVIEWED,
            )
            with self.assertRaises(NotFoundException):
                word_cards.word_card(self._request({"entry_id": str(dirty.pk)}))

    def test_renders_200_png_with_fallback_fonts_without_codepoints_file(self):
        with patch.dict(
            os.environ,
            {"BOX_PUBLIC_MATERIALS_DIR": "", word_cards.FALLBACK_FONT_ENV: ""},
        ):
            fonts = word_cards.available_fonts()
            if not fonts:
                self.skipTest("No system CJK font installed on host")
            res = word_cards.word_card(
                self._request(
                    {"entry_id": str(self.entry.pk), "reading": str(self.variant.pk)}
                )
            )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "image/png")
        self.assertEqual(res["Cache-Control"], "private, no-store")
        self.assertEqual(res["X-Content-Type-Options"], "nosniff")
        self.assertTrue(res.content.startswith(b"\x89PNG\r\n\x1a\n"))
