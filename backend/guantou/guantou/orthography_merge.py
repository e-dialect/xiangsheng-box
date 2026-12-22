"""Conservative rehearsal of a human decision. No clustering or type inference."""

import hashlib
import json
import re
import unicodedata

from django.conf import settings
from django.contrib.auth.models import User
from django.db import connection
from django.db.models import Q
from rest_framework.exceptions import ValidationError

from lexicon.models import DictionaryEdition, SourceRecord

from .models import (
    Concept,
    CurationAction,
    Dialect,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    LegacyImportRecord,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
    UsageAttestation,
    WritingForm,
)
from .v2_governance import perform_curation_action
from .v2_permissions import is_lexical_curator

SCHEMA = "orthography-confirmations/v1"
RECEIPT = "orthography_rehearsal_v1"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def require_synthetic():
    require(
        settings.ENVIRONMENT in ("test", "development")
        and connection.vendor == "sqlite"
        and connection.creation.is_in_memory_db(str(connection.settings_dict["NAME"])),
        "实写限本地合成内存库",
    )
    with connection.cursor() as cursor:
        cursor.execute("PRAGMA database_list")
        require(all(not path for _, _, path in cursor.fetchall()), "禁止写入持久库")


def check_id(value):
    require(type(value) is int and 0 < value < 2**63, "需要正整数编号")


def digest(value):
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(encoded.encode()).hexdigest()


def slots(text):
    """Keep compatibility ideographs and IVS intact, count base glyphs only."""
    n = 0
    can_vary = False
    for c in text:
        if "\ufe00" <= c <= "\ufe0f" or "\U000e0100" <= c <= "\U000e01ef":
            require(can_vary, "异体选择符位置异常")
            can_vary = False
        else:
            require(
                c in "□〇"
                or unicodedata.name(c, "").startswith(
                    ("CJK UNIFIED IDEOGRAPH-", "CJK COMPATIBILITY IDEOGRAPH-")
                ),
                "写法包含未支持的符号",
            )
            n += 1
            can_vary = c not in "□〇"
    require(n, "空写法")
    return n


def fully_toned(value, count):
    # No tone stripping or cross-notation inference. Accept only unambiguous
    # segment + tone units whose number agrees with the attested headword.
    value = value.strip()
    if (value[:1], value[-1:]) in (("/", "/"), ("[", "]")):
        value = value[1:-1]
    parts = re.split(r"([0-9⁰¹²³⁴⁵⁶⁷⁸⁹˩˨˧˦˥]+)", value)
    if len(parts) != count * 2 + 1 or parts[-1]:
        return False
    for part in parts[:-1:2]:
        segment = part.lstrip(" .")
        if not segment or not all(unicodedata.category(c)[0] in "LM" for c in segment):
            return False
    return True


class Cluster:
    """Read the same dependency closure before review, on execution and replay."""

    def __init__(self, entry_ids, primary_id):
        check_id(primary_id)
        require(isinstance(entry_ids, list) and len(entry_ids) >= 2, "至少两个词条")
        for pk in entry_ids:
            check_id(pk)
        require(
            len(set(entry_ids)) == len(entry_ids) and primary_id in entry_ids,
            "编号重复或主条缺失",
        )
        self.ids = sorted(entry_ids)
        self.primary = primary_id
        self.sources = [pk for pk in self.ids if pk != primary_id]
        self.rows = {}
        entries = self.load(Entry, pk__in=self.ids)
        require(len(entries) == len(self.ids), "词条不存在")
        self.load(Dialect, pk__in={e["usage_dialect_id"] for e in entries})
        writings = self.load(EntryWriting, entry_id__in=self.ids)
        self.load(WritingForm, pk__in={w["writing_id"] for w in writings})
        self.load(EntrySense, entry_id__in=self.ids)
        concepts = self.load(EntrySenseConcept, sense_id__in=self.rows[EntrySense])
        self.load(Concept, pk__in={c["concept_id"] for c in concepts})
        self.load(PronunciationVariant, entry_id__in=self.ids)
        self.load(UsageAttestation, entry_id__in=self.ids)
        links = self.load(RecordingEntryLink, entry_id__in=self.ids)
        self.load(Recording, pk__in={link["recording_id"] for link in links})
        claims = self.load(
            EvidenceLink,
            Q(entry_id__in=self.ids)
            | Q(sense_id__in=self.rows[EntrySense])
            | Q(pronunciation_variant_id__in=self.rows[PronunciationVariant])
            | Q(recording_entry_link_id__in=self.rows[RecordingEntryLink])
            | Q(recording_id__in=self.rows[Recording]),
        )
        self.load(EvidenceRecord, pk__in={c["evidence_id"] for c in claims})
        books = self.load(
            SourceRecord,
            Q(entry_id__in=self.ids) | Q(evidence_id__in=self.rows[EvidenceRecord]),
        )
        self.load(DictionaryEdition, pk__in={book["edition_id"] for book in books})
        for e in entries:
            require(isinstance(e["metadata"], dict), "词条元数据异常")
        metadata = self.rows[Entry][primary_id]["metadata"]
        if RECEIPT in metadata:
            require(
                isinstance(metadata[RECEIPT], dict) and metadata[RECEIPT], "回执异常"
            )
        self.receipt = metadata.pop(RECEIPT, None)
        self.fingerprint = digest(
            {
                "schema": SCHEMA,
                "primary_id": primary_id,
                "rows": {m._meta.label: rows for m, rows in self.rows.items()},
            }
        )

    def load(self, model, *args, **filters):
        rows = model.objects.filter(*args, **filters).order_by("pk").values()
        self.rows[model] = {row["id"]: row for row in rows}
        return self.rows[model].values()

    def check_dependencies(self):
        # Include hidden through tables. A future FK, history row or cross-entry
        # reference must block the move until its ownership has been reviewed.
        for model in (
            Entry,
            EntryWriting,
            EntrySense,
            EntrySenseConcept,
            PronunciationVariant,
            RecordingEntryLink,
            UsageAttestation,
            EvidenceLink,
            SourceRecord,
        ):
            ids = self.rows[model]
            if not ids:
                continue
            require(
                not LegacyImportRecord.objects.filter(
                    target_model=model._meta.label, target_id__in=ids
                ).exists(),
                "存在旧导入台账",
            )
            for rel in model._meta.get_fields(include_hidden=True):
                if not rel.auto_created or rel.concrete or rel.many_to_many:
                    continue
                child = rel.related_model
                refs = child.objects.filter(**{f"{rel.field.attname}__in": ids})
                if child in self.rows:
                    refs = refs.exclude(pk__in=self.rows[child])
                require(
                    not refs.exists(),
                    f"不能无损移动关联 {child._meta.label}.{rel.field.name}",
                )

    def check_recordings(self, dialect):
        seen = set()
        for link in self.rows[RecordingEntryLink].values():
            rec = self.rows[Recording][link["recording_id"]]
            require(
                link["is_current"]
                and not link["supersedes_id"]
                and link["status"] == "accepted"
                and link["role"] in ("primary", "mention")
                and rec["status"] == "published"
                and rec["visibility"]
                and rec["publication_consent"] == "public-display-v1"
                and not rec["media_id"]
                and rec["usage_dialect_id"] == dialect,
                "录音范围、状态、版本或授权需另审",
            )
            require(rec["id"] not in seen, "录音关联冲突")
            seen.add(rec["id"])
            if link["sense_id"]:
                require(
                    self.rows[EntrySense].get(link["sense_id"], {}).get("entry_id")
                    == link["entry_id"],
                    "录音义项越界",
                )
        attesters = set()
        for claim in self.rows[UsageAttestation].values():
            require(claim["dialect_id"] == dialect, "补证跨方言点")
            if claim["active"] and claim["attester_id"]:
                require(claim["attester_id"] not in attesters, "有效补证冲突")
                attesters.add(claim["attester_id"])

    def check_sources(self, dialect, heads):
        originals = set()
        claims = set()
        for link in self.rows[EvidenceLink].values():
            require(
                link["relation_type"] in ("submitted", "supports"), "证据关系待复核"
            )
            evidence = self.rows[EvidenceRecord][link["evidence_id"]]
            if link["entry_id"]:
                originals.add((link["entry_id"], evidence["original_writing"]))
                claims.add((link["entry_id"], evidence["id"]))
        for row in self.rows[EntryWriting].values():
            text = self.rows[WritingForm][row["writing_id"]]["text"]
            require((row["entry_id"], text) in originals, "缺少逐字匹配的原写依据")
        books = self.rows[SourceRecord]
        if books:
            require(
                {b["entry_id"] for b in books.values()} == set(self.ids),
                "版次归属不一致",
            )
        for b in books.values():
            edition = self.rows[DictionaryEdition][b["edition_id"]]
            require(
                edition["public"]
                and edition["scope_id"] == dialect
                and b["owns_entry"]
                and b["kind"] == "entry"
                and (b["entry_id"], b["evidence_id"]) in claims
                and b["headword"]
                == heads[b["entry_id"]]
                == self.rows[EvidenceRecord][b["evidence_id"]]["original_writing"],
                "版次、方言点、所有权或原书字面不匹配",
            )

    def preview(self):
        entries = self.rows[Entry]
        dialect = entries[self.primary]["usage_dialect_id"]
        require(
            dialect and all(e["usage_dialect_id"] == dialect for e in entries.values()),
            "方言点不一致或缺失",
        )
        require(
            not self.receipt
            and all(
                e["visibility"]
                and e["status"] == "reviewed"
                and not e["canonical_entry_id"]
                and RECEIPT not in e["metadata"]
                for e in entries.values()
            ),
            "仅支持未归并、可见且已整理的词条",
        )
        self.check_dependencies()
        self.check_recordings(dialect)
        heads = {}
        texts = set()
        for w in self.rows[EntryWriting].values():
            form = self.rows[WritingForm][w["writing_id"]]
            text = form["text"]
            require(
                w["is_current"]
                and w["status"] == "reviewed"
                and w["relation_type"] in ("primary", "alternate")
                and form["form_type"] in WritingForm.FormType.values,
                "写法状态或类型待复核",
            )
            verified = w["verified_form_type"]
            if verified:
                require(
                    verified in EntryWriting.VerifiedType.values
                    and w["type_note"].strip()
                    and ("□" not in text or verified == "missing_glyph"),
                    "字源审定状态异常",
                )
            if verified == "missing_glyph" or form["form_type"] == "missing_glyph":
                require("□" in text and "〇" not in text, "非方框缺字需单独核对")
            require(text not in texts, "重复字面需单独复核")
            texts.add(text)
            if w["relation_type"] == "primary":
                heads[w["entry_id"]] = text
        require(
            set(heads) == set(self.ids) and len({slots(t) for t in texts}) == 1,
            "主写法缺失或字槽不等长",
        )
        require("□" not in heads[self.primary], "请选有完整字面的主条")
        self.check_sources(dialect, heads)
        senses = self.rows[EntrySense]
        readings = self.rows[PronunciationVariant]
        for rows in (senses, readings):
            require(
                sorted(row["entry_id"] for row in rows.values()) == self.ids
                and all(row["status"] == "reviewed" for row in rows.values()),
                "每条须恰有一项已整理义项及一个已整理读音",
            )
        sounds = set()
        for r in readings.values():
            require(
                r["dialect_id"] == dialect
                and r["reading_type"] in PronunciationVariant.ReadingType.values
                and r["ipa_context"] in PronunciationVariant.IPAContext.values
                and fully_toned(
                    r["ipa"] or r["base_romanization"] or r["surface_romanization"],
                    slots(heads[self.primary]),
                ),
                "读音范围、类型、音节或声调待核",
            )
            sounds.add(
                (
                    r["ipa"],
                    r["base_romanization"],
                    r["surface_romanization"],
                    r["reading_type"],
                    r["ipa_context"],
                    r["plan_romanization"],
                )
            )
        require(len(sounds) == 1, "读音不完全一致")
        for s in senses.values():
            require(
                s["gloss"].strip() and s["sense_number"] == 1, "缺少释义或义项编号异常"
            )
            if s["bound_pronunciation_id"]:
                require(
                    readings.get(s["bound_pronunciation_id"], {}).get("entry_id")
                    == s["entry_id"],
                    "义项限定读音越界",
                )
        concepts = self.rows[EntrySenseConcept].values()
        if concepts:
            require(
                len(concepts) == len(senses)
                and all(c["relation_type"] == "exact" for c in concepts)
                and len({c["concept_id"] for c in concepts}) == 1,
                "概念冲突或多义桥接",
            )
        else:
            require(
                len({s["gloss"] for s in senses.values()}) == 1,
                "无共同精确概念且释义不同",
            )
        return {
            "entry_ids": self.ids,
            "primary_id": self.primary,
            "snapshot_sha256": self.fingerprint,
            "dialect_id": dialect,
            "members": [
                {
                    "entry_id": pk,
                    "primary_writing": heads[pk],
                    "entry_evidence_ids": [
                        c["evidence_id"]
                        for c in self.rows[EvidenceLink].values()
                        if c["entry_id"] == pk
                    ],
                }
                for pk in self.ids
            ],
            "evidence_ids": sorted(self.rows[EvidenceRecord]),
            "writings": sorted(texts),
            "reviewer_id": None,
            "reason": "",
            "confirmed_same_lexeme": False,
            "confirmed_literal_zero": False,
        }

    def confirm(self, decision, execute):
        check_id(decision.get("reviewer_id"))
        actor = User.objects.filter(pk=decision["reviewer_id"], is_active=True).first()
        require(is_lexical_curator(actor), "需要在任词条整理员")
        require(
            decision.get("confirmed_same_lexeme") is True
            and isinstance(decision.get("reason"), str)
            and decision["reason"].strip(),
            "须人工确认同一个词并填写理由",
        )
        if self.receipt is not None:
            self.check_dependencies()
            require(
                self.receipt.get("decision") == digest(decision)
                and self.receipt.get("after")
                == digest([self.fingerprint, self.receipt.get("origins")]),
                "已归并，清单或归并后数据已变化",
            )
            return "already_applied"
        preview = self.preview()
        if any("〇" in t for t in preview["writings"]):
            require(
                decision.get("confirmed_literal_zero") is True,
                "须确认〇是实字，含义不明请暂缓",
            )
            preview["confirmed_literal_zero"] = True
        preview.update(
            reviewer_id=actor.pk, reason=decision["reason"], confirmed_same_lexeme=True
        )
        require(digest(preview) == digest(decision), "清单不匹配或快照已过期")
        if not execute:
            return "dry_run"
        self._apply(actor, decision)
        return "applied"

    def _apply(self, actor, decision):
        require_synthetic()
        require(connection.in_atomic_block, "需要整批事务")
        try:
            action = perform_curation_action(
                actor,
                {
                    "action_type": CurationAction.ActionType.MERGE_ENTRIES,
                    "target_type": CurationAction.TargetType.ENTRY,
                    "target_id": self.primary,
                    "changes": {"source_entry_ids": self.sources},
                    "reason": decision["reason"],
                    "evidence_ids": decision["evidence_ids"],
                },
            )
        except ValidationError as error:
            raise ValueError(str(error.detail)) from error
        # Preserve row IDs, contributor attribution, reviewed types, bound
        # pronunciations and raw IPA. Only change ownership and local numbering.
        EntryWriting.objects.filter(entry_id__in=self.sources).update(
            entry_id=self.primary, relation_type=EntryWriting.RelationType.ALTERNATE
        )
        for number, source in enumerate(self.sources, 2):
            EntrySense.objects.filter(entry_id=source).update(
                entry_id=self.primary, sense_number=number
            )
        for model in (
            PronunciationVariant,
            RecordingEntryLink,
            UsageAttestation,
            EvidenceLink,
            SourceRecord,
        ):
            model.objects.filter(entry_id__in=self.sources).update(
                entry_id=self.primary
            )
        after = Cluster(self.ids, self.primary)
        metadata = self.rows[Entry][self.primary]["metadata"]
        # The governance action snapshots redirects and sense IDs. Preserve
        # the previous owners of every moved row as well, without copying raw text.
        origins = {
            model._meta.label: {
                str(pk): row["entry_id"]
                for pk, row in rows.items()
                if row.get("entry_id") in self.sources
            }
            for model, rows in self.rows.items()
            if any(row.get("entry_id") in self.sources for row in rows.values())
        }
        metadata[RECEIPT] = {
            "action_id": action.pk,
            "decision": digest(decision),
            "origins": origins,
            "after": digest([after.fingerprint, origins]),
        }
        Entry.objects.filter(pk=self.primary).update(metadata=metadata)
