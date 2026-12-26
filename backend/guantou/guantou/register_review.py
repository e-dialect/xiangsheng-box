"""Suggestions are private until an administrator adopts their exact target."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework import serializers

from lexicon.models import RegisterSuggestion
from .models import Entry, PronunciationVariant
from .pronunciation_register import (
    _reading,
    _units,
    _primary_writings,
    reading_register_annotations,
    store_reading_register,
    REGISTER_TYPES,
)
from .suggestion_review import review_authority, record_decision


def _combined(variant, writing, units):
    clean = _units(writing, units)
    if not clean or writing != _primary_writings([variant.entry_id]).get(
        variant.entry_id
    ):
        raise ValidationError("请按当前词形逐字选择文读或白读")
    if variant.status != "reviewed" or not variant.entry.visibility:
        raise ValidationError("此读音已变更，请重新核对")
    if variant.reading_type in REGISTER_TYPES:
        raise ValidationError("这条读音已有文白标注")
    previous = reading_register_annotations([variant]).get(variant.pk)
    if previous:
        for old, new in zip(previous["units"], clean):
            if old["stratum"] and new["stratum"]:
                raise ValidationError("已有标注，请只补充未标字")
            if old["stratum"]:
                new["stratum"] = old["stratum"]
    return clean


@transaction.atomic
def submit_suggestion(variant, user, payload):
    if not isinstance(payload, dict) or payload.keys() - {"writing", "units", "reason"}:
        raise serializers.ValidationError("请提交当前读音的逐字建议")
    reason = payload.get("reason", "")
    if not isinstance(reason, str) or len(reason) > 400:
        raise serializers.ValidationError("请将说明限制在 400 字以内")
    target = PronunciationVariant.objects.select_for_update().get(pk=variant.pk)
    if _reading(target) != _reading(variant):
        raise serializers.ValidationError("读音已变更，请重新核对")
    writing = payload.get("writing")
    units = payload.get("units")
    try:
        _combined(target, writing, units)
    except ValidationError as exc:
        raise serializers.ValidationError(exc.messages) from exc
    try:
        with transaction.atomic():
            return RegisterSuggestion.objects.create(
                variant=target,
                author=user,
                writing=writing,
                units=units,
                reading=_reading(target),
                reason=reason.strip(),
            )
    except IntegrityError as exc:
        if RegisterSuggestion.objects.filter(
            variant=target, author=user, status="pending"
        ).exists():
            raise serializers.ValidationError("已有建议待审核，请勿重复提交") from exc
        raise


@transaction.atomic
def review_suggestion(pk, reviewer, accept, reason="", scope=None):
    from .v2_views import visible_entries_for_user

    item = RegisterSuggestion.objects.select_for_update().get(pk=pk)
    variant = PronunciationVariant.objects.select_for_update().get(pk=item.variant_id)
    entry = Entry.objects.select_for_update().get(pk=variant.entry_id)
    grants = review_authority(reviewer, (variant.dialect,), scope)
    if (
        item.reading.get("dialect_id") != variant.dialect_id
        or item.reading.get("entry_id") != entry.pk
    ):
        raise PermissionDenied
    if scope is not None and entry.usage_dialect_id not in scope:
        raise PermissionDenied
    if item.status != "pending":
        raise ValidationError("该建议已处理")
    if accept:
        if (
            entry.status == Entry.Status.REDIRECTED
            or not visible_entries_for_user(None).filter(pk=variant.entry_id).exists()
        ):
            raise ValidationError("关联词条已不可见")
        if _reading(variant) != item.reading:
            raise ValidationError("原读音已更新，不能直接采纳旧建议")
        units = _combined(variant, item.writing, item.units)
        store_reading_register(
            variant,
            {"writing": item.writing, "units": units, "evidence_id": None},
            reviewer,
            expected_reading=item.reading,
            reviewed_suggestion=item,
        )
    item.status = "accepted" if accept else "returned"
    item.reviewer = reviewer
    item.reviewed_at = timezone.now()
    item.save(update_fields=["status", "reviewer", "reviewed_at"])
    record_decision(item, reviewer, grants, reason, entry.pk, variant.dialect_id)
    return item
