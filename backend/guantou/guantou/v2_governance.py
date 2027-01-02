from django.db import transaction
from django.utils import timezone
from rest_framework import serializers

from inbox.models import Notification
from inbox.services import send_event_notification

from .models import (
    Concept,
    CurationAction,
    CuratorGrant,
    Dialect,
    Entry,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    LegacyReviewCandidate,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
)
from .v2_scope import lock_scope_child
from .v2_permissions import (
    active_curator_grants,
    is_lexical_curator,
    is_regional_curator,
)

EVIDENCE_REQUIRED_ACTIONS = {
    CurationAction.ActionType.SPLIT_ENTRY,
    CurationAction.ActionType.MERGE_ENTRIES,
    CurationAction.ActionType.NARROW_SCOPE,
}


def _fail(message, field="action_type"):
    raise serializers.ValidationError({field: message})


def _choice(value, choices, field):
    allowed = {key for key, _label in choices}
    if value not in allowed:
        _fail("不支持该状态或类型", field)
    return value


def _entry_label(entry):
    writing = (
        entry.entry_writings.filter(
            is_current=True,
            relation_type=EntryWriting.RelationType.PRIMARY,
        )
        .exclude(status=EntryWriting.Status.REJECTED)
        .select_related("writing")
        .first()
    )
    return writing.writing.text if writing else (entry.summary or f"词条 {entry.id}")


def _dialect_snapshot(dialect):
    if not dialect:
        return None
    return {
        "id": dialect.id,
        "name": dialect.name,
        "qualified_code": dialect.qualified_code,
    }


def _entry_snapshot(entry):
    return {
        "id": entry.id,
        "label": _entry_label(entry),
        "summary": entry.summary,
        "identity_note": entry.identity_note,
        "status": entry.status,
        "usage_dialect": _dialect_snapshot(entry.usage_dialect),
        "canonical_entry_id": entry.canonical_entry_id,
        "sense_ids": list(
            entry.senses.order_by("sense_number", "id").values_list("id", flat=True)
        ),
    }


def _recording_snapshot(recording):
    return {
        "id": recording.id,
        "original_gloss": recording.original_gloss,
        "status": recording.status,
        "visibility": recording.visibility,
        "usage_dialect": _dialect_snapshot(recording.usage_dialect),
    }


def _grant_for(user, role, dialect=None):
    if user.is_superuser:
        return None
    grants = active_curator_grants(user, role).select_for_update(of=("self",))
    if role == CuratorGrant.Role.LEXICAL:
        return grants.first()
    if dialect:
        for grant in grants:
            if dialect.id in grant.dialect.descendant_ids():
                return grant
    return None


def _require_lexical(user):
    if not is_lexical_curator(user):
        _fail("该操作需要词条整理员权限")
    return _grant_for(user, CuratorGrant.Role.LEXICAL)


def _require_regional(user, dialect):
    if not is_regional_curator(user, dialect):
        _fail("该操作不在你的地区授权范围内")
    return _grant_for(user, CuratorGrant.Role.REGIONAL, dialect)


def _load_evidence(ids, required=False):
    normalized = list(dict.fromkeys(int(value) for value in (ids or [])))
    if required and not normalized:
        _fail("拆分、合并和缩小范围必须选择依据", "evidence_ids")
    evidence = list(EvidenceRecord.objects.filter(id__in=normalized))
    if len(evidence) != len(normalized):
        _fail("有依据记录不存在", "evidence_ids")
    return evidence


def _review_link(link, status, actor, reason):
    _choice(status, RecordingEntryLink.Status.choices, "changes.status")
    if (
        status == RecordingEntryLink.Status.ACCEPTED
        and link.role == RecordingEntryLink.Role.PRIMARY
        and RecordingEntryLink.objects.filter(
            recording=link.recording,
            role=RecordingEntryLink.Role.PRIMARY,
            status=RecordingEntryLink.Status.ACCEPTED,
            is_current=True,
        )
        .exclude(pk=link.pk)
        .exists()
    ):
        _fail("该录音已有接受的主词条；请保留为竞争解释", "changes.status")
    before = {
        "id": link.id,
        "recording_id": link.recording_id,
        "entry_id": link.entry_id,
        "sense_id": link.sense_id,
        "role": link.role,
        "status": link.status,
        "is_current": link.is_current,
    }
    link.is_current = False
    link.save(update_fields=["is_current"])
    successor = RecordingEntryLink.objects.create(
        recording=link.recording,
        entry=link.entry,
        sense=link.sense,
        role=link.role,
        status=status,
        is_current=True,
        supersedes=link,
        created_by=actor,
        reviewed_by=actor,
        review_reason=reason,
        reviewed_at=timezone.now(),
    )
    after = {
        "id": successor.id,
        "recording_id": successor.recording_id,
        "entry_id": successor.entry_id,
        "sense_id": successor.sense_id,
        "role": successor.role,
        "status": successor.status,
        "is_current": successor.is_current,
        "supersedes_id": link.id,
    }
    return before, after, f"录音关联 {link.id}"


def _check_task_revision(obj, changes, station_scope=None):
    # Older integrations omit revision; versioned workbench decisions are
    # checked on the locked target before applying any status transition.
    if "revision" not in changes:
        return
    if isinstance(obj, PronunciationVariant):
        from .curation_page import locked_reading_revision

        actual = locked_reading_revision(obj, station_scope)
    else:
        actual = serializers.DateTimeField().to_representation(obj.updated_at)
    if changes["revision"] != actual:
        from utils.exceptions.types.conflict import ConflictException

        raise ConflictException("待办已更新，请重新核对。")


def _review(actor, target_type, target_id, changes, reason, station_scope=None):
    status = changes.get("status")
    if target_type == CurationAction.TargetType.ENTRY:
        obj = (
            Entry.objects.select_for_update()
            .select_related("usage_dialect", "created_by")
            .get(pk=target_id)
        )
        grant = _require_lexical(actor)
        _check_task_revision(obj, changes)
        _choice(
            status,
            [(Entry.Status.REVIEWED, ""), (Entry.Status.DISPUTED, "")],
            "changes.status",
        )
        before = _entry_snapshot(obj)
        obj.status = status
        obj.save(update_fields=["status", "updated_at"])
        return grant, before, _entry_snapshot(obj), _entry_label(obj), obj
    if target_type == CurationAction.TargetType.SENSE:
        obj = lock_scope_child(EntrySense, target_id, Entry, "entry")
        grant = _require_lexical(actor)
        _check_task_revision(obj, changes)
        _choice(
            status,
            [(EntrySense.Status.REVIEWED, ""), (EntrySense.Status.DISPUTED, "")],
            "changes.status",
        )
        before = {
            "id": obj.id,
            "entry_id": obj.entry_id,
            "gloss": obj.gloss,
            "status": obj.status,
        }
        obj.status = status
        obj.save(update_fields=["status", "updated_at"])
        after = {**before, "status": obj.status}
        return grant, before, after, obj.gloss[:240], None
    if target_type == CurationAction.TargetType.WRITING:
        obj = lock_scope_child(EntryWriting, target_id, Entry, "entry")
        grant = _require_lexical(actor)
        _choice(status, EntryWriting.Status.choices, "changes.status")
        before = {
            "id": obj.id,
            "entry_id": obj.entry_id,
            "writing": obj.writing.text,
            "status": obj.status,
        }
        obj.status = status
        obj.save(update_fields=["status"])
        return grant, before, {**before, "status": obj.status}, obj.writing.text, None
    if target_type == CurationAction.TargetType.PRONUNCIATION:
        obj = (
            PronunciationVariant.objects.select_for_update()
            .select_related("entry", "dialect")
            .get(pk=target_id)
        )
        grant = (
            _grant_for(actor, CuratorGrant.Role.LEXICAL)
            if is_lexical_curator(actor)
            else _require_regional(actor, obj.dialect)
        )
        _check_task_revision(obj, changes, station_scope)
        _choice(status, PronunciationVariant.Status.choices, "changes.status")
        before = {
            "id": obj.id,
            "entry_id": obj.entry_id,
            "dialect": _dialect_snapshot(obj.dialect),
            "status": obj.status,
        }
        obj.status = status
        obj.save(update_fields=["status", "updated_at"])
        return grant, before, {**before, "status": obj.status}, str(obj)[:240], None
    if target_type == CurationAction.TargetType.RECORDING:
        obj = (
            Recording.objects.select_for_update()
            .select_related("usage_dialect", "recorder")
            .get(pk=target_id)
        )
        grant = _require_regional(actor, obj.usage_dialect)
        _choice(status, Recording.Status.choices, "changes.status")
        if obj.media_id and changes.get(
            "revision"
        ) != serializers.DateTimeField().to_representation(obj.updated_at):
            _fail("录音已更新，请重新试听后处理", "changes.revision")
        if obj.status == Recording.Status.WITHDRAWN:
            _fail("已撤回或隔离的录音不能通过普通审核重新公开", "changes.status")
        if obj.media_id:
            if status == Recording.Status.PUBLISHED and obj.speaker_role == "unknown":
                _fail("缺少发声人的同意来源，请退回投稿人补充", "changes.status")
            allowed = {
                Recording.Status.DRAFT: {
                    Recording.Status.PUBLISHED,
                    Recording.Status.REJECTED,
                },
                Recording.Status.PUBLISHED: {Recording.Status.REJECTED},
            }
            if status not in allowed.get(obj.status, set()):
                _fail("录音状态已变化，请重新加载后处理", "changes.status")
        elif status == Recording.Status.WITHDRAWN:
            _fail("撤回仅限投稿本人操作", "changes.status")
        before = _recording_snapshot(obj)
        obj.status = status
        if status == Recording.Status.PUBLISHED:
            obj.visibility = True
        elif status == Recording.Status.REJECTED:
            obj.visibility = False
        obj.review_reason = reason
        obj.save(update_fields=["status", "visibility", "review_reason", "updated_at"])
        if obj.media_id:
            if status == Recording.Status.PUBLISHED:
                from heritage.rewards import credit_publication

                credit_publication(obj, actor)
            generated_id = obj.media.generated_entry_id
            if generated_id:
                Entry.objects.filter(pk=generated_id).update(visibility=obj.visibility)
        return grant, before, _recording_snapshot(obj), str(obj)[:240], obj
    if target_type == CurationAction.TargetType.RECORDING_LINK:
        obj = lock_scope_child(
            RecordingEntryLink, target_id, Recording, "recording", is_current=True
        )
        grant = (
            _grant_for(actor, CuratorGrant.Role.LEXICAL)
            if is_lexical_curator(actor)
            else _require_regional(actor, obj.recording.usage_dialect)
        )
        before, after, label = _review_link(obj, status, actor, reason)
        before["usage_dialect"] = _dialect_snapshot(obj.recording.usage_dialect)
        after["usage_dialect"] = _dialect_snapshot(obj.recording.usage_dialect)
        return grant, before, after, label, None
    _fail("该对象不支持状态审核", "target_type")


def _notify_curation_review(*, actor, target_type, obj, before, after, label, reason):
    if before.get("status") == after.get("status"):
        return None
    if target_type == CurationAction.TargetType.RECORDING:
        recipient = obj.recorder
        if recipient is None or actor is None or actor.pk == recipient.pk:
            return None
        item_name = (obj.original_gloss or "").strip() or f"录音 #{obj.id}"
        short_name = item_name[:24]
        new_status = after.get("status")
        target_url = f"/pages/recordings/details?id={obj.id}"
        if new_status == Recording.Status.PUBLISHED:
            title = f"乡音投稿「{short_name}」已通过审核"
            description = "你的乡音投稿已通过审核并公开，快去生成有声卡片分享给同乡吧"
        elif new_status == Recording.Status.REJECTED:
            title = f"乡音投稿「{short_name}」已退回"
            description = f"退回原因：{reason}。"
            if obj.media_id:
                title = f"乡音投稿「{short_name}」待修改补充"
                description += "前往详情页即可一键修改并重新提交审核。"
        else:
            title = f"乡音投稿「{short_name}」暂保留争议"
            description = f"整理说明：{reason}。欢迎前往详情页补充更多地区使用说明。"
        return send_event_notification(
            actor=actor,
            recipient=recipient,
            verb=Notification.Verb.CURATION_REVIEW,
            description=description,
            action_object=obj,
            metadata={
                "title": title,
                "target_type": "recording",
                "target_id": obj.id,
                "target_url": target_url,
                "status": new_status,
                "reason": reason,
            },
        )
    if target_type == CurationAction.TargetType.ENTRY:
        recipient = getattr(obj, "created_by", None) or getattr(
            obj, "contributor", None
        )
        if recipient is None or actor is None or actor.pk == recipient.pk:
            return None
        item_name = (label or "").strip() or f"词条 #{obj.id}"
        short_name = item_name[:24]
        new_status = after.get("status")
        target_url = f"/pages/entries/details?id={obj.id}"
        if new_status == Entry.Status.REVIEWED:
            title = f"词条投稿「{short_name}」已核对通过"
            description = f"你参与贡献的词条已通过整理核对，快去词条页生成词卡分享给同乡吧（依据：{reason}）"
        else:
            title = f"词条投稿「{short_name}」待补充核对"
            description = (
                f"退回/争议说明：{reason}。前往词条详情页可查看并补充地区依据。"
            )
        return send_event_notification(
            actor=actor,
            recipient=recipient,
            verb=Notification.Verb.CURATION_REVIEW,
            description=description,
            action_object=obj,
            metadata={
                "title": title,
                "target_type": "entry",
                "target_id": obj.id,
                "target_url": target_url,
                "status": new_status,
                "reason": reason,
            },
        )
    return None


def _record_narrow_judgment(actor, recording_id, reason, revision, dialect):
    # Submission links describe the contributor's claim, not the curator's
    # assessment of this recording version and its more precise locality.
    created = EvidenceRecord.objects.create(
        source_type=EvidenceRecord.SourceType.USER_STATEMENT,
        original_text=reason,
        contributor=actor,
        citation="整理员口音听辨",
        source_metadata={
            "recording_revision": revision,
            "target_dialect": dialect,
        },
    )
    EvidenceLink.objects.create(
        evidence=created,
        recording_id=recording_id,
        relation_type=EvidenceLink.RelationType.SUPPORTS,
        created_by=actor,
    )
    return [created]


def _narrow_scope(actor, target_type, target_id, changes, *, quick_recording):
    dialect_id = changes.get("dialect_id")
    try:
        narrowed = Dialect.objects.get(pk=dialect_id)
    except (Dialect.DoesNotExist, TypeError, ValueError):
        _fail("请选择有效的更细地区", "changes.dialect_id")

    if target_type == CurationAction.TargetType.ENTRY:
        obj = (
            Entry.objects.select_for_update()
            .select_related("usage_dialect")
            .get(pk=target_id)
        )
        original = obj.usage_dialect
        grant = _require_regional(actor, original)
        before = _entry_snapshot(obj)
        field = "usage_dialect"
        label = _entry_label(obj)
    elif target_type == CurationAction.TargetType.RECORDING:
        obj = (
            Recording.objects.select_for_update()
            .select_related("usage_dialect")
            .get(pk=target_id)
        )
        original = obj.usage_dialect
        grant = _require_regional(actor, original)
        if quick_recording and (obj.status != Recording.Status.DRAFT or obj.visibility):
            _fail("仅可快捷细分待审核录音，请刷新后处理", "changes.status")
        if quick_recording or obj.media_id:
            if changes.get("revision") != serializers.DateTimeField().to_representation(
                obj.updated_at
            ):
                _fail("录音已更新，请重新试听后处理", "changes.revision")
        before = _recording_snapshot(obj)
        field = "usage_dialect"
        label = str(obj)[:240]
    elif target_type == CurationAction.TargetType.PRONUNCIATION:
        obj = (
            PronunciationVariant.objects.select_for_update()
            .select_related("dialect", "entry")
            .get(pk=target_id)
        )
        original = obj.dialect
        grant = _require_regional(actor, original)
        before = {
            "id": obj.id,
            "entry_id": obj.entry_id,
            "dialect": _dialect_snapshot(original),
        }
        field = "dialect"
        label = str(obj)[:240]
    else:
        _fail("只能缩小词条、录音或地区读音的范围", "target_type")

    if (
        not original
        or narrowed.id == original.id
        or narrowed.id not in original.descendant_ids()
    ):
        _fail("新范围必须是原贡献范围的下级地区", "changes.dialect_id")
    setattr(obj, field, narrowed)
    obj.save(update_fields=[field, "updated_at"])
    if isinstance(obj, Entry):
        after = _entry_snapshot(obj)
    elif isinstance(obj, Recording):
        after = _recording_snapshot(obj)
    else:
        after = {
            "id": obj.id,
            "entry_id": obj.entry_id,
            "dialect": _dialect_snapshot(narrowed),
        }
    receipt = None
    if quick_recording:
        # Only the POST caller gets this locked media snapshot, never history readers.
        receipt = {
            "id": obj.pk,
            "revision": serializers.DateTimeField().to_representation(obj.updated_at),
            "media_id": str(obj.media_id) if obj.media_id else None,
        }
    return grant, before, after, label, receipt


def _split_entry(actor, entry, changes):
    grant = _require_lexical(actor)
    sense_ids = list(
        dict.fromkeys(int(value) for value in changes.get("sense_ids", []))
    )
    source_senses = set(entry.senses.values_list("id", flat=True))
    if not sense_ids or not set(sense_ids).issubset(source_senses):
        _fail("请选择原词条中要拆出的义项", "changes.sense_ids")
    if set(sense_ids) == source_senses:
        _fail("原词条至少需保留一个义项", "changes.sense_ids")
    before = _entry_snapshot(entry)
    created = Entry.objects.create(
        summary=str(changes.get("summary") or "").strip(),
        identity_note=str(changes.get("identity_note") or "").strip(),
        usage_dialect=entry.usage_dialect,
        status=Entry.Status.DRAFT,
        created_by=actor,
        visibility=entry.visibility,
        metadata={"split_from_entry_id": entry.id},
    )
    # Readings remain on the original entry when only senses are split off.
    EntrySense.objects.filter(entry=entry, id__in=sense_ids).update(
        entry=created, bound_pronunciation=None
    )
    writing_ids = list(
        dict.fromkeys(int(value) for value in changes.get("writing_link_ids", []))
    )
    writings = list(
        entry.entry_writings.filter(id__in=writing_ids, is_current=True).select_related(
            "writing"
        )
    )
    if not writings:
        primary = (
            entry.entry_writings.filter(
                is_current=True, relation_type=EntryWriting.RelationType.PRIMARY
            )
            .exclude(status=EntryWriting.Status.REJECTED)
            .select_related("writing")
            .first()
        )
        writings = [primary] if primary else []
    for index, link in enumerate(writings):
        EntryWriting.objects.create(
            entry=created,
            writing=link.writing,
            relation_type=(
                EntryWriting.RelationType.PRIMARY
                if index == 0
                else EntryWriting.RelationType.ALTERNATE
            ),
            status=EntryWriting.Status.DRAFT,
            note=f"从词条 {entry.id} 拆分",
            created_by=actor,
        )
    entry.status = Entry.Status.DISPUTED
    entry.save(update_fields=["status", "updated_at"])
    return (
        grant,
        before,
        {"source": _entry_snapshot(entry), "created": _entry_snapshot(created)},
        _entry_label(entry),
    )


def _merge_entries(actor, canonical, changes):
    grant = _require_lexical(actor)
    source_ids = list(
        dict.fromkeys(int(value) for value in changes.get("source_entry_ids", []))
    )
    source_ids = [value for value in source_ids if value != canonical.id]
    sources = list(
        Entry.objects.select_for_update()
        .filter(id__in=source_ids)
        .select_related("usage_dialect")
    )
    if not source_ids or len(sources) != len(source_ids):
        _fail("请选择完整的待合并词条列表", "changes.source_entry_ids")
    if canonical.status == Entry.Status.REDIRECTED:
        _fail("不能将已跳转词条作为合并目标", "target_id")
    before = {
        "canonical": _entry_snapshot(canonical),
        "sources": [_entry_snapshot(item) for item in sources],
    }
    for source in sources:
        source.status = Entry.Status.REDIRECTED
        source.canonical_entry = canonical
        source.save(update_fields=["status", "canonical_entry", "updated_at"])
    canonical.status = Entry.Status.REVIEWED
    canonical.save(update_fields=["status", "updated_at"])
    after = {
        "canonical": _entry_snapshot(canonical),
        "sources": [_entry_snapshot(item) for item in sources],
    }
    return grant, before, after, _entry_label(canonical)


def _link_concept(actor, sense, changes):
    grant = _require_lexical(actor)
    try:
        concept = Concept.objects.get(pk=changes.get("concept_id"))
    except (Concept.DoesNotExist, TypeError, ValueError):
        _fail("请选择有效的概念", "changes.concept_id")
    relation = changes.get("relation_type", EntrySenseConcept.RelationType.EXACT)
    _choice(relation, EntrySenseConcept.RelationType.choices, "changes.relation_type")
    before = {
        "sense_id": sense.id,
        "concept_links": list(
            sense.concept_links.values("concept_id", "relation_type", "note")
        ),
    }
    link, created = EntrySenseConcept.objects.get_or_create(
        sense=sense,
        concept=concept,
        relation_type=relation,
        defaults={"note": str(changes.get("note") or "").strip(), "created_by": actor},
    )
    after = {
        "link_id": link.id,
        "created": created,
        "concept_id": concept.id,
        "relation_type": relation,
    }
    return grant, before, after, f"{sense.gloss[:160]} → {concept.label}"


def _competing_support(actor, ids, recording, revision, entry, sense):
    if not ids:
        return []
    from .v2_views import visible_evidence_for_user

    # Require the same supporting link, not two different links on one source.
    links = EvidenceLink.objects.select_for_update().filter(
        evidence_id__in=ids,
        recording=recording,
        relation_type=EvidenceLink.RelationType.SUPPORTS,
    )
    linked = list(links.values_list("evidence_id", flat=True))
    sources = list(visible_evidence_for_user(actor).filter(pk__in=linked))
    if len(sources) != len(set(ids)) or any(
        not isinstance(row.source_metadata, dict)
        or row.source_metadata.get("recording_revision") != revision
        or row.source_metadata.get("recording_id", recording.pk) != recording.pk
        or row.source_metadata.get("target_entry_id") != entry.pk
        or row.source_metadata.get("target_sense_id") != (sense.pk if sense else None)
        for row in sources
    ):
        _fail("依据不可用或不支持当前版本的竞争解释", "evidence_ids")
    return sources


def _preserve_competing(actor, recording, changes, reason, evidence_ids):
    try:
        entry = Entry.objects.get(pk=changes.get("entry_id"))
    except (Entry.DoesNotExist, TypeError, ValueError):
        _fail("请选择竞争解释对应的词条", "changes.entry_id")
    grant = (
        _grant_for(actor, CuratorGrant.Role.LEXICAL)
        if is_lexical_curator(actor)
        else _require_regional(actor, recording.usage_dialect)
    )
    revision = serializers.DateTimeField().to_representation(recording.updated_at)
    if changes.get("revision") != revision:
        _fail("录音已更新，请重新试听后处理", "changes.revision")
    sense = None
    if changes.get("sense_id"):
        try:
            sense = EntrySense.objects.get(pk=changes["sense_id"], entry=entry)
        except EntrySense.DoesNotExist:
            _fail("义项必须属于竞争词条", "changes.sense_id")
    if RecordingEntryLink.objects.filter(
        recording=recording,
        entry=entry,
        role=RecordingEntryLink.Role.COMPETING,
        is_current=True,
    ).exists():
        _fail("这个竞争解释已经存在", "changes.entry_id")
    evidence = _competing_support(
        actor, evidence_ids, recording, revision, entry, sense
    )
    before = _recording_snapshot(recording)
    link = RecordingEntryLink.objects.create(
        recording=recording,
        entry=entry,
        sense=sense,
        role=RecordingEntryLink.Role.COMPETING,
        status=RecordingEntryLink.Status.DISPUTED,
        created_by=actor,
        reviewed_by=actor,
        review_reason=reason,
        reviewed_at=timezone.now(),
    )
    after = {
        "recording": before,
        "competing_link": {
            "id": link.id,
            "entry_id": entry.id,
            "sense_id": link.sense_id,
            "role": link.role,
            "status": link.status,
        },
    }
    # Attach the judgment to the protected action only. A public claim link
    # would expose review text through the recording's evidence list.
    evidence.append(
        EvidenceRecord.objects.create(
            source_type=EvidenceRecord.SourceType.USER_STATEMENT,
            original_text=reason,
            contributor=actor,
            citation="整理员竞争解释听辨",
            source_metadata={
                "recording_id": recording.pk,
                "recording_revision": revision,
                "target_entry_id": entry.pk,
                "target_sense_id": link.sense_id,
                "competing_link_id": link.pk,
            },
        )
    )
    return (
        grant,
        before,
        after,
        f"{str(recording)[:120]} ↔ {_entry_label(entry)}",
        evidence,
    )


def _require_visible_targets(actor, target_type, target_id, changes):
    # Reuse the API visibility boundary, including controlled submission media.
    # Import lazily because the views call this service.
    from .v2_views import visible_entries_for_user, visible_recordings_for_user

    def object_id(value):
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            _fail("对象编号无效", "changes")

    target_id = object_id(target_id)
    source_values = changes.get("source_entry_ids", [])
    if not isinstance(source_values, list):
        _fail("待合并词条必须是编号列表", "changes.source_entry_ids")
    source_ids = {object_id(value) for value in source_values}
    entry_ids = set(source_ids)
    if changes.get("entry_id"):
        entry_ids.add(object_id(changes["entry_id"]))
    recording_ids = []
    child_model = {
        "sense": EntrySense,
        "writing": EntryWriting,
        "pronunciation": PronunciationVariant,
        "recording_link": RecordingEntryLink,
    }.get(target_type)
    child = None
    if target_type == "entry":
        entry_ids.add(target_id)
    elif target_type == "recording":
        recording_ids.append(target_id)
    elif child_model:
        child = child_model.objects.filter(pk=target_id).first()
        if child:
            entry_ids.add(child.entry_id)
            if target_type == "recording_link":
                recording_ids.append(child.recording_id)
            elif target_type == "pronunciation" and "revision" in changes:
                # Lock possible references before their parent, including
                # currently invisible clips that could become eligible.
                recording_ids.extend(
                    RecordingEntryLink.objects.filter(
                        entry_id=child.entry_id,
                        recording__usage_dialect_id=child.dialect_id,
                    ).values_list("recording_id", flat=True)
                )
    # Match withdrawal: lock recordings before their generated entries.
    recording_ids.extend(
        Recording.objects.filter(media__generated_entry_id__in=entry_ids).values_list(
            "pk", flat=True
        )
    )
    list(
        Recording.objects.select_for_update()
        .filter(pk__in=recording_ids)
        .order_by("pk")
    )
    list(Entry.objects.select_for_update().filter(pk__in=entry_ids).order_by("pk"))
    if child is not None:
        locked_child = (
            child_model.objects.select_for_update().filter(pk=target_id).first()
        )
        if locked_child is None:
            _fail("待整理对象不存在", "target_id")
        if locked_child.entry_id != child.entry_id or (
            target_type == "recording_link"
            and locked_child.recording_id != child.recording_id
        ):
            _fail("对象关联已变化，请重新检查后重试", "target_id")
    entries = visible_entries_for_user(actor)
    recordings = visible_recordings_for_user(actor)
    if target_type == "entry":
        allowed = entries.filter(pk=target_id).exists()
    elif target_type == "recording":
        allowed = recordings.filter(pk=target_id).exists()
    elif child_model:
        objects = child_model.objects.filter(pk=target_id, entry__in=entries)
        if target_type == "recording_link":
            objects = objects.filter(recording__in=recordings)
        allowed = objects.exists()
    else:
        allowed = True
    if not allowed:
        _fail("待整理对象不存在或不可访问", "target_id")
    if source_ids and entries.filter(pk__in=source_ids).count() != len(source_ids):
        _fail("待合并词条不存在或不可访问", "changes.source_entry_ids")
    if changes.get("entry_id") and not entries.filter(pk=changes["entry_id"]).exists():
        _fail("关联词条不存在或不可访问", "changes.entry_id")


@transaction.atomic
def perform_curation_action(actor, validated_data, *, station_scope=None):
    action_type = validated_data["action_type"]
    target_type = validated_data["target_type"]
    target_id = validated_data["target_id"]
    changes = validated_data.get("changes") or {}
    reason = str(validated_data["reason"]).strip()
    is_recording_narrow = (
        action_type == CurationAction.ActionType.NARROW_SCOPE
        and target_type == CurationAction.TargetType.RECORDING
    )
    receipt = None
    evidence_ids = validated_data.get("evidence_ids")
    # Competing explanations validate sources only after locking both targets.
    evidence = (
        []
        if action_type == CurationAction.ActionType.PRESERVE_COMPETING
        else _load_evidence(
            evidence_ids,
            required=action_type in EVIDENCE_REQUIRED_ACTIONS
            and not is_recording_narrow,
        )
    )

    _require_visible_targets(actor, target_type, target_id, changes)
    reviewed_obj = None

    try:
        if action_type == CurationAction.ActionType.REVIEW:
            grant, before, after, label, reviewed_obj = _review(
                actor, target_type, target_id, changes, reason, station_scope
            )
        elif action_type == CurationAction.ActionType.NARROW_SCOPE:
            quick_recording = is_recording_narrow and not evidence
            grant, before, after, label, receipt = _narrow_scope(
                actor, target_type, target_id, changes, quick_recording=quick_recording
            )
            if quick_recording:
                evidence = _record_narrow_judgment(
                    actor,
                    target_id,
                    reason,
                    changes["revision"],
                    after["usage_dialect"],
                )
        elif action_type == CurationAction.ActionType.SPLIT_ENTRY:
            if target_type != CurationAction.TargetType.ENTRY:
                _fail("拆分操作的对象必须是词条", "target_type")
            entry = (
                Entry.objects.select_for_update()
                .select_related("usage_dialect")
                .get(pk=target_id)
            )
            grant, before, after, label = _split_entry(actor, entry, changes)
        elif action_type == CurationAction.ActionType.MERGE_ENTRIES:
            if target_type != CurationAction.TargetType.ENTRY:
                _fail("合并操作的目标必须是词条", "target_type")
            canonical = (
                Entry.objects.select_for_update()
                .select_related("usage_dialect")
                .get(pk=target_id)
            )
            grant, before, after, label = _merge_entries(actor, canonical, changes)
        elif action_type == CurationAction.ActionType.LINK_CONCEPT:
            if target_type != CurationAction.TargetType.SENSE:
                _fail("概念只能关联到词条义项", "target_type")
            sense = lock_scope_child(EntrySense, target_id, Entry, "entry")
            grant, before, after, label = _link_concept(actor, sense, changes)
        elif action_type == CurationAction.ActionType.PRESERVE_COMPETING:
            if target_type != CurationAction.TargetType.RECORDING:
                _fail("竞争解释必须指向一段录音", "target_type")
            recording = (
                Recording.objects.select_for_update()
                .select_related("usage_dialect")
                .get(pk=target_id)
            )
            grant, before, after, label, evidence = _preserve_competing(
                actor, recording, changes, reason, evidence_ids
            )
        elif action_type == CurationAction.ActionType.RESOLVE_LEGACY:
            if target_type != CurationAction.TargetType.LEGACY_CANDIDATE:
                _fail("整理操作必须指向词条建议", "target_type")
            from .sense_suggestions import accessible_candidates, decide
            from utils.exceptions.types.conflict import ConflictException

            candidate = LegacyReviewCandidate.objects.select_for_update().get(
                pk=target_id
            )
            grant = _require_lexical(actor)
            status = changes.get("status")
            _choice(
                status,
                [
                    (LegacyReviewCandidate.Status.ACCEPTED, ""),
                    (LegacyReviewCandidate.Status.REJECTED, ""),
                ],
                "changes.status",
            )
            if candidate.candidate_type == "sense_segmentation":
                before, after, label = decide(candidate, actor, changes, station_scope)
            else:
                if (
                    not accessible_candidates(station_scope)
                    .filter(pk=candidate.pk, status="pending")
                    .exists()
                ):
                    raise ConflictException("建议已变化，请刷新。")
                if status == "accepted":
                    _fail("缺少可执行的整理方案，不能采纳", "changes.status")
                before = {"id": candidate.pk, "status": candidate.status}
                candidate.status = status
                candidate.save(update_fields=["status", "updated_at"])
                after = {**before, "status": status}
                label = candidate.get_candidate_type_display()
        else:
            _fail("不支持该整理操作")
    except (
        Entry.DoesNotExist,
        EntrySense.DoesNotExist,
        EntryWriting.DoesNotExist,
        PronunciationVariant.DoesNotExist,
        Recording.DoesNotExist,
        RecordingEntryLink.DoesNotExist,
        LegacyReviewCandidate.DoesNotExist,
    ):
        _fail("待整理对象不存在", "target_id")

    captured_at = timezone.now()
    if grant is None and not actor.is_superuser:
        _fail("授权已失效，请重新检查整理权限")
    if grant is not None:
        if not (
            grant.revoked_at is None
            and grant.valid_from <= captured_at < grant.valid_until
        ):
            _fail("授权已失效，请重新检查整理权限")
        authority_snapshot = {
            "version": 1,
            "status": "captured",
            "captured_at": captured_at.isoformat(),
            "mode": "grant",
            "grant_id": grant.id,
            "role": grant.role,
            "dialect": _dialect_snapshot(grant.dialect),
            "valid_from": grant.valid_from.isoformat(),
            "valid_until": grant.valid_until.isoformat(),
            "revoked_at": None,
        }
    else:
        authority_snapshot = {
            "version": 1,
            "status": "captured",
            "captured_at": captured_at.isoformat(),
            "mode": "staff",
            "role": "staff",
            "dialect": None,
        }
    action = CurationAction.objects.create(
        actor=actor,
        grant=grant,
        action_type=action_type,
        target_type=target_type,
        target_id=target_id,
        target_label=label,
        before_snapshot=before,
        after_snapshot=after,
        authority_snapshot=authority_snapshot,
        reason=reason,
    )
    if evidence:
        action.evidence.set(evidence)
    if action_type == CurationAction.ActionType.REVIEW and reviewed_obj is not None:
        _notify_curation_review(
            actor=actor,
            target_type=target_type,
            obj=reviewed_obj,
            before=before,
            after=after,
            label=label,
            reason=reason,
        )
    action.recording_receipt = receipt
    return action
