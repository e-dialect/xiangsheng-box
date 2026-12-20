from django.db import transaction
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


@transaction.atomic
def submit_suggestion(*, actor, entry_id, data):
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
    original = (
        entry.summary
        if values["field"] == EntrySuggestion.Field.SUMMARY
        else _display_writing(entry)
    )
    if (
        values["entry_version"] != entry.updated_at
        or values["original_value"] != original
    ):
        raise serializers.ValidationError("词条已更新，请核对原文后重新提交")
    if values["proposed_value"] == original.strip():
        raise serializers.ValidationError({"proposed_value": "建议值与原文相同"})
    return EntrySuggestion.objects.create(
        entry=entry, original_entry_id=entry.pk, contributor=actor, **values
    )
