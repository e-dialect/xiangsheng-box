"""Apply or withdraw explicitly identified source proofs for an existing concept."""

import hashlib
import json
import re
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from guantou.models import Concept, Entry, EntrySense, EntrySenseConcept, EntryWriting
from lexicon.anchors import address, attach_reviewed
from lexicon.models import (
    DictionaryEdition,
    ExpressionSource,
    SourceRecord,
    SourceSenseAnchor,
)
from lexicon.parsing import parse_definition
from lexicon.queries import public_entries, public_expression_links
from lexicon.sources import DICTIONARY, JMCH, LEGACY
from siteconfig.stations import root_for

SCHEMA = "hinghwa-exact-source-links-v1"
SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,79}")
ANCHOR = re.compile(r"hhs-[0-9a-f]{40}")
EXACT = EntrySenseConcept.RelationType.EXACT


def validate(manifest):
    if (
        not isinstance(manifest, dict)
        or set(manifest) != {"schema", "batch", "edition", "concept", "entries"}
        or manifest.get("schema") != SCHEMA
    ):
        raise ValueError("精确来源清单版本或字段无效")
    node = manifest["concept"]
    if not isinstance(node, dict) or set(node) != {"code", "label"}:
        raise ValueError("请提供既有概念代码和名称")
    for value in (manifest["batch"], node["code"]):
        if not isinstance(value, str) or not SLUG.fullmatch(value):
            raise ValueError("批次或概念代码不合法")
    for value in (node["label"], manifest["edition"]):
        if not isinstance(value, str) or not value.strip() or len(value) > 80:
            raise ValueError("概念名称或来源版次无效")
    rows = manifest["entries"]
    if not isinstance(rows, list) or not 1 <= len(rows) <= 20:
        raise ValueError("一个批次须列明 1 至 20 条精确书证")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {
            "source",
            "key",
            "anchor",
            "writing",
            "original_gloss",
            "mode",
        }:
            raise ValueError(
                "每条书证须列明来源、原生键、义项地址、主写法、原释义和状态"
            )
        if any(
            not isinstance(value, str) or not value.strip() for value in row.values()
        ):
            raise ValueError("书证字段须为非空文字")
        sources = {"reviewed": (JMCH, DICTIONARY), "legacy-draft": (LEGACY,)}
        if row["source"] not in sources.get(row["mode"], ()):
            raise ValueError("来源与保留的义项状态不匹配")
        if not ANCHOR.fullmatch(row["anchor"]) or row["anchor"] in seen:
            raise ValueError("义项地址无效或重复")
        seen.add(row["anchor"])
    return rows


def managed_note(manifest, row):
    identity = [
        manifest["batch"],
        manifest["edition"],
        manifest["concept"]["code"],
        row["source"],
        row["key"],
        row["anchor"],
    ]
    digest = hashlib.sha256(
        json.dumps(identity, separators=(",", ":")).encode()
    ).hexdigest()
    return f"来源核对 · {manifest['batch']} · {digest}"


def preflight(row, edition, scope_ids, *, allow_source_annotations=False):
    anchor = (
        SourceSenseAnchor.objects.select_for_update()
        .filter(
            record__edition=edition,
            record__kind=SourceRecord.Kind.ENTRY,
            record__source_key=row["key"],
            code=row["anchor"],
        )
        .select_related("record__entry", "record__evidence")
        .first()
    )
    if anchor is None:
        raise ValueError(f"{row['anchor']} 的来源或义项地址已变动")
    record, sense = anchor.record, anchor.sense
    legacy = row["mode"] == "legacy-draft"
    state = EntrySense.Status.DRAFT if legacy else EntrySense.Status.REVIEWED
    writing_state = (
        EntryWriting.Status.DRAFT if legacy else EntryWriting.Status.REVIEWED
    )
    original_gloss = row["original_gloss"]
    parsed = parse_definition(record.evidence.original_gloss).senses
    gloss = (
        parsed[0].gloss
        if allow_source_annotations and not legacy and len(parsed) == 1
        else original_gloss
    )
    writings = list(
        EntryWriting.objects.filter(
            entry_id=record.entry_id,
            is_current=True,
            relation_type=EntryWriting.RelationType.PRIMARY,
        ).values_list("writing__text", "status")
    )
    if (
        record.owns_entry != (row["mode"] == "reviewed")
        or not public_entries(scope_ids).filter(pk=record.entry_id).exists()
        or record.entry.status != state
        or record.headword != row["writing"]
        or writings != [(record.headword, writing_state)]
        or record.evidence.original_gloss != original_gloss
        or record.entry.summary != gloss
        or not sense
        or sense.entry_id != record.entry_id
        or sense.sense_number != anchor.number
        or sense.sense_number != 1
        or sense.status != state
        or sense.gloss != gloss
        or anchor.gloss != gloss
        or len(parsed) != 1
        or parsed[0].gloss != gloss
        or EntrySense.objects.filter(entry_id=record.entry_id).count() != 1
        or address(record, anchor.number, anchor.gloss) != anchor.code
    ):
        raise ValueError(f"{anchor.code} 的原文、公开状态、主写法或唯一义项不匹配")
    if legacy and anchor.reviewed_proof_id:
        raise ValueError(f"{anchor.code} 的旧站义项已经有正式复核记录，须独立核对")
    return anchor


def plan_link(row, anchor, concept):
    exact = EntrySenseConcept.objects.select_for_update().filter(
        sense_id=anchor.sense_id, relation_type=EXACT
    )
    if exact.exclude(concept=concept).exists():
        raise ValueError(f"{anchor.code} 已有其他精确概念")
    existing = exact.filter(concept=concept).first()
    if existing:
        proof = ExpressionSource.objects.filter(
            link=existing, record=anchor.record
        ).first()
        if proof is None or (
            row["mode"] == "reviewed" and anchor.reviewed_proof_id != proof.pk
        ):
            raise ValueError(f"{anchor.code} 已有需独立复核的对应关系")
        return False
    if anchor.reviewed_proof_id:
        raise ValueError(f"{anchor.code} 已有需独立复核的正式书证")
    return True


def apply_link(manifest, row, anchor, concept, root, edition):
    link = EntrySenseConcept.objects.create(
        sense_id=anchor.sense_id,
        concept=concept,
        relation_type=EXACT,
        note=managed_note(manifest, row),
    )
    if row["mode"] == "reviewed":
        attach_reviewed(
            [anchor.code],
            DictionaryEdition.objects.filter(pk=edition.pk),
            root,
            concept_code=concept.code,
            label=concept.label,
        )
    else:
        ExpressionSource.objects.create(link=link, record=anchor.record)
    if not public_expression_links(root.descendant_ids()).filter(pk=link.pk).exists():
        raise ValueError(f"{anchor.code} 未通过现有公开词条规则")


def revoke_link(manifest, row, concept, apply):
    link = (
        EntrySenseConcept.objects.select_for_update()
        .filter(
            concept=concept,
            relation_type=EXACT,
            note=managed_note(manifest, row),
        )
        .first()
    )
    if link is None:
        return "not_managed"
    proof = link.lexicon_sources.filter(
        record__edition__edition=manifest["edition"],
        record__edition__source=row["source"],
        record__source_key=row["key"],
    ).first()
    if proof is None and link.lexicon_sources.exists():
        return "not_managed"
    if (
        proof
        and SourceSenseAnchor.objects.filter(reviewed_proof=proof)
        .exclude(code=row["anchor"])
        .exists()
    ):
        raise ValueError(f"{row['anchor']} 的书证已有其他复核记录引用")
    if not apply:
        return "would_revoke"
    if proof:
        proof.delete()
    if not link.lexicon_sources.exists():
        link.delete()
    return "revoked"


@transaction.atomic
def import_sources(manifest, *, apply=False, revoke=False):
    rows = validate(manifest)
    root = root_for("pxm")
    ids = root.descendant_ids()
    concept = Concept.objects.filter(code=manifest["concept"]["code"]).first()
    if concept is None or (
        not revoke
        and (
            concept.label != manifest["concept"]["label"]
            or not hasattr(concept, "lexicon_profile")
            or concept.lexicon_profile.scope_id != root.pk
            or not concept.lexicon_profile.public
        )
    ):
        raise ValueError("概念不存在、名称已变动或不属于莆仙话公开范围")
    result = []
    for row in rows:
        if revoke:
            status = revoke_link(manifest, row, concept, apply)
        else:
            edition = DictionaryEdition.objects.filter(
                source=row["source"],
                edition=manifest["edition"],
                scope=root,
                public=True,
            ).first()
            if edition is None:
                raise ValueError(f"{row['source']} 指定版次未公开")
            anchor = preflight(row, edition, ids)
            new = plan_link(row, anchor, concept)
            if apply and new:
                apply_link(manifest, row, anchor, concept, root, edition)
            status = ("added" if apply else "would_add") if new else "unchanged"
        result.append(
            {key: row[key] for key in ("source", "key", "anchor", "mode")}
            | {"status": status}
        )
    return {
        "batch": manifest["batch"],
        "apply": apply,
        "revoke": revoke,
        "results": result,
    }


class Command(BaseCommand):
    help = "预览既有概念的精确来源补充。用 --apply 写入，--revoke 预览撤回。"

    def add_arguments(self, parser):
        parser.add_argument("manifest", type=Path)
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--revoke", action="store_true")

    def handle(self, *args, **options):
        try:
            manifest = json.loads(options["manifest"].read_text(encoding="utf-8"))
            result = import_sources(
                manifest, apply=options["apply"], revoke=options["revoke"]
            )
        except (IntegrityError, LookupError, OSError, ValueError) as error:
            raise CommandError(str(error)) from error
        self.stdout.write(json.dumps(result, ensure_ascii=False, indent=2))
