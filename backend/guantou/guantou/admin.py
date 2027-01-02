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
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponseNotFound
from .v2_permissions import (
    regional_curator_scope_ids,
    active_curator_grants,
    is_lexical_curator,
)
from .reading_scheme import plan_values, citation_plan
from lexicon.models import RegisterSuggestion
from .register_review import review_suggestion
from .suggestion_review import matching_register_targets, station_suggestion_history
from .admin_pronunciation_register import ReadingRegisterForm
from utils.admin.audio import audio_player
from utils.admin.review_diff import review_diff
from . import admin_usage_signals  # noqa: F401
from .pronunciation_register import (
    reading_register_editor_state,
    store_reading_register,
)

from .models import (
    AdministrativePlace,
    LocalPlace,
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
    EntrySuggestion,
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

    def get_readonly_fields(self, request, obj=None):
        if (
            is_lexical_curator(request.user)
            and getattr(request, "station_scope_ids", None) is None
        ):
            return ("curation_signals",)
        return ()

    def get_exclude(self, request, obj=None):
        if not self.get_readonly_fields(request, obj):
            return ("verified_form_type", "type_note")
        return super().get_exclude(request, obj)

    def get_formset(self, request, obj=None, **kwargs):
        formset = super().get_formset(request, obj, **kwargs)
        if not self.get_readonly_fields(request, obj):

            class ScopedFormSet(formset):
                def clean(self):
                    super().clean()
                    for form in self.initial_forms:
                        if form.instance.verified_form_type and form.changed_data:
                            raise ValidationError("已核验的写法须由词条整理员维护")

            return ScopedFormSet
        return formset

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("writing", "entry")

    @admin.display(description="复核线索（不作字源判断）")
    def curation_signals(self, link):
        if not link or not link.pk:
            return "—"
        from heritage.models import Reading
        from lexicon.models import SourceRecord

        text = link.writing.text
        books = SourceRecord.objects.filter(
            entry_id=link.entry_id, evidence__original_writing=text
        ).values_list("edition__title", "locator")
        citations = "、".join(" ".join(row) for row in books)
        sounds = (
            Reading.objects.filter(character=text)
            .exclude(ipa="")
            .values_list("locality", "ipa")
        )
        ipa = "、".join(" ".join(row) for row in sounds[:8])
        overlap = (
            "释义含该字面" if text and text in link.entry.summary else "释义未含该字面"
        )
        return " · ".join(
            filter(
                None, [citations, f"旧站字表（须核口音） {ipa}" if ipa else "", overlap]
            )
        )


class EntrySenseInline(admin.TabularInline):
    model = EntrySense
    exclude = ("bound_pronunciation",)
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

    @staticmethod
    def zone_level(obj):
        from .dialect_profiles_v2 import public_taxonomy_v2

        return public_taxonomy_v2(obj.external_refs).get("level") if obj else None

    def get_list_display(self, request):
        fields = super().get_list_display(request)
        if not self.has_add_permission(request):
            return fields

        @admin.display(description="口音地点", empty_value="")
        def add_location(obj):
            if self.zone_level(obj) == "micro":
                return format_html(
                    '<a href="{}?parent={}&amp;add_location=1">添加地点</a>',
                    reverse(f"{self.admin_site.name}:guantou_dialect_add"),
                    obj.pk,
                )

        return (*fields, add_location)

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        if self.zone_level(obj):
            return (*fields, "parent", "code")
        return fields

    def get_fieldsets(self, request, obj=None):
        if obj is None and request.GET.get("add_location") == "1":
            return [
                (
                    "添加口音地点",
                    {
                        "description": "地点属于所选微片，用于标明本地口音。采录行政地址请在录音投稿时另选。",
                        "fields": (
                            "parent",
                            "name",
                            "code",
                            "sort_order",
                            "description",
                        ),
                    },
                )
            ]
        return super().get_fieldsets(request, obj)

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        if obj is None and request.GET.get("add_location") == "1":
            parent_id = request.GET.get("parent", "")
            if (
                not parent_id.isascii()
                or not parent_id.isdigit()
                or len(parent_id) > 18
            ):
                raise PermissionDenied
            parent = self.get_queryset(request).filter(pk=parent_id).first()
            if self.zone_level(parent) != "micro":
                raise PermissionDenied
            if request.POST.get("parent", parent_id) != parent_id:
                raise PermissionDenied
            form.base_fields["parent"].initial = parent.pk
            form.base_fields["parent"].disabled = True
        return form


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


class ReadOnlyEvidenceInline(admin.TabularInline):
    """An entry should never provide a second edit route into a reviewed row."""

    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


class EntryPronunciationInline(ReadOnlyEvidenceInline):
    model = PronunciationVariant
    fields = readonly_fields = (
        "dialect",
        "base_romanization",
        "surface_romanization",
        "ipa",
        "reading_type",
        "status",
    )

    def has_view_permission(self, request, obj=None):
        return self.admin_site.get_model_admin(self.model).has_view_permission(request)

    def get_queryset(self, request):
        rows = self.admin_site.get_model_admin(self.model).get_queryset(request)
        station = getattr(request, "station_scope_ids", None)
        return rows if station is None else rows.filter(dialect_id__in=station)


class EntryClipInline(ReadOnlyEvidenceInline):
    model = RecordingEntryLink
    fk_name = "entry"
    fields = readonly_fields = ("clip", "role", "status", "listen")

    def has_view_permission(self, request, obj=None):
        return super().has_view_permission(request, obj) and (
            self.admin_site.get_model_admin(Recording).has_view_permission(request)
        )

    def get_queryset(self, request):
        clips = self.admin_site.get_model_admin(Recording).get_queryset(request)
        station = getattr(request, "station_scope_ids", None)
        if station is not None:
            clips = clips.filter(usage_dialect_id__in=station)
        return (
            super()
            .get_queryset(request)
            .filter(
                recording__in=clips.exclude(status=Recording.Status.WITHDRAWN),
                is_current=True,
            )
            .select_related("recording__usage_dialect")
        )

    @admin.display(description="录音与口音")
    def clip(self, link):
        return f"{link.recording_id} · {link.recording.usage_dialect}"

    @admin.display(description="试听")
    def listen(self, link):
        return self.admin_site.get_model_admin(Recording).player(link.recording)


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
    inlines = (
        EntryWritingInline,
        EntrySenseInline,
        EntryPronunciationInline,
        EntryClipInline,
    )


@admin.register(WritingForm)
class WritingFormAdmin(admin.ModelAdmin):
    list_display = ("id", "text", "normalized_text", "form_type", "language_tag")
    list_filter = ("form_type",)
    search_fields = ("text", "normalized_text")

    def get_readonly_fields(self, request, obj=None):
        # A compacted legacy transcription can reference a book form which
        # predates the shared flag. Edit the entry association, not both texts.
        if obj and (
            obj.shared or (obj.pk and obj.entry_writings.order_by()[1:].exists())
        ):
            return ("text", "normalized_text", "language_tag", "metadata", "form_type")
        return super().get_readonly_fields(request, obj)


@admin.register(EntrySense)
class EntrySenseAdmin(admin.ModelAdmin):
    list_display = ("id", "entry", "sense_number", "gloss", "status")
    list_filter = ("status",)
    search_fields = ("gloss", "usage_note", "entry__summary")
    raw_id_fields = ("entry", "created_by", "bound_pronunciation")

    def get_exclude(self, request, obj=None):
        # Binding is an editorial decision on both objects. A scoped editor
        # should not see (or clear) another region's reading in the raw-ID widget.
        readings = self.admin_site.get_model_admin(PronunciationVariant)
        if (
            not readings.has_change_permission(request)
            or getattr(request, "station_scope_ids", None) is not None
        ):
            return ("bound_pronunciation",)
        return super().get_exclude(request, obj)


@admin.register(Concept)
class ConceptAdmin(admin.ModelAdmin):
    list_display = ("id", "code", "label", "updated_at")
    search_fields = ("code", "label", "definition")


@admin.register(EntrySenseConcept)
class EntrySenseConceptAdmin(admin.ModelAdmin):
    list_display = ("id", "sense", "concept", "relation_type", "created_at")
    list_filter = ("relation_type",)
    raw_id_fields = ("sense", "concept", "created_by")


def _regional_scope(request):
    if request.user.is_superuser:
        return None
    scopes = set(regional_curator_scope_ids(request.user))
    station_scope = getattr(request, "station_scope_ids", None)
    if station_scope is not None:
        scopes.intersection_update(station_scope)
    return scopes


@admin.register(PronunciationVariant)
class PronunciationVariantAdmin(admin.ModelAdmin):
    change_list_template = "admin/guantou/pronunciationvariant/change_list.html"
    readonly_fields = ("register_editor_link",)
    list_display = (
        "id",
        "entry",
        "dialect",
        "ipa",
        "base_romanization",
        "surface_romanization",
        "reading_type",
        "status",
        "register_editor_link",
    )
    list_filter = ("reading_type", "status")
    search_fields = (
        "entry__summary",
        "ipa",
        "base_romanization",
        "surface_romanization",
    )
    raw_id_fields = ("entry", "dialect", "created_by")

    @admin.display(description="逐字文白")
    def register_editor_link(self, variant):
        if variant is None or not variant.pk:
            return "建立并整理确认这条读音后可标注"
        return format_html(
            '<a href="{}">标注</a>',
            reverse(
                "admin:guantou_pronunciationvariant_register_edit", args=(variant.pk,)
            ),
        )

    def get_readonly_fields(self, request, obj=None):
        fields = super().get_readonly_fields(request, obj)
        return (*fields, "correspondence_link") if request.user.is_superuser else fields

    def get_list_display(self, request):
        fields = super().get_list_display(request)
        return (*fields, "correspondence_link") if request.user.is_superuser else fields

    @admin.display(description="音韵对应")
    def correspondence_link(self, variant):
        if (
            not variant
            or not variant.pk
            or not variant.entry.visibility
            or not any(
                rel.is_current
                and rel.relation_type == "primary"
                and rel.status == "reviewed"
                and len(rel.writing.text) == 1
                for rel in variant.entry.entry_writings.all()
            )
        ):
            return "—"
        return format_html(
            '<a href="{}">核对音韵</a>',
            reverse(
                "admin:guantou_pronunciationvariant_correspondence", args=(variant.pk,)
            ),
        )

    def correspondence_edit(self, request, variant_id):
        from lexicon.admin_reading_correspondence import correspondence_editor

        return correspondence_editor(self, request, variant_id)

    def get_urls(self):
        custom_urls = [
            path(
                "reading-correspondence/<int:variant_id>/",
                self.admin_site.admin_view(self.correspondence_edit),
                name="guantou_pronunciationvariant_correspondence",
            ),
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
            path(
                "reading-register/<int:variant_id>/",
                self.admin_site.admin_view(self.reading_register_edit),
                name="guantou_pronunciationvariant_register_edit",
            ),
        ]
        return custom_urls + super().get_urls()

    def _tone_scope(self, request):
        return _regional_scope(request)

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

    def reading_register_edit(self, request, variant_id):
        variant = self._tone_queryset(request).filter(pk=variant_id).first()
        if variant is None or not self._tone_allowed(request, variant):
            return HttpResponseNotFound()
        state = reading_register_editor_state(variant)
        form = ReadingRegisterForm(
            request.POST if request.method == "POST" else None,
            variant=variant,
            state=state,
        )
        if request.method == "POST" and form.is_valid():
            annotation = form.cleaned_data["register_annotation"]
            try:
                store_reading_register(
                    variant,
                    annotation,
                    request.user,
                    expected_reading=form.cleaned_data["snapshot"]["reading"],
                )
            except ValidationError as error:
                form.add_error(None, error)
            else:
                self.message_user(
                    request,
                    (
                        "已保存逐字文白读标注。"
                        if annotation
                        else "已撤回逐字文白读标注。"
                    ),
                    messages.SUCCESS,
                )
                return redirect(
                    "admin:guantou_pronunciationvariant_register_edit", variant_id
                )
        return TemplateResponse(
            request,
            "admin/guantou/pronunciationvariant/reading_register_edit.html",
            self._tone_context(
                request,
                title="逐字文白读",
                variant=variant,
                form=form,
                writing=state["writing"],
                can_save=bool(state["editable"] and not state["book"]),
                book=state["book"],
                current=state["current"],
            ),
        )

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
                        "请用默认拼音和 1–7 调号填写，21、55 等连读调值不能作为本调。"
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
        scopes = _regional_scope(request)
        if scopes is None:
            return rows
        return rows.filter(usage_dialect_id__in=scopes)

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    def has_view_permission(self, request, obj=None):
        scopes = _regional_scope(request)
        return scopes is None or (
            bool(scopes) and (obj is None or obj.usage_dialect_id in scopes)
        )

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
        return audio_player(src, f"试听录音 {obj.pk or ''}".strip())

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
        return obj is None and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CurationAction)
class CurationActionAdmin(admin.ModelAdmin):
    readonly_fields = ("text_changes",)

    def get_queryset(self, request):
        return station_suggestion_history(super().get_queryset(request), request)

    @admin.display(description="文字与读音变化")
    def text_changes(self, obj):
        return review_diff(obj.before_snapshot, obj.after_snapshot)

    list_display = (
        "id",
        "actor",
        "action_type",
        "target_type",
        "target_id",
        "text_changes",
        "created_at",
    )
    list_filter = ("action_type", "target_type")
    search_fields = ("actor__username", "target_label", "reason")
    raw_id_fields = ("actor", "grant")
    filter_horizontal = ("evidence",)

    def get_urls(self):
        from .admin_workbench import workbench

        return [
            path(
                "workbench/",
                self.admin_site.admin_view(workbench),
                name="guantou_curation_workbench",
            ),
        ] + super().get_urls()

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return obj is None and super().has_change_permission(request, obj)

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
    search_fields = ("full_name", "code", "administrative_code")
    filter_horizontal = ("dialects",)


@admin.register(LocalPlace)
class LocalPlaceAdmin(admin.ModelAdmin):
    list_display = ("name", "town", "parent", "level", "statistical_code", "is_active")
    list_select_related = ("town", "parent__town")
    list_filter = ("is_active", "level")
    search_fields = ("name", "town__full_name", "statistical_code", "code")
    autocomplete_fields = ("town", "parent")
    filter_horizontal = ("dialects",)

    def get_readonly_fields(self, request, obj=None):
        # A change of administrative identity needs a new directory item.
        return ("code", "level", "town", "parent") if obj else ()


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

    @admin.display(description="主动授权的私密采录地点")
    def observation(self, obj):
        value = obj._observation
        if not value:
            return "未授权"
        details = []
        if value.get("local_place"):
            details.append(value["local_place"]["full_name"])
        if value.get("crs") == "WGS84":
            details.append(
                "WGS84 纬度 {}，经度 {}，精度 {} 米".format(
                    value["latitude"],
                    value["longitude"],
                    value.get("accuracy_m", "未知"),
                )
            )
        return "；".join(details)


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


@admin.register(EntrySuggestion)
class EntrySuggestionAdmin(admin.ModelAdmin):
    list_display = (
        "original_entry_id",
        "dialect",
        "field",
        "original_value",
        "proposed_value",
        "status",
        "created_at",
    )
    list_filter = ("status", "field")
    readonly_fields = tuple(field.name for field in EntrySuggestion._meta.fields)

    def get_queryset(self, request):
        scope = _regional_scope(request)
        if scope is None:
            scope = getattr(request, "station_scope_ids", None)
        rows = super().get_queryset(request).select_related("dialect", "entry")
        return (
            rows
            if scope is None
            else rows.filter(dialect_id__in=scope, entry__usage_dialect_id__in=scope)
        )

    def has_view_permission(self, request, obj=None):
        scope = _regional_scope(request)
        return (
            scope is None
            or bool(scope)
            and (
                obj is None
                or (
                    obj.dialect_id in scope
                    and obj.entry
                    and obj.entry.usage_dialect_id in scope
                )
            )
        )

    has_module_permission = has_view_permission

    def has_change_permission(self, request, obj=None):
        return False

    has_delete_permission = has_add_permission = has_change_permission


@admin.register(RegisterSuggestion)
class RegisterSuggestionAdmin(admin.ModelAdmin):
    list_display = (
        "writing",
        "accent",
        "original_sound",
        "proposed",
        "reason",
        "status",
        "created_at",
        "editor_link",
    )
    list_filter = ("status",)
    search_fields = ("writing", "variant__plan_romanization", "variant__ipa")
    actions = ("approve", "decline")
    ordering = ("-created_at",)
    fields = readonly_fields = (
        "writing",
        "accent",
        "original_sound",
        "proposed",
        "reason",
        "author",
        "status",
        "created_at",
        "reviewer",
        "reviewed_at",
        "editor_link",
    )

    def get_queryset(self, request):
        qs = (
            super()
            .get_queryset(request)
            .select_related("variant__dialect__parent__parent")
        )
        scope = _regional_scope(request)
        station = getattr(request, "station_scope_ids", None)
        if station is not None:
            qs = qs.filter(
                variant__dialect_id__in=station,
                variant__entry__usage_dialect_id__in=station,
            )
        if scope is not None:
            qs = qs.filter(variant__dialect_id__in=scope)
        # Never show the previous region's private text after a reassignment.
        if scope is not None or station is not None:
            qs = matching_register_targets(qs)
        return qs

    def has_view_permission(self, request, obj=None):
        scope = _regional_scope(request)
        return (
            scope is None
            or bool(scope)
            and (not obj or obj.variant.dialect_id in scope)
        )

    has_module_permission = has_view_permission

    def has_change_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.display(description="口音")
    def accent(self, item):
        return item.variant.dialect.qualified_code

    @admin.display(description="提交时的读音")
    def original_sound(self, item):
        sound = item.reading
        return " · ".join(
            filter(
                None,
                (
                    sound["plan_romanization"]
                    or sound["base_romanization"]
                    or sound["surface_romanization"],
                    sound["ipa"],
                ),
            )
        )

    @admin.display(description="逐字建议")
    def proposed(self, item):
        signs = {"literary": "文", "colloquial": "白"}
        return " ".join(
            unit["character"]
            + ("〔" + signs[unit["stratum"]] + "〕" if unit["stratum"] else "")
            for unit in item.units
        )

    @admin.display(description="核对")
    def editor_link(self, item):
        if (
            item.reading.get("entry_id") != item.variant.entry_id
            or item.reading.get("dialect_id") != item.variant.dialect_id
        ):
            return (
                "归属已变更，仅可选择不采纳"
                if item.status == "pending"
                else "归属已变更"
            )
        return format_html(
            '<a href="{}">查看当前读音</a>',
            reverse(
                "admin:guantou_pronunciationvariant_register_edit",
                args=[item.variant_id],
            ),
        )

    def decide(self, request, queryset, accept):
        decided, skipped = 0, 0
        for pk in list(queryset.filter(status="pending").values_list("pk", flat=True)):
            try:
                review_suggestion(
                    pk,
                    request.user,
                    accept,
                    scope=getattr(request, "station_scope_ids", None),
                    allow_reassigned_return=not accept,
                )
            except ValidationError as error:
                skipped += 1
                if skipped == 1:
                    self.message_user(request, error.messages[0], messages.WARNING)
            else:
                decided += 1
        self.message_user(request, f"已处理 {decided} 条，需另核 {skipped} 条")

    def approve(self, request, queryset):
        self.decide(request, queryset, True)

    def decline(self, request, queryset):
        self.decide(request, queryset, False)

    approve.allowed_permissions = ["view"]
    approve.short_description = "核准所选文白建议并发布"

    decline.allowed_permissions = ["view"]
    decline.short_description = "不采纳所选建议"
