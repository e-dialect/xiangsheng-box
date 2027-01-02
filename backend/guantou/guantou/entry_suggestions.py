from django.db import IntegrityError, transaction
from django.db.models import Prefetch
from lexicon.credits import public_note
from lexicon.presentation import public_evidenced_gloss
from siteconfig.stations import require_action
from .orthography import public_books, recording_prefetch
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, NotFound

from .models import Dialect, Entry, EntrySuggestion, WritingForm
from .v2_serializers import _display_writing


class SuggestionInput(serializers.Serializer):
    field = serializers.ChoiceField(choices=EntrySuggestion.Field.choices)
    entry_version = serializers.DateTimeField()
    original_value = serializers.CharField(allow_blank=True, trim_whitespace=False)
    proposed_value = serializers.CharField(max_length=2000)
    dialect_id = serializers.PrimaryKeyRelatedField(
        source="dialect", queryset=Dialect.objects.all()
    )
    explanation = serializers.CharField(max_length=2000)
    source = serializers.CharField(max_length=1000)

    def validate(self, attrs):
        limit = WritingForm._meta.get_field("text").max_length
        if (
            attrs["field"] == EntrySuggestion.Field.WRITING
            and len(attrs["proposed_value"]) > limit
        ):
            raise serializers.ValidationError(
                {"proposed_value": f"写法不能超过 {limit} 个字符"}
            )
        return attrs


def public_entry_prefetch(prefix=""):
    # Match EntrySerializer, including public recording votes and source credit.
    return (
        recording_prefetch(prefix),
        Prefetch(
            prefix + "dictionary_records",
            queryset=public_books(),
            to_attr="public_book_sources",
        ),
        prefix + "entry_writings__writing",
    )


def public_value(entry, field, *, prefetched=False):
    if field == EntrySuggestion.Field.SUMMARY:
        records = (
            entry.public_book_sources
            if prefetched
            else public_books().filter(entry_id=entry.pk)
        )
        return public_note(public_evidenced_gloss(entry.summary, records))
    if not prefetched:
        entry = Entry.objects.prefetch_related(*public_entry_prefetch()).get(
            pk=entry.pk
        )
    return _display_writing(entry)


@transaction.atomic
def submit_suggestion(*, actor, entry_id, data, request=None):
    from .v2_views import visible_entries_for_user

    if not actor.is_authenticated or not actor.is_active:
        raise PermissionDenied()
    entry = (
        Entry.objects.select_for_update()
        .filter(pk=entry_id, visibility=True)
        .exclude(status=Entry.Status.REDIRECTED)
        .first()
    )
    # Check the public dictionary after locking the entry. Its nullable
    # submission joins cannot be part of PostgreSQL's FOR UPDATE query.
    if entry is None or not visible_entries_for_user(None).filter(pk=entry.pk).exists():
        raise NotFound()
    form = SuggestionInput(data=data)
    form.is_valid(raise_exception=True)
    values = form.validated_data
    # Writing links can change without advancing the parent timestamp.
    if request is not None:
        require_action(request, "correction", values["dialect"].pk)
        require_action(request, "correction", entry.usage_dialect_id)
    original = public_value(entry, values["field"])
    if (
        values["entry_version"] != entry.updated_at
        or values["original_value"] != original
    ):
        raise serializers.ValidationError("词条已更新，请核对原文后重新提交")
    if values["proposed_value"] == original.strip():
        raise serializers.ValidationError({"proposed_value": "建议值与原文相同"})
    try:
        with transaction.atomic():
            return EntrySuggestion.objects.create(
                entry=entry, original_entry_id=entry.pk, contributor=actor, **values
            )
    except IntegrityError:
        if EntrySuggestion.objects.filter(
            entry=entry, contributor=actor, field=values["field"], status="pending"
        ).exists():
            raise serializers.ValidationError("这个字段已有待审核的建议，请勿重复提交")
        raise
