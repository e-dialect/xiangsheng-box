"""Create a reviewable local-tools draft from an explicit legacy JSON file."""

import hashlib
import json
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from config.public_materials import read_material
from guantou.legacy_import import SOURCE_SYSTEM, resolve_dialect
from guantou.models import Entry, LegacyImportRecord
from localtools.kinship_index import install_kinship_index
from localtools.models import MaterialPack, MaterialRevision
from localtools.presentations import bind_default_kinship_topic

_MATERIAL = read_material("kinship-import-metadata.json", {})
PINNED_DATA = _MATERIAL.get("PINNED_DATA")
PINNED_SOURCE = _MATERIAL.get("PINNED_SOURCE")

ROLE_GUIDANCE = _MATERIAL.get("ROLE_GUIDANCE", {})

REGIONAL_USAGE = {
    (role, word): note for role, word, note in _MATERIAL.get("REGIONAL_USAGE", [])
}

LIMITED_LEGACY_GLOSSES = {
    (role, word): note
    for role, word, note in _MATERIAL.get("LIMITED_LEGACY_GLOSSES", [])
}


class Command(BaseCommand):
    help = (
        "Import kinship v1 JSON as a local tools draft. "
        "An explicit flag can link verified concepts or publish the revision."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "source", type=Path, help="Path to the supplied kinship.json"
        )
        parser.add_argument("--dialect", default="闽.莆仙")
        parser.add_argument(
            "--draft-version", help="Draft version (defaults to datasetVersion)"
        )
        parser.add_argument("--title", default="亲戚称谓计算器")
        parser.add_argument("--accent")
        parser.add_argument("--source-title")
        parser.add_argument("--source-url")
        parser.add_argument(
            "--link-concepts", action="store_true", help="关联已核对的公开辞书义项"
        )
        parser.add_argument(
            "--lexicon-edition", help="仅使用指定公开辞书版次的来源义项"
        )
        parser.add_argument(
            "--publish", action="store_true", help="显式发布本次版本并设为当前版本"
        )
        parser.add_argument(
            "--rights",
            default=(
                "兴化语记亲属计算资料；旧词条关联仅使用 LegacyImportRecord。"
                "新增概念关系仅使用核对过的公开辞书义项；待核称谓保留待核标记。"
            ),
        )

    @transaction.atomic
    def handle(self, *args, source, **options):
        try:
            if source.stat().st_size > 180_000:
                raise ValueError("亲属数据文件不得超过 180 KB")
            source_bytes = source.read_bytes()
            legacy = json.loads(source_bytes.decode("utf-8"))
            self._validate_legacy(legacy)
            is_pinned = hashlib.sha256(source_bytes).hexdigest() == PINNED_DATA
            dialect = resolve_dialect(options["dialect"])
            if dialect is None:
                raise ValueError(f"未知方言限定码：{options['dialect']}")
            role_index = {}
            index_stats = {}
            if options["link_concepts"]:
                scope = resolve_dialect("闽.莆仙")
                if scope is None or dialect.pk not in scope.descendant_ids():
                    raise ValueError("这份亲属概念索引只适用于莆仙话及其下属方言点")
                role_ids = {node["id"] for node in legacy["nodes"]}
                role_index, index_stats = install_kinship_index(
                    scope, role_ids, options["lexicon_edition"]
                )
                if "father" in role_ids and not (
                    "father" in role_index and role_index["father"][1]
                ):
                    raise ValueError(
                        "尚无经核对的父亲义项，请先导入公开辞书与其来源义项"
                    )

            binding_by_id = {item["id"]: item for item in legacy["bindings"]}
            term_binding_ids = {
                term["bindingId"]
                for term in legacy["terms"]
                if term["status"] == "bound" and term["bindingId"]
            }
            word_ids = {
                str(binding_by_id[binding_id]["wordId"])
                for binding_id in term_binding_ids
            }
            entry_ids_by_word = dict(
                LegacyImportRecord.objects.filter(
                    source_system=SOURCE_SYSTEM,
                    source_table="word_word",
                    target_model=Entry._meta.label,
                    source_id__in=word_ids,
                ).values_list("source_id", "target_id")
            )
            existing_entries = set(
                Entry.objects.filter(id__in=entry_ids_by_word.values()).values_list(
                    "pk", flat=True
                )
            )
            term_by_id = {item["id"]: item for item in legacy["terms"]}
            nodes = []
            for node in legacy["nodes"]:
                terms = []
                role = node["id"]
                concept_code, senses_by_form = role_index.get(role, (None, {}))
                for term_id in node["termIds"]:
                    term = term_by_id[term_id]
                    item = {
                        "text": term["text"],
                        "usage": term.get("usage", ""),
                        "status": term["status"],
                    }
                    if term.get("displayDefinition"):
                        item["displayDefinition"] = term["displayDefinition"]
                    sense = senses_by_form.get(term["text"])
                    limited_gloss = (
                        LIMITED_LEGACY_GLOSSES.get((role, term["text"]))
                        if is_pinned
                        else None
                    )
                    if sense and term["status"] != "rolePending":
                        item.update(sense, status="bound")
                    if limited_gloss and not sense:
                        item.update(
                            status="missingWord", displayDefinition=limited_gloss
                        )
                    elif term["status"] == "bound":
                        binding = binding_by_id.get(term.get("bindingId"))
                        word_id = str(binding["wordId"]) if binding else ""
                        entry_id = entry_ids_by_word.get(word_id)
                        if entry_id in existing_entries:
                            item["entry_id"] = entry_id
                        elif not sense:
                            item["status"] = "missingWord"
                            item["legacy_mapping_pending"] = True
                            if not item.get("displayDefinition"):
                                item["displayDefinition"] = (
                                    "旧词条尚未通过导入映射关联到本词库；此称谓仍待核对。"
                                )
                    terms.append(item)
                present = {term["text"] for term in terms}
                for writing, sense in senses_by_form.items():
                    if writing not in present:
                        terms.append({"text": writing, "status": "bound", **sense})
                if is_pinned:
                    for item in terms:
                        usage = REGIONAL_USAGE.get((role, item["text"]))
                        if usage and (item.get("entry_id") or item.get("sense_id")):
                            item["usage"] = usage
                nodes.append(
                    {
                        "id": node["id"],
                        "label": node["label"],
                        "sex": node["sex"],
                        "kind": "person" if node["kind"] == "person" else "group",
                        "relations": node["relations"],
                        "terms": terms,
                        **({"concept_code": concept_code} if concept_code else {}),
                        **(
                            {"note": ROLE_GUIDANCE[role]}
                            if is_pinned and role in ROLE_GUIDANCE
                            else {}
                        ),
                    }
                )

            payload = {"schema": 1, "selfId": legacy["selfId"], "nodes": nodes}
            if is_pinned:
                payload["allow_as_reference"] = True
            pack, _ = MaterialPack.objects.get_or_create(
                dialect=dialect, kind=MaterialPack.Kind.KINSHIP
            )
            bind_default_kinship_topic(pack)
            version = options["draft_version"] or legacy["datasetVersion"].replace(
                ".", "-"
            )
            data = {
                "version": version,
                "title": options["title"],
                "accent": options["accent"]
                or (
                    "以莆田腔资料为主；各地及家庭称谓可能不同"
                    if is_pinned
                    else "莆仙方言；各地及家庭称谓可能不同"
                ),
                "source": options["source_title"]
                or (
                    "兴化语记亲属计算器；关系对照莆仙乡音社《莆仙话亲属称谓关系图》（莆田腔，2026-02-01）"
                    if is_pinned
                    else "兴化语记亲属计算器资料"
                ),
                "source_url": options["source_url"]
                or (PINNED_SOURCE if is_pinned else ""),
                "rights": options["rights"],
                "payload": payload,
            }
            existing = MaterialRevision.objects.filter(
                pack=pack, version=version
            ).first()
            if existing:
                if all(
                    getattr(existing, field) == value for field, value in data.items()
                ):
                    revision = existing
                else:
                    raise ValueError(
                        "同一版本已存在且内容不同，请用 --draft-version 指定新的版本标识"
                    )
            else:
                revision = MaterialRevision(pack=pack, **data)
                revision.full_clean()
                revision.save()
            if options["publish"]:
                revision.publish()
        except (
            OSError,
            UnicodeError,
            json.JSONDecodeError,
            KeyError,
            TypeError,
            ValueError,
            ValidationError,
        ) as error:
            raise CommandError(str(error)) from error

        bound = sum(
            term["status"] == "bound" and "entry_id" in term
            for node in nodes
            for term in node["terms"]
        )
        pending = sum(
            term.get("legacy_mapping_pending", False)
            for node in nodes
            for term in node["terms"]
        )
        state = "已发布" if options["publish"] or revision.published_at else "草稿"
        self.stdout.write(
            self.style.SUCCESS(
                f"{revision}（{state}）；旧词条映射 {bound} 条，旧映射待核 {pending} 条，"
                f"概念 {len(role_index)} 个，新增精确义项关系 {index_stats.get('new_links', 0)} 条。"
            )
        )
        if index_stats.get("occupied") or index_stats.get("ambiguous_or_changed"):
            self.stdout.write(
                f"已有其他精确概念 {index_stats.get('occupied', 0)} 条；"
                f"来源重复或已变化 {index_stats.get('ambiguous_or_changed', 0)} 条，等待核对。"
            )

    @staticmethod
    def _validate_legacy(data):
        if not isinstance(data, dict):
            raise ValueError("亲属数据应为 JSON 对象")
        required = {
            "schemaVersion",
            "datasetVersion",
            "selfId",
            "fields",
            "nodes",
            "terms",
            "bindings",
        }
        if not required <= data.keys() or data.get("schemaVersion") != "1.0.0":
            raise ValueError("只支持完整的 kinship schema v1 文件")
        if not isinstance(data["nodes"], list) or not data["nodes"]:
            raise ValueError("亲属数据没有角色节点")
        if not isinstance(data["terms"], list) or not isinstance(
            data["bindings"], list
        ):
            raise ValueError("称谓或词条绑定表格式无效")
        if data["selfId"] not in {node.get("id") for node in data["nodes"]}:
            raise ValueError("找不到起始角色")
        term_ids = {term.get("id") for term in data["terms"]}
        binding_ids = {binding.get("id") for binding in data["bindings"]}
        for term in data["terms"]:
            if term.get("status") not in ("bound", "missingWord", "rolePending"):
                raise ValueError(f"称谓状态无效：{term.get('id')}")
            if (
                term.get("bindingId") is not None
                and term["bindingId"] not in binding_ids
            ):
                raise ValueError(f"找不到旧词条绑定：{term.get('bindingId')}")
            if (
                term.get("status") == "rolePending"
                and term.get("bindingId") is not None
            ):
                raise ValueError(f"待核称谓不能有词条绑定：{term.get('id')}")
        for node in data["nodes"]:
            if (
                not isinstance(node.get("termIds"), list)
                or not set(node["termIds"]) <= term_ids
            ):
                raise ValueError(f"角色引用了不存在的称谓：{node.get('id')}")
