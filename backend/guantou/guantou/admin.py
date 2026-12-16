from django.contrib import admin
from django import forms
from django.contrib import messages
from django.db import transaction
from django.db.models import F, Q
from django.core.paginator import Paginator
from .recording_locations import location_scopes, read_observation
from django.urls import reverse, path
from django.utils.html import format_html
from django.template.response import TemplateResponse
from django.shortcuts import redirect
from django.core.exceptions import PermissionDenied
from django.http import HttpResponseNotFound
from .v2_permissions import regional_curator_scope_ids, active_curator_grants
from .reading_scheme import plan_values, citation_plan

from .models import (
    AdministrativePlace,
    LocationAccess,
    RecordingLocation,
    Concept,
    CircleMembership,
    CurationAction,
    CuratorApplication,
    CuratorGrant,
    Dialect,
    DialectCircle,
    Entry,
    EntryBookmark,
    EntrySense,
    EntrySenseConcept,
    EntryWriting,
    EvidenceLink,
    EvidenceRecord,
    LegacyReviewCandidate,
    PronunciationVariant,
    Recording,
    RecordingEntryLink,
    UsageAttestation,
    WritingForm,
)


class EntryWritingInline(admin.TabularInline):
    model = EntryWriting
    extra = 0
    raw_id_fields = ("writing", "created_by")


class EntrySenseInline(admin.TabularInline):
    model = EntrySense
    extra = 0
    raw_id_fields = ("created_by",)


class RecordingEntryLinkInline(admin.TabularInline):
    model = RecordingEntryLink
    extra = 0
    raw_id_fields = (
        "entry",
        "sense",
        "supersedes",
        "created_by",
        "reviewed_by",
    )


@admin.register(Dialect)
class DialectAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "qualified_code_display",
        "name",
        "code",
        "parent",
        "sort_order",
    )
    list_filter = ("parent",)
    search_fields = ("name", "code", "description", "parent__name")
    autocomplete_fields = ("parent",)
    list_select_related = ("parent",)
    ordering = ("parent_id", "sort_order", "id")

    @admin.display(description="完整限定码", ordering="code")
    def qualified_code_display(self, obj):
        return obj.qualified_code


@admin.register(DialectCircle)
class DialectCircleAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "dialect", "is_active")
    list_filter = ("is_active",)
    search_fields = ("name", "description", "dialect__name")
    raw_id_fields = ("dialect",)


@admin.register(CircleMembership)
class CircleMembershipAdmin(admin.ModelAdmin):
    list_display = ("id", "circle", "user", "created_at")
    raw_id_fields = ("circle", "user")


@admin.register(EntryBookmark)
class EntryBookmarkAdmin(admin.ModelAdmin):
    list_display = ("id", "entry", "user", "created_at")
    raw_id_fields = ("entry", "user")


@admin.register(Entry)
class EntryAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "summary",
        "identity_note",
        "usage_dialect",
        "status",
        "visibility",
        "updated_at",
    )
    list_filter = ("status", "visibility")
    search_fields = (
        "summary",
        "identity_note",
        "entry_writings__writing__text",
    )
    raw_id_fields = ("usage_dialect", "canonical_entry", "created_by")
    inlines = (EntryWritingInline, EntrySenseInline)


@admin.register(WritingForm)
class WritingFormAdmin(admin.ModelAdmin):
    list_display = ("id", "text", "normalized_text", "form_type", "language_tag")
    list_filter = ("form_type",)
    search_fields = ("text", "normalized_text")


@admin.register(EntrySense)
class EntrySenseAdmin(admin.ModelAdmin):
    list_display = ("id", "entry", "sense_number", "gloss", "status")
    list_filter = ("status",)
    search_fields = ("gloss", "usage_note", "entry__summary")
    raw_id_fields = ("entry", "created_by")


@admin.register(Concept)
class ConceptAdmin(admin.ModelAdmin):
    list_display = ("id", "code", "label", "updated_at")
    search_fields = ("code", "label", "definition")


@admin.register(EntrySenseConcept)
class EntrySenseConceptAdmin(admin.ModelAdmin):
    list_display = ("id", "sense", "concept", "relation_type", "created_at")
    list_filter = ("relation_type",)
    raw_id_fields = ("sense", "concept", "created_by")


@admin.register(PronunciationVariant)
class PronunciationVariantAdmin(admin.ModelAdmin):
    change_list_template = "admin/guantou/pronunciationvariant/change_list.html"
    list_display = (
        "id",
        "entry",
        "dialect",
        "ipa",
        "base_romanization",
        "surface_romanization",
        "reading_type",
        "status",
    )
    list_filter = ("reading_type", "status")
    search_fields = (
        "entry__summary",
        "ipa",
        "base_romanization",
        "surface_romanization",
    )
    raw_id_fields = ("entry", "dialect", "created_by")

    def get_urls(self):
        custom_urls = [
            path(
                "tone-plan/",
                self.admin_site.admin_view(self.tone_plan_list),
                name="guantou_pronunciationvariant_tone_plan",
            ),
            path(
                "tone-plan/<int:variant_id>/",
                self.admin_site.admin_view(self.tone_plan_edit),
                name="guantou_pronunciationvariant_tone_plan_edit",
            ),
        ]
        return custom_urls + super().get_urls()

    def _tone_scope(self, request):
        if request.user.is_superuser:
            return None
        scopes = set(regional_curator_scope_ids(request.user))
        station_scope = getattr(request, "station_scope_ids", None)
        if station_scope is not None:
            scopes.intersection_update(station_scope)
        return scopes

    def _tone_queryset(self, request):
        rows = (
            super()
            .get_queryset(request)
            .select_related("entry", "dialect")
            .prefetch_related("entry__entry_writings__writing")
        )
        scopes = self._tone_scope(request)
        if scopes is None:
            return rows
        return rows.filter(dialect_id__in=scopes)

    def get_queryset(self, request):
        return self._tone_queryset(request)

    def has_module_permission(self, request):
        if request.user.is_superuser:
            return True
        return bool(regional_curator_scope_ids(request.user))

    def has_view_permission(self, request, obj=None):
        if request.user.is_superuser:
            return True
        scopes = self._tone_scope(request)
        return bool(scopes) and (obj is None or obj.dialect_id in scopes)

    def has_change_permission(self, request, obj=None):
        # The regional workflow edits only plan fields through the dedicated form.
        # Preserve the standard Django change form for superusers.
        if request.user.is_superuser:
            return True
        return False

    def has_add_permission(self, request):
        return bool(request.user.is_superuser)

    def has_delete_permission(self, request, obj=None):
        return bool(request.user.is_superuser)

    def changelist_view(self, request, extra_context=None):
        if not request.user.is_superuser and regional_curator_scope_ids(request.user):
            return redirect("admin:guantou_pronunciationvariant_tone_plan")
        return super().changelist_view(request, extra_context)

    def _tone_context(self, request, **extra):
        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "莆仙本调校订",
            "has_view_permission": self.has_view_permission(request),
            "list_url": reverse("admin:guantou_pronunciationvariant_tone_plan"),
        }
        context.update(extra)
        return context

    def _tone_allowed(self, request, variant):
        if request.user.is_superuser:
            return True
        scopes = self._tone_scope(request)
        return bool(scopes) and variant.dialect_id in scopes

    def tone_plan_list(self, request):
        if not self.has_view_permission(request):
            raise PermissionDenied
        rows = self._tone_queryset(request)
        show_all = request.GET.get("all") == "1"
        tone_status = request.GET.get("tone_status", "").strip()
        if tone_status not in {"cross-book", "incomplete", "manual"}:
            tone_status = ""
        if tone_status == "cross-book":
            rows = rows.filter(plan_note__startswith="跨书异注")
        elif tone_status == "incomplete":
            rows = rows.filter(
                Q(plan_romanization="")
                | Q(plan_romanization__contains="□")
                | Q(plan_note__contains="待核")
            )
        elif tone_status == "manual":
            rows = rows.filter(plan_version="manual-v1")
        elif not show_all:
            rows = rows.exclude(plan_version="manual-v1")
        writing = request.GET.get("writing", "").strip()[:120]
        romanization = request.GET.get("romanization", "").strip()[:160]
        if writing:
            rows = rows.filter(
                entry__entry_writings__is_current=True,
                entry__entry_writings__writing__text__icontains=writing,
            )
        if romanization:
            rows = rows.filter(
                Q(base_romanization__icontains=romanization)
                | Q(surface_romanization__icontains=romanization)
                | Q(plan_romanization__icontains=romanization)
            )
        page_obj = Paginator(
            rows.distinct().order_by("dialect_id", "entry_id", "id"), 50
        ).get_page(request.GET.get("page"))
        pagination_query = request.GET.copy()
        pagination_query.pop("page", None)
        return TemplateResponse(
            request,
            "admin/guantou/pronunciationvariant/tone_plan_list.html",
            self._tone_context(
                request,
                rows=page_obj.object_list,
                page_obj=page_obj,
                writing=writing,
                romanization=romanization,
                tone_status=tone_status,
                show_all=show_all,
                pagination_query=pagination_query.urlencode(),
                status_choices=(
                    ("", "全部待校订记录"),
                    ("cross-book", "跨书异注"),
                    ("incomplete", "本调缺失 / 部分待核"),
                    ("manual", "人工已订"),
                ),
                edit_url_name="admin:guantou_pronunciationvariant_tone_plan_edit",
            ),
        )

    def tone_plan_edit(self, request, variant_id):
        variant = self._tone_queryset(request).filter(pk=variant_id).first()
        if variant is None or not self._tone_allowed(request, variant):
            return HttpResponseNotFound()

        class TonePlanForm(forms.Form):
            romanization = forms.CharField(
                label="本调拼音（字母后接 1–7，可分写或连写）",
                max_length=480,
                required=True,
                widget=forms.TextInput(attrs={"autocomplete": "off"}),
            )
            note = forms.CharField(
                label="来源或理由",
                max_length=160,
                required=True,
                strip=False,
                widget=forms.Textarea(attrs={"rows": 3}),
            )

            def clean_romanization(self):
                value = citation_plan(self.cleaned_data["romanization"])
                if not value or set(value) - set("abcdeghiklmnoprstuwyzⁿ1234567 "):
                    raise forms.ValidationError(
                        "请用乡音社拼法和 1–7 调号填写，21、55 等连读调值不能作为本调。"
                    )
                if len(value) > 480:
                    raise forms.ValidationError("拼音长度超出限制。")
                return value

            def clean_note(self):
                value = self.cleaned_data["note"].strip()
                if not value:
                    raise forms.ValidationError("请写明来源或判断理由。")
                return value

        initial = {
            "romanization": variant.plan_romanization,
            "note": variant.plan_note,
        }
        form = TonePlanForm(request.POST or None, initial=initial)
        if request.method == "POST" and form.is_valid():
            # Re-read under lock and re-check authorization before applying changes.
            with transaction.atomic():
                locked = (
                    self._tone_queryset(request)
                    .select_for_update()
                    .filter(pk=variant_id)
                    .first()
                )
                if locked is None or not self._tone_allowed(request, locked):
                    return HttpResponseNotFound()
                before = {
                    "plan_romanization": locked.plan_romanization,
                    "plan_search": locked.plan_search,
                    "plan_alternates": locked.plan_alternates,
                    "plan_note": locked.plan_note,
                    "plan_version": locked.plan_version,
                }
                planned = plan_values(
                    form.cleaned_data["romanization"], form.cleaned_data["note"]
                )
                planned["plan_version"] = "manual-v1"
                for field, value in planned.items():
                    setattr(locked, field, value)
                locked.save(
                    update_fields=[
                        "plan_romanization",
                        "plan_search",
                        "plan_alternates",
                        "plan_note",
                        "plan_version",
                        "updated_at",
                    ]
                )
                grants = []
                grant_record = None
                if not request.user.is_superuser:
                    for grant in active_curator_grants(
                        request.user, "regional_curator"
                    ):
                        if locked.dialect_id in grant.dialect.descendant_ids():
                            grants.append(grant)
                    grant_record = grants[0] if grants else None
                CurationAction.objects.create(
                    actor=request.user,
                    grant=grant_record,
                    action_type=CurationAction.ActionType.REVIEW,
                    target_type=CurationAction.TargetType.PRONUNCIATION,
                    target_id=locked.pk,
                    target_label=f"地区读音 #{locked.pk} / {locked.dialect.qualified_code}",
                    before_snapshot=before,
                    after_snapshot={key: getattr(locked, key) for key in before},
                    authority_snapshot={
                        "role": (
                            "superuser"
                            if request.user.is_superuser
                            else "regional_curator"
                        ),
                        "grant_ids": [grant.pk for grant in grants],
                        "dialect_id": locked.dialect_id,
                    },
                    reason=form.cleaned_data["note"],
                )
            self.message_user(
                request, "本调方案已保存并记录校订日志。", messages.SUCCESS
            )
            return redirect(
                "admin:guantou_pronunciationvariant_tone_plan_edit",
                variant_id=variant.pk,
            )

        return TemplateResponse(
            request,
            "admin/guantou/pronunciationvariant/tone_plan_edit.html",
            self._tone_context(request, variant=variant, form=form),
        )


@admin.register(Recording)
class RecordingAdmin(admin.ModelAdmin):
    readonly_fields = ("player", "submitted_reading_type")

    @admin.display(description="投稿文白标注")
    def submitted_reading_type(self, obj):
        return obj.reading_type_label if obj else "未确定"

    def get_queryset(self, request):
        rows = super().get_queryset(request).select_related("usage_dialect", "recorder")
        if request.user.is_superuser:
            return rows
        return rows.filter(
            usage_dialect_id__in=regional_curator_scope_ids(request.user)
        )

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    def has_view_permission(self, request, obj=None):
        if request.user.is_superuser:
            return True
        scopes = regional_curator_scope_ids(request.user)
        return bool(scopes) and (obj is None or obj.usage_dialect_id in scopes)

    @admin.display(description="试听")
    def player(self, obj):
        if obj.media_id:
            src = reverse("recording-media", args=[obj.media_id])
        elif (
            obj.visibility
            and obj.status == "published"
            and obj.audio_url.startswith("https://")
        ):
            src = obj.audio_url
        else:
            return "未开放试听"
        return format_html(
            '<audio controls preload="none" src="{}">浏览器不支持音频播放</audio>', src
        )

    def has_change_permission(self, request, obj=None):
        # Managed audio changes require the audited moderation transitions.
        if obj is not None and (
            obj.media_id or obj.status == Recording.Status.WITHDRAWN
        ):
            return False
        return super().has_change_permission(request, obj)

    exclude = (
        "media",
        "publication_consent",
        "review_reason",
        "speaker_consent_source",
        "speaker_label",
    )

    list_display = (
        "id",
        "original_gloss",
        "player",
        "usage_dialect",
        "recorder",
        "recording_type",
        "submitted_reading_type",
        "status",
        "visibility",
        "created_at",
    )
    list_filter = ("recording_type", "status", "visibility")
    search_fields = ("original_gloss", "audio_url", "recorder__username")
    raw_id_fields = ("usage_dialect", "recorder")
    inlines = (RecordingEntryLinkInline,)


@admin.register(RecordingEntryLink)
class RecordingEntryLinkAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "recording",
        "entry",
        "sense",
        "role",
        "status",
        "is_current",
    )
    list_filter = ("role", "status", "is_current")
    raw_id_fields = (
        "recording",
        "entry",
        "sense",
        "supersedes",
        "created_by",
        "reviewed_by",
    )


@admin.register(EvidenceRecord)
class EvidenceRecordAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "source_type",
        "original_writing",
        "contributor",
        "created_at",
    )
    list_filter = ("source_type",)
    search_fields = ("original_text", "original_writing", "original_gloss", "citation")
    raw_id_fields = ("contributor",)

    def has_change_permission(self, request, obj=None):
        return obj is None


@admin.register(EvidenceLink)
class EvidenceLinkAdmin(admin.ModelAdmin):
    list_display = ("id", "evidence", "relation_type", "created_at")
    list_filter = ("relation_type",)
    raw_id_fields = (
        "evidence",
        "entry",
        "sense",
        "pronunciation_variant",
        "recording",
        "recording_entry_link",
        "created_by",
    )


@admin.register(UsageAttestation)
class UsageAttestationAdmin(admin.ModelAdmin):
    list_display = ("id", "entry", "dialect", "attester", "active", "attested_at")
    list_filter = ("active",)
    raw_id_fields = ("entry", "dialect", "attester")


@admin.register(CuratorGrant)
class CuratorGrantAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "user",
        "role",
        "dialect",
        "valid_from",
        "valid_until",
        "revoked_at",
    )
    list_filter = ("role",)
    search_fields = ("user__username", "reason", "revocation_reason")
    raw_id_fields = ("user", "dialect", "granted_by")


@admin.register(CuratorApplication)
class CuratorApplicationAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "applicant",
        "role",
        "dialect",
        "status",
        "created_at",
        "reviewed_at",
    )
    list_filter = ("role", "status")
    search_fields = ("applicant__username", "statement", "experience", "review_reason")
    raw_id_fields = ("applicant", "dialect", "reviewed_by")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return obj is None

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CurationAction)
class CurationActionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "actor",
        "action_type",
        "target_type",
        "target_id",
        "created_at",
    )
    list_filter = ("action_type", "target_type")
    search_fields = ("actor__username", "target_label", "reason")
    raw_id_fields = ("actor", "grant")
    filter_horizontal = ("evidence",)

    def has_change_permission(self, request, obj=None):
        return obj is None

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(LegacyReviewCandidate)
class LegacyReviewCandidateAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "candidate_type",
        "candidate_key",
        "primary_entry",
        "status",
        "created_at",
    )
    list_filter = ("candidate_type", "status", "source_system")
    search_fields = ("candidate_key",)
    raw_id_fields = ("primary_entry",)
    filter_horizontal = ("entries",)


@admin.register(AdministrativePlace)
class AdministrativePlaceAdmin(admin.ModelAdmin):
    list_display = ("full_name", "code", "level", "coverage", "is_active")
    list_filter = ("is_active", "level")
    search_fields = ("full_name", "code")
    filter_horizontal = ("dialects",)


@admin.register(RecordingLocation)
class LocationAdmin(admin.ModelAdmin):
    """Deliberately avoid previews, coordinates in lists, search and exports."""

    list_display = ("recording_id", "consented_at")
    readonly_fields = ("recording_id", "consented_at", "observation")
    fields = readonly_fields
    actions = None

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .select_related("recording")
            .filter(
                recording__usage_dialect_id__in=location_scopes(request.user),
                owner_id=F("recording__recorder_id"),
            )
            .exclude(recording__status=Recording.Status.WITHDRAWN)
        )

    def has_view_permission(self, request, obj=None):
        scopes = location_scopes(request.user)
        return bool(scopes) and (
            obj is None or obj.recording.usage_dialect_id in scopes
        )

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    has_delete_permission = has_change_permission

    def change_view(self, request, object_id, form_url="", extra_context=None):
        # Only the per-record detail triggers a decryption and an audit event.
        obj = self.get_object(request, object_id)
        if obj and self.has_view_permission(request, obj):
            with transaction.atomic():
                request._observation = read_observation(obj, request.user)
        return super().change_view(request, object_id, form_url, extra_context)

    def get_object(self, request, object_id, from_field=None):
        obj = super().get_object(request, object_id, from_field)
        if obj:
            obj._observation = getattr(request, "_observation", None)
        return obj

    @admin.display(description="主动授权定位（WGS84）")
    def observation(self, obj):
        value = obj._observation
        if not value:
            return "未授权"
        return "纬度 {}，经度 {}，精度 {} 米".format(
            value["latitude"], value["longitude"], value.get("accuracy_m", "未知")
        )


@admin.register(LocationAccess)
class LocationAccessAdmin(admin.ModelAdmin):
    list_display = ("recording_id", "actor", "event", "at")
    actions = None

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    has_delete_permission = has_change_permission
