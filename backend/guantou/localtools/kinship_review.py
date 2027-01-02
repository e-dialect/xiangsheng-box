"""One additional local expression per editorial decision, on an existing pack."""

from copy import deepcopy
from hashlib import sha256

from django import forms
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import transaction

from inbox.models import Notification

from guantou.models import Entry, EntrySense, EntrySenseConcept, EntryWriting
from lexicon.queries import public_concepts, public_expression_links

from .models import MaterialPack, MaterialRevision


class ReturnForm(forms.Form):
    mail = forms.IntegerField(
        label="本人收到的称谓投稿编号", min_value=1, max_value=2**53 - 1
    )
    reason = forms.CharField(label="退回原因（投稿者可见）", max_length=300)


class MappingForm(forms.Form):
    mail = forms.IntegerField(
        label="本人收到的称谓投稿编号（纸面整理可留空）",
        required=False,
        min_value=1,
        max_value=2**53 - 1,
    )
    base = forms.SlugField(label="核对当前资料版本", max_length=40)
    version = forms.SlugField(label="新草稿版本", max_length=40)
    role = forms.CharField(label="稳定角色 ID", max_length=100)
    sense = forms.IntegerField(label="已审义项 ID", min_value=1, max_value=2**53 - 1)
    gloss = forms.CharField(label="核对义项原释义", widget=forms.Textarea)
    text = forms.CharField(label="已审主写法", max_length=120)
    usage = forms.CharField(
        label="公开用法条件（面背称、排行等，未知填 unknown）", max_length=400
    )
    evidence = forms.CharField(
        label="后台核对依据（来信编号或出处、页码、授权范围）", max_length=500
    )
    cleared = forms.BooleanField(
        label="已另行审核此角色、义项、适用点和条件，确认可以公开称谓与用法"
    )


def digest(gloss):
    return sha256(gloss.strip().encode()).hexdigest()


def verified_rows(point, ids):
    scope = [point]
    return (
        public_expression_links(scope)
        .filter(
            concept_id__in=public_concepts(scope).values("pk"),
            relation_type=EntrySenseConcept.RelationType.EXACT,
            sense_id__in=ids,
            sense__status=EntrySense.Status.REVIEWED,
            sense__entry__status=Entry.Status.REVIEWED,
            sense__entry__usage_dialect_id=point,
            sense__entry__entry_writings__status=EntryWriting.Status.REVIEWED,
            sense__entry__entry_writings__is_current=True,
            sense__entry__entry_writings__relation_type=EntryWriting.RelationType.PRIMARY,
        )
        .values_list(
            "concept__code",
            "sense_id",
            "sense__entry_id",
            "sense__entry__entry_writings__writing__text",
            "sense__gloss",
        )
    )


def current_keys(point, ids):
    return {
        (code, sense, entry, text, digest(gloss))
        for code, sense, entry, text, gloss in verified_rows(point, ids)
    }


def visible_payload(revision, scope):
    """Never fall back to exposing a withdrawn contribution as unbound text."""
    payload = revision.payload
    ids = {
        t.get("sense_id")
        for n in payload["nodes"]
        for t in n.get("terms", [])
        if "_reviewed_gloss" in t
    }
    if not ids:
        return payload
    point = revision.pack.dialect_id
    keys = current_keys(point, ids) if scope is None or point in scope else set()

    def keep(node, term):
        return (
            "_reviewed_gloss" not in term
            or isinstance(term["_reviewed_gloss"], str)
            and (
                node.get("concept_code"),
                term.get("sense_id"),
                term.get("sense_entry_id"),
                term["text"],
                term["_reviewed_gloss"],
            )
            in keys
        )

    return {
        **payload,
        "nodes": [
            (
                {**node, "terms": [t for t in node.get("terms", []) if keep(node, t)]}
                if "terms" in node
                else node
            )
            for node in payload["nodes"]
        ],
    }


def candidate(base, data, reviewer):
    if (
        base.pack.kind != MaterialPack.Kind.KINSHIP
        or not base.published_at
        or not base.available
        or base.version != data["base"]
    ):
        raise ValidationError("请基于当前在用的亲属资料重新审校")
    payload = deepcopy(base.payload)
    node = next((n for n in payload["nodes"] if n["id"] == data["role"]), None)
    if not node or not node.get("concept_code") or node["id"] == payload["selfId"]:
        raise ValidationError("请先核对角色与概念对应关系")
    terms = node.setdefault("terms", [])
    if any(
        t.get("sense_id") == data["sense"] or t.get("text") == data["text"]
        for t in terms
    ):
        raise ValidationError("同角色已有该义项或写法，请另行核对，不能覆盖旧证据")
    keys = current_keys(base.pack.dialect_id, [data["sense"]])
    entries = {
        entry
        for code, _, entry, text, gloss in keys
        if code == node["concept_code"]
        and text == data["text"]
        and gloss == digest(data["gloss"])
    }
    if len(entries) != 1:
        raise ValidationError(
            "需要本点公开、已审、主写法与释义一致且概念精确对应的义项"
        )
    terms.append(
        dict(
            text=data["text"],
            usage=data["usage"],
            status="bound",
            sense_id=data["sense"],
            sense_entry_id=entries.pop(),
            _mapping_version=data["version"],
            _reviewed_gloss=digest(data["gloss"]),
        )
    )
    payload["_mapping_base"] = base.version
    return MaterialRevision(
        pack=base.pack,
        version=data["version"],
        payload=payload,
        title=base.title,
        accent=base.accent,
        source=base.source,
        source_url=base.source_url,
        rights=f'{base.rights}\n{data["version"]} · {data["role"]} · {data["sense"]} · {reviewer.pk} · {data["evidence"]}',
    )


def own_lead(mail_id, reviewer, pack):
    lead = Notification.objects.filter(
        pk=mail_id,
        recipient=reviewer,
        public=False,
        actor__isnull=False,
        verb=Notification.Verb.SYSTEM,
        metadata__kinship_point=pack.dialect_id,
        metadata__kinship_ticket__isnull=False,
    ).first()
    if not lead:
        raise ValidationError("请核对本人收件箱与投稿方言点")
    return lead


def copies(lead):
    return Notification.objects.filter(
        actor_id=lead.actor_id,
        verb=Notification.Verb.SYSTEM,
        metadata__kinship_ticket=lead.metadata["kinship_ticket"],
    )


@transaction.atomic
def return_lead(base, form, reviewer):
    pack = MaterialPack.objects.select_for_update().get(pk=base.pack_id)
    if pack.active_revision_id != base.pk or not form.is_valid():
        raise ValidationError("请重新核对投稿与当前版本")
    lead = own_lead(form.cleaned_data["mail"], reviewer, pack)
    tickets = copies(lead)
    if tickets.filter(metadata__kinship_draft__isnull=False).exists():
        raise ValidationError("该投稿已审核，请核查原处理记录")
    if lead.metadata.get("kinship_returned"):
        raise ValidationError("该投稿已退回")
    for item in tickets:
        item.metadata = {**item.metadata, "kinship_returned": True}
        item.save(update_fields=["metadata"])
    receipt(
        reviewer,
        lead.actor_id,
        base,
        "returned",
        "退回补证：" + form.cleaned_data["reason"],
    )


@transaction.atomic
def prepare_mapping(base, form, reviewer):
    pack = MaterialPack.objects.select_for_update().get(pk=base.pack_id)
    if pack.active_revision_id != base.pk or not form.is_valid():
        raise ValidationError("基版或审核信息已失效，请重新核对")
    draft = candidate(pack.active_revision, form.cleaned_data, reviewer)
    mail_id = form.cleaned_data.get("mail")
    lead = None
    if mail_id:
        lead = own_lead(mail_id, reviewer, pack)
        draft.rights += f" · 来信 {mail_id}"
    existing = pack.materialrevision_set.filter(version=draft.version).first()
    if existing:
        if (
            not existing.published_at
            and existing.payload == draft.payload
            and existing.rights == draft.rights
        ):
            return existing, False
        raise ValidationError("版本已占用，请重新核对")
    if lead:
        # Copies share a ticket. The exact point pack is locked above.
        tickets = copies(lead)
        if lead.metadata.get("kinship_returned"):
            raise ValidationError("该投稿已退回，需补充资料重新提交")
        if tickets.filter(metadata__kinship_draft__isnull=False).exists():
            raise ValidationError("该投稿已有映射草稿，请核查原处理记录")
    draft.full_clean()
    draft.save()
    if lead:
        for copy in tickets.order_by("id"):
            copy.metadata = {**copy.metadata, "kinship_draft": draft.pk}
            copy.save(update_fields=["metadata"])
        receipt(reviewer, lead.actor_id, draft, "mapped", "称谓映射已审核，等待发布")
    return draft, True


def receipt(actor, recipient_id, draft, status, message):
    Notification.objects.create(
        actor=actor,
        recipient_id=recipient_id,
        verb=Notification.Verb.CURATION_REVIEW,
        public=False,
        related_object=draft,
        description=f"{message}（{draft.version}）",
        metadata={
            "title": "称谓投稿进度",
            "action_type": "kinship",
            "status": status,
            "reason": message,
        },
    )


def notify_switch(previous, current, actor):
    def versions(revision):
        if not revision or revision.pack.kind != MaterialPack.Kind.KINSHIP:
            return set()
        return {
            t["_mapping_version"]
            for n in revision.payload["nodes"]
            for t in n.get("terms", [])
            if isinstance(t.get("_mapping_version"), str)
        }

    before, after = versions(previous), versions(current)
    if before == after:
        return
    drafts = MaterialRevision.objects.filter(
        pack_id=(previous or current).pack_id, version__in=before ^ after
    )
    for draft in drafts:
        mapped = Notification.objects.filter(
            related_content_type=ContentType.objects.get_for_model(draft),
            related_object_id=str(draft.pk),
            verb=Notification.Verb.CURATION_REVIEW,
            public=False,
            metadata__action_type="kinship",
            metadata__status="mapped",
        ).first()
        if mapped:
            if draft.version in after:
                receipt(
                    actor or mapped.actor,
                    mapped.recipient_id,
                    draft,
                    "published",
                    "称谓映射已发布",
                )
            else:
                receipt(
                    actor or mapped.actor,
                    mapped.recipient_id,
                    draft,
                    "reverted",
                    "该映射已退出当前版本",
                )


def check_publication(pack, revision):
    if pack.kind != MaterialPack.Kind.KINSHIP:
        return
    if not revision.published_at and "_mapping_base" in revision.payload:
        current = pack.active_revision
        if (
            not current
            or not current.available
            or current.version != revision.payload["_mapping_base"]
        ):
            raise ValidationError("基版已变，请基于在用版本重新审校")
    if visible_payload(revision, None) != revision.payload:
        raise ValidationError("映射依据已变，请重新审校")
