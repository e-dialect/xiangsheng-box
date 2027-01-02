"""Evidence-bounded single-character reading groups. Never generate a pronunciation."""

from collections import defaultdict
import hashlib
import json
import re
import unicodedata

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from guantou.models import (
    CurationAction,
    Entry,
    EntrySense,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    PronunciationVariant,
)
from guantou.pronunciation_register import READING_FIELDS
from guantou.reading_scheme import FINALS, INITIALS, VERSION, literary_plan
from guantou.reading_scope import reading_zone

from .jmch_audit import CITY_TONES, SEGMENT
from .literary_revision import revision_labels
from .reading_examples import HAN, public_reading_records
from .reading_plans import LITERARY_NOTE
from .sources import source_key

KEY = "reading_correspondence_v1"
# One complete position, including both fanqie characters. Reject placeholders,
# lists, references to another rhyme book and partial descriptions.
POSITION = re.compile(
    rf"[假咸宕山效曾果梗止江流深臻蟹通遇][開合][一二三四][平上去入][{HAN}]"
    rf"·[並云以來俟初匣娘定崇常幫影從徹心日昌明曉書泥清溪滂澄生疑知章端精群船莊見透邪]母\([{HAN}]{{2}}切\)"
)
TONES = str.maketrans("āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜ", "aaaaeeeeiiiioooouuuuüüüü")
# Reject non-standard initial/final combinations even with a plausible accent.
PINYIN = frozenset("""
    a ai an ang ao e ei en eng er o ou
    ba bai ban bang bao bei ben beng bi bian biao bie bin bing bo bu
    pa pai pan pang pao pei pen peng pi pian piao pie pin ping po pou pu
    ma mai man mang mao me mei men meng mi mian miao mie min ming miu mo mou mu
    fa fan fang fei fen feng fo fou fu
    da dai dan dang dao de dei deng di dia dian diao die ding diu dong dou du duan dui dun duo
    ta tai tan tang tao te teng ti tian tiao tie ting tong tou tu tuan tui tun tuo
    na nai nan nang nao ne nei nen neng ni nian niang niao nie nin ning niu nong nou nu nuan nuo nü nüe
    la lai lan lang lao le lei leng li lia lian liang liao lie lin ling liu lo long lou lu luan lun luo lü lüe
    ga gai gan gang gao ge gei gen geng gong gou gu gua guai guan guang gui gun guo
    ka kai kan kang kao ke ken keng kong kou ku kua kuai kuan kuang kui kun kuo
    ha hai han hang hao he hei hen heng hong hou hu hua huai huan huang hui hun huo
    ji jia jian jiang jiao jie jin jing jiong jiu ju juan jue jun
    qi qia qian qiang qiao qie qin qing qiong qiu qu quan que qun
    xi xia xian xiang xiao xie xin xing xiong xiu xu xuan xue xun
    zha zhai zhan zhang zhao zhe zhen zheng zhi zhong zhou zhu zhua zhuai zhuan zhuang zhui zhun zhuo
    cha chai chan chang chao che chen cheng chi chong chou chu chua chuai chuan chuang chui chun chuo
    sha shai shan shang shao she shei shen sheng shi shou shu shua shuai shuan shuang shui shun shuo
    ran rang rao re ren reng ri rong rou ru ruan rui run ruo
    za zai zan zang zao ze zei zen zeng zi zong zou zu zuan zui zun zuo
    ca cai can cang cao ce cen ceng ci cong cou cu cuan cui cun cuo
    sa sai san sang sao se sen seng si song sou su suan sui sun suo
    ya yan yang yao ye yi yin ying yo yong you yu yuan yue yun
    wa wai wan wang wei wen weng wo wu
    """.split())


def position_group(character, position):
    if (
        not isinstance(character, str)
        or not re.fullmatch(rf"[{HAN}]", character)
        or not isinstance(position, str)
        or not POSITION.fullmatch(position)
        or position[9:11] in {"待核", "不明", "不詳", "未知", "未定", "存疑", "疑似"}
    ):
        return ""
    return hashlib.sha256(f"gy:1:{character}:{position}".encode()).hexdigest()


def mandarin(value):
    if not isinstance(value, str):
        return ""
    text = unicodedata.normalize("NFC", value.strip())
    base = text.translate(TONES)
    if base not in PINYIN:
        return ""
    # The single tone must be on the nucleus, not on a medial.
    index = next((base.index(c) for c in "aeo" if c in base), None)
    if index is None:
        index = max(base.rfind(c) for c in "iuü")
    return text if [i for i, c in enumerate(text) if c != base[i]] == [index] else ""


def _candidate(item, writing, scope):
    entry = item.entry
    primary = [
        w
        for w in entry.lexicon_writings
        if w.relation_type == EntryWriting.RelationType.PRIMARY
    ]
    variants = entry.lexicon_pronunciations
    if (
        entry.status != Entry.Status.REVIEWED
        or item.status != EntrySense.Status.REVIEWED
        or len(primary) != 1
        or primary[0].status != EntryWriting.Status.REVIEWED
        or primary[0].writing.text != writing
        or len(variants) != 1
    ):
        return None
    variant = variants[0]
    if (
        variant.status != PronunciationVariant.Status.REVIEWED
        or (scope is not None and variant.dialect_id not in scope)
        or any(
            note in variant.plan_note
            for note in ("推导", "推定", "待核", "未核", "跨书异注")
        )
    ):
        return None
    return variant


# Rimes with more than one IPA spelling in the joint city / Xianyou plan.
# Accept only the city inventory's form when verifying a derived citation.
_CITY_RIMES = {
    "ieng": "iɛŋ",
    "ue": "ue",
    "eh": "ɛʔ",
    "ieo": "ieu",
    "ou": "ɔu",
    "oh": "ɔʔ",
    "ong": "ɔŋ",
    "oe": "ø",
    "ieh": "iɛʔ",
}


def _book_location(item, variant, record):
    root = record.edition.scope_id
    if root != item.entry.usage_dialect_id:
        return False
    if variant.dialect_id == root:
        return not variant.ipa and variant.ipa_context == "original"
    # The book still owns the original spelling, not the site's IPA. Explicit
    # curation remains bound to the full fingerprint including scope and IPA.
    if (
        variant.ipa_context != "citation"
        or variant.usage_note != LITERARY_NOTE
        or variant.plan_note != "文读字汇原拼写转写 · 荔城本调 IPA 据城里方案转换"
        or not isinstance(record.raw.get("校对状态"), str)
        or not record.raw["校对状态"].strip()
        or "待复核" in record.raw["校对状态"]
        or not re.fullmatch(r"[a-z]+[1-7]", variant.plan_romanization)
    ):
        return False
    point = variant.dialect
    if (
        reading_zone(point) != ("micro", "I-1a")
        or point.parent.parent.parent_id != root
    ):
        return False
    spelling = variant.plan_romanization
    tone = CITY_TONES[spelling[-1]]
    if not variant.ipa.endswith(tone):
        return False
    body = variant.ipa[: -len(tone)]
    if (spelling[-1] in "67") != body.endswith("ʔ"):
        return False
    # The city converter writes aspiration as ʰ. Normalize only the onset
    # for comparison, keeping the original IPA in the approval fingerprint.
    segment = SEGMENT.fullmatch(re.sub(r"^(ts|[ptk])ʰ", r"\1h", body))
    if not segment:
        return False
    onset, rime = segment.groups()
    final = FINALS.get(rime)
    initial = INITIALS.get(onset) if onset else ""
    return bool(
        initial is not None
        and final
        and _CITY_RIMES.get(final, rime) == rime
        and initial + final == spelling[:-1]
    )


def _book(item, variant, record, writing):
    revision = record.literary_revision
    raw = record.raw
    proof = record.evidence
    if not isinstance(raw, dict):
        return None
    spelling = raw.get("方言拼音")
    if (
        not isinstance(spelling, str)
        or not spelling
        or not isinstance(raw.get("文白读"), str)
    ):
        return None
    original = source_key(
        *(
            raw.get(k)
            for k in (
                "PDF页码",
                "简体字",
                "繁体字",
                "汉语拼音",
                "义项",
                "文白读",
                "方言拼音",
                "反切",
                "直音",
            )
        )
    )
    group = position_group(revision.corrected_form, revision.rhyme)
    register = {"文": "literary", "白": "colloquial"}.get(
        raw.get("文白读"), "other" if raw.get("文白读") else "general"
    )
    if (
        revision.questionable
        or revision.corrected
        or revision.flags
        or revision.corrected_form != raw.get("繁体字")
        or not re.fullmatch("[0-9a-f]{64}", revision.checksum)
        or (raw.get("简体字") or raw.get("繁体字")) != writing
        or record.headword != writing
        or proof.original_writing != writing
        or record.source_key != original
        or not record.owns_entry
        or proof.source_type != EvidenceRecord.SourceType.BOOK
        or proof.original_pronunciation != spelling
        or proof.original_gloss != raw.get("释义")
        or item.sense_number != 1
        or item.gloss != proof.original_gloss.strip()
        or variant.reading_type != register
        or variant.base_romanization
        or variant.surface_romanization != spelling.strip()
        or variant.plan_version != VERSION
        or not variant.plan_romanization
        or variant.plan_romanization != literary_plan(spelling)
        or not _book_location(item, variant, record)
    ):
        return None
    result = {"variant_id": variant.pk, "approved": False}
    if group:
        result["group"] = group
    if sound := mandarin(raw.get("汉语拼音")):
        result["mandarin"] = sound
    return result if group or sound else None


def _fingerprint(item, variant):
    fields = [item.pk, item.gloss, item.entry.usage_dialect_id, variant.pk]
    fields.extend(getattr(variant, field) for field in READING_FIELDS)
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()


def _proofs(variants):
    # Independent evidence must name the exact publicly displayed pronunciation.
    # Neither user-supplied entry metadata nor a shared spelling is approval.
    links = EvidenceLink.objects.filter(
        pronunciation_variant_id__in=variants,
        evidence__source_type__in=["book", "article", "archive", "fieldwork"],
        evidence__sourcerecord__isnull=True,
    ).select_related("evidence")
    supported, disputed = {}, set()
    for link in links:
        key = (link.pronunciation_variant_id, link.evidence_id)
        if link.relation_type == "disputes":
            disputed.add(key)
        elif link.relation_type == "supports":
            supported[key] = link.evidence
    return {k: v for k, v in supported.items() if k not in disputed}


def _supported(proof, variant, writing):
    return bool(
        proof
        and proof.citation.strip()
        and proof.original_writing == writing
        and proof.original_pronunciation.strip()
        and proof.original_pronunciation
        in (variant.ipa, variant.base_romanization, variant.surface_romanization)
    )


def review_actions(variant_ids):
    return CurationAction.objects.filter(
        target_type="pronunciation",
        target_id__in=variant_ids,
        action_type="review",
        authority_snapshot__role="superuser",
        **{f"after_snapshot__{KEY}__isnull": False},
    ).order_by("-id")


def approved_references(scope, writing):
    """Offer only independently approved, still-public exact character references."""
    from .queries import with_expression_details
    from .written_forms import matching_senses

    records = {
        r.entry_id: r
        for r in public_reading_records(scope)
        .filter(
            headword=writing,
            literary_revision__corrected_form=writing,
        )
        .select_related("literary_revision")
    }
    if not records:
        return {}
    rows = matching_senses(scope, writing).filter(entry_id__in=records, sense_number=1)
    items = [
        item
        for item in with_expression_details(rows, scope, "entry")
        if item.entry.lexicon_sources
    ]
    _, answers = character_annotations(scope, writing, items)
    by_id = {item.pk: records[item.entry_id] for item in items}
    references = {}
    for pk, snapshot, action_id in review_actions(
        [result["variant_id"] for result in answers.values() if result["approved"]]
    ).values_list("target_id", "after_snapshot", "pk"):
        sid = snapshot.get("sense_id")
        result = answers.get(sid)
        if result and result["approved"] and result["variant_id"] == pk:
            record = by_id[sid]
            references.setdefault(record.literary_revision.pk, (record, action_id))
    return references


@transaction.atomic
def review_correspondence(
    *,
    actor,
    scope,
    sense_id,
    variant_id,
    evidence_id,
    writing,
    position,
    reference_id=None,
):
    """Private curator operation. Pass position=None to withdraw an earlier approval.

    The original independent evidence must already support this precise variant.
    Only a digest and a binding to the reviewed snapshot enter the audit log.
    """
    from .queries import with_expression_details
    from .written_forms import matching_senses

    if not (actor.is_active and actor.is_staff and actor.is_superuser):
        raise PermissionDenied()
    rows = matching_senses(scope, writing).filter(pk=sense_id)
    item = with_expression_details(rows, scope, "entry").first()
    variant = item and _candidate(item, writing, scope)
    if position is not None:
        if not variant or variant.pk != variant_id:
            raise ValidationError("须指定当前站点已公开核定的单字读音")
        group = position_group(writing, position)
        if item.entry.lexicon_sources:
            labels, answers = character_annotations(scope, writing, [item])
            group = position_group(
                (labels.get(item.entry_id) or {}).get("corrected_form"), position
            )
            if (
                answers.get(item.pk, {}).get("group") != group
                or not group
                or item.entry.lexicon_sources[0].evidence_id != evidence_id
            ):
                raise ValidationError("须核对同一书证的精确字形、实读和音韵地位")
        else:
            proof = _proofs([variant_id]).get((variant_id, evidence_id))
            if not group or not _supported(proof, variant, writing):
                raise ValidationError("缺少同字同读的独立公开证据或完整音韵地位")
        approval = dict(
            group=group,
            writing=writing,
            evidence_id=evidence_id,
            fingerprint=_fingerprint(item, variant),
        )
        if reference_id is not None:
            reference = approved_references(scope, writing).get(reference_id)
            if (
                item.entry.lexicon_sources
                or not reference
                or reference[0].literary_revision.rhyme != position
            ):
                raise ValidationError("请重新选择当前已核准的同字校勘")
            approval.update(reference_id=reference_id, reference_action=reference[1])
    else:
        if not item or not any(
            v.pk == variant_id for v in item.entry.lexicon_pronunciations
        ):
            raise ValidationError("请指定当前站点的读音")
        approval = {}
    action = CurationAction.objects.create(
        actor=actor,
        target_type="pronunciation",
        target_id=variant_id,
        action_type="review",
        authority_snapshot={"role": "superuser"},
        after_snapshot={KEY: approval, "sense_id": sense_id},
        reason="核定单字音韵对应" if approval else "撤回单字音韵对应",
    )
    if approval:
        action.evidence.add(evidence_id)
    return action


def _apply_approvals(items, writing, answers, scope):
    if not items:
        return
    latest = {}
    actions = review_actions({pk for pk, _ in items}).values_list(
        "target_id", "after_snapshot", "evidence__id"
    )
    references = None
    for pk, snapshot, evidence_id in actions:
        key = (pk, snapshot.get("sense_id"))
        if key in items:
            latest.setdefault(key, (snapshot[KEY], evidence_id))
    if not latest:
        return
    proofs = _proofs({pk for pk, sid in latest if sid not in answers})
    for (pk, sid), (approval, evidence_id) in latest.items():
        item, variant = items[pk, sid]
        if not (
            isinstance(approval, dict)
            and approval.get("writing") == writing
            and approval.get("evidence_id") == evidence_id
            and approval.get("fingerprint") == _fingerprint(item, variant)
            and isinstance(approval.get("group"), str)
            and re.fullmatch("[0-9a-f]{64}", approval["group"])
        ):
            continue
        if item.entry.lexicon_sources:
            if (
                answers.get(sid, {}).get("group") == approval["group"]
                and item.entry.lexicon_sources[0].evidence_id == evidence_id
            ):
                answers[sid]["approved"] = True
        elif _supported(proofs.get((pk, evidence_id)), variant, writing):
            if "reference_id" in approval:
                if references is None:
                    references = approved_references(scope, writing)
                reference = references.get(approval["reference_id"])
                if (
                    not reference
                    or reference[1] != approval.get("reference_action")
                    or position_group(writing, reference[0].literary_revision.rhyme)
                    != approval["group"]
                ):
                    continue
            answers[sid] = {
                "variant_id": pk,
                "group": approval["group"],
                "approved": True,
            }


def character_annotations(scope, writing, items):
    if not re.fullmatch(rf"[{HAN}]", writing) or not items:
        return {}, {}
    # Count contrary evidence across the entire public character, not just one
    # page or a concept-filtered slice. An uncertain row can veto a Mandarin
    # caption but can never contribute a reading or an approved connection.
    records = list(
        public_reading_records(scope)
        .filter(headword=writing)
        .select_related("literary_revision", "evidence")
    )
    revised = [r for r in records if getattr(r, "literary_revision", None)]
    revisions = revision_labels(revised)
    by_entry = {record.entry_id: record for record in revised}
    links = defaultdict(set)
    for evidence, entry, sense, variant, relation in EvidenceLink.objects.filter(
        evidence_id__in=[r.evidence_id for r in records],
    ).values_list(
        "evidence_id",
        "entry_id",
        "sense_id",
        "pronunciation_variant_id",
        "relation_type",
    ):
        links[evidence].add((entry, sense, variant, relation))

    sounds = defaultdict(set)
    for record in records:
        raw = record.raw if isinstance(record.raw, dict) else {}
        original = record.evidence.original_pronunciation
        plan = literary_plan(original)
        revision = getattr(record, "literary_revision", None)
        valid = (
            revision
            and not revision.questionable
            and not revision.corrected
            and not revision.flags
            and revision.corrected_form == raw.get("繁体字")
            and original == raw.get("方言拼音")
        )
        sounds[plan].add(mandarin(raw.get("汉语拼音")) if valid else "")

    answers, candidates = {}, {}
    for item in items:
        variant = _candidate(item, writing, scope)
        if not variant:
            continue
        candidates[variant.pk, item.pk] = (item, variant)
        sources = item.entry.lexicon_sources
        record = by_entry.get(item.entry_id)
        if not record or len(sources) != 1 or sources[0].pk != record.pk:
            continue
        required = {
            (item.entry_id, None, None, "submitted"),
            (None, item.pk, None, "submitted"),
            (None, None, variant.pk, "submitted"),
        }
        claims = links[record.evidence_id]
        if not required.issubset(claims) or any(r == "disputes" for *_, r in claims):
            continue
        if data := _book(item, variant, record, writing):
            if sounds[variant.plan_romanization] != {data.get("mandarin")}:
                data.pop("mandarin", None)
            if "group" in data or "mandarin" in data:
                answers[item.pk] = data
    _apply_approvals(candidates, writing, answers, scope)
    return revisions, answers
