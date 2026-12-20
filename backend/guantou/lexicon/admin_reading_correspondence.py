"""Staff-only review of an existing single-character pronunciation."""

import hashlib
import json

from django.contrib import messages
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import HttpResponseNotAllowed, HttpResponseNotFound
from django.shortcuts import redirect
from django.template.response import TemplateResponse

from guantou.models import EntryWriting, PronunciationVariant

from .queries import public_entries, with_expression_details
from .reading_correspondence import (
    KEY,
    _candidate,
    _fingerprint,
    _proofs,
    _supported,
    approved_references,
    character_annotations,
    mandarin,
    review_actions,
    review_correspondence,
)
from .reading_examples import public_reading_records
from .views import station_scope
from .written_forms import matching_senses

SALT = "admin.single-character-correspondence"


def choices(scope, writing, item, variant, current):
    """Look up references again on POST. The form accepts IDs, never a position."""
    candidate = _candidate(item, writing, scope)
    if not candidate or candidate.pk != variant.pk:
        return {}, {}, ""
    if item.entry.lexicon_sources:
        row = (
            public_reading_records(scope)
            .filter(
                entry_id=item.entry_id,
                headword=writing,
                literary_revision__isnull=False,
            )
            .select_related("literary_revision", "evidence")
            .first()
        )
        if not row:
            return {}, {}, ""
        original = (
            mandarin(row.raw.get("汉语拼音")) if isinstance(row.raw, dict) else ""
        )
        if not current.get("group") or current.get("variant_id") != variant.pk:
            return {}, {}, original
        return (
            {str(row.evidence_id): row.evidence},
            {str(row.literary_revision.pk): (row, None)},
            original,
        )
    proofs = {
        str(eid): proof
        for (_, eid), proof in _proofs([variant.pk]).items()
        if _supported(proof, variant, writing)
    }
    references = approved_references(scope, writing) if proofs else {}
    return proofs, {str(pk): value for pk, value in references.items()}, ""


@transaction.atomic
def correspondence_editor(model_admin, request, variant_id):
    if not (
        request.user.is_active and request.user.is_staff and request.user.is_superuser
    ):
        raise PermissionDenied
    if request.method not in ("GET", "POST"):
        return HttpResponseNotAllowed(["GET", "POST"])
    scope = station_scope(request)
    rows = PronunciationVariant.objects.filter(
        pk=variant_id, entry__in=public_entries(scope)
    ).exclude(status=PronunciationVariant.Status.REJECTED)
    if scope is not None:
        rows = rows.filter(dialect_id__in=scope)
    if request.method == "POST":
        rows = rows.select_for_update()
    variant = rows.first()
    if not variant or not model_admin.has_change_permission(request, variant):
        return HttpResponseNotFound()
    writing = (
        EntryWriting.objects.filter(
            entry_id=variant.entry_id,
            is_current=True,
            relation_type="primary",
            status="reviewed",
        )
        .values_list("writing__text", flat=True)
        .first()
    )
    if not writing or len(writing) != 1:
        return HttpResponseNotFound()
    senses = list(
        with_expression_details(
            matching_senses(scope, writing)
            .filter(entry_id=variant.entry_id, status="reviewed")
            .order_by("sense_number"),
            scope,
            "entry",
        )
    )
    if not senses:
        return HttpResponseNotFound()
    selected = request.GET.get("sense", str(senses[0].pk))
    item = next((s for s in senses if str(s.pk) == selected), None)
    if item is None:
        return HttpResponseNotFound()
    _, answers = character_annotations(scope, writing, [item])
    current = answers.get(item.pk, {})
    last = review_actions([variant_id]).filter(after_snapshot__sense_id=item.pk).first()
    previous = bool(last and last.after_snapshot.get(KEY))
    proofs, references, original = choices(scope, writing, item, variant, current)
    state = [
        request.user.pk,
        getattr(request, "station_key", ""),
        writing,
        _fingerprint(item, variant),
        variant.status,
        last.pk if last else None,
        current,
        sorted(proofs),
        [
            (
                pk,
                row.evidence_id,
                row.literary_revision.rhyme,
                row.literary_revision.checksum,
                action_id,
            )
            for pk, (row, action_id) in sorted(references.items())
        ],
    ]
    digest = hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()
    error = ""
    if request.method == "POST":
        try:
            if set(request.POST) - {
                "csrfmiddlewaretoken",
                "intent",
                "snapshot",
                "proof",
                "reference",
            } or any(len(values) != 1 for _, values in request.POST.lists()):
                raise ValidationError("提交字段无效。")
            if (
                signing.loads(request.POST.get("snapshot", ""), salt=SALT, max_age=1800)
                != digest
            ):
                raise signing.BadSignature
            intent = request.POST.get("intent")
            proof = proofs.get(request.POST.get("proof"))
            ref = references.get(request.POST.get("reference"))
            if intent == "withdraw" and previous:
                position = reference_id = evidence_id = None
            elif intent == "approve" and not current.get("approved") and proof and ref:
                record, action_id = ref
                evidence_id = proof.pk
                position = record.literary_revision.rhyme
                reference_id = record.literary_revision.pk if action_id else None
            else:
                raise ValidationError("请从当前同字资料中选择已核实的证据和校勘。")
            review_correspondence(
                actor=request.user,
                scope=scope,
                sense_id=item.pk,
                variant_id=variant.pk,
                evidence_id=evidence_id,
                writing=writing,
                position=position,
                reference_id=reference_id,
            )
        except signing.BadSignature:
            error = "资料、核定状态或会话已更新，请重新核对。"
        except ValidationError as exc:
            error = " ".join(exc.messages)
        else:
            model_admin.message_user(
                request,
                "已撤回对应。" if intent == "withdraw" else "已核准对应。",
                messages.SUCCESS,
            )
            return redirect(request.path + "?sense=" + str(item.pk))
    return TemplateResponse(
        request,
        "admin/guantou/pronunciationvariant/correspondence.html",
        model_admin._tone_context(
            request,
            title="单字音韵对应",
            writing=writing,
            variant=variant,
            item=item,
            senses=senses,
            original=original,
            current=current,
            previous=previous,
            proofs=proofs,
            references=references,
            snapshot=signing.dumps(digest, salt=SALT),
            error=error,
            own_book=bool(item.entry.lexicon_sources),
            current_ref=(
                str(last.after_snapshot[KEY].get("reference_id")) if previous else ""
            ),
        ),
        status=400 if error else 200,
    )
