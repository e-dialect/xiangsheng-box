from django.contrib import admin, messages
from django import forms
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.template.response import TemplateResponse
from django.db.models import Count, Q

from guantou.models import Concept, EntrySense
from siteconfig.models import RegionalGrant
from siteconfig.stations import role_ids, root_for

from .decisions import withdraw_batch
from .anchors import with_match_state, attach_reviewed
from .models import (
    BookDisplay,
    ConceptAlias,
    ConceptProfile,
    ConceptRelation,
    DictionaryEdition,
    GraphBatch,
    GraphDecision,
    LegacyBookCredit,
    LiteraryRevision,
    SemanticNeighbor,
    SenseRelation,
    SourceIssue,
    SourceRecord,
    SourceSenseAnchor,
    Topic,
)


def managed_scope(request):
    if not hasattr(request, "_lexicon_admin_scope"):
        try:
            root = root_for("pxm")
        except LookupError:
            root = None
        on_station = getattr(request, "station_scope_ids", None)
        authorized = (
            root is not None
            and (on_station is None or root.pk in on_station)
            and root.pk in role_ids(request.user, RegionalGrant.Role.EDITOR)
        )
        request._lexicon_admin_scope = (
            frozenset(root.descendant_ids()) if authorized else frozenset()
        )
    return request._lexicon_admin_scope


def local_decisions(scope):
    codes = Concept.objects.filter(lexicon_profile__scope_id__in=scope).values("code")
    return GraphDecision.objects.filter(
        proposed__source__in=codes, proposed__target__in=codes
    )


class LexiconAdmin(admin.ModelAdmin):
    scoped_field = ""

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser or bool(managed_scope(request))

    def has_change_permission(self, request, obj=None):
        return self.has_view_permission(request, obj)

    def has_add_permission(self, request):
        return request.user.is_superuser

    def has_delete_permission(self, request, obj=None):
        return False

    def get_queryset(self, request):
        rows = super().get_queryset(request)
        if request.user.is_superuser:
            return rows
        scope = managed_scope(request)
        if not scope:
            return rows.none()
        return self.restrict(rows, scope)

    def restrict(self, rows, scope):
        return rows.filter(**{f"{self.scoped_field}__in": scope})


class SnapshotAdmin(LexiconAdmin):
    def has_add_permission(self, request):
        return False

    def get_readonly_fields(self, request, obj=None):
        return tuple(field.name for field in self.model._meta.fields)


@admin.register(DictionaryEdition)
class EditionAdmin(SnapshotAdmin):
    scoped_field = "scope_id"
    list_display = ("title", "edition", "scope", "public", "imported_at")
    list_filter = ("public", "source")


@admin.register(BookDisplay)
class BookDisplayAdmin(admin.ModelAdmin):
    list_display = ("real_title", "scope", "byline", "anonymous", "updated_at")
    list_filter = ("anonymous",)
    readonly_fields = ("real_title", "scope", "byline", "updated_at")
    fields = ("real_title", "scope", "anonymous", "byline", "updated_at")
    list_select_related = ("scope",)

    @admin.display(description="原书（后台）")
    def real_title(self, obj):
        return str(obj)

    @admin.display(description="前台显示")
    def byline(self, obj):
        from .credits import ANONYMOUS

        return ANONYMOUS if obj.anonymous else str(obj)

    def manager_ids(self, request):
        if not hasattr(request, "_book_manager_ids"):
            ids = role_ids(request.user, RegionalGrant.Role.MANAGER)
            site = getattr(request, "station_scope_ids", None)
            request._book_manager_ids = ids if site is None else ids.intersection(site)
        return request._book_manager_ids

    def get_queryset(self, request):
        return (
            super().get_queryset(request).filter(scope_id__in=self.manager_ids(request))
        )

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    def has_view_permission(self, request, obj=None):
        ids = self.manager_ids(request)
        return bool(ids) and (obj is None or obj.scope_id in ids)

    has_change_permission = has_view_permission

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        if not change or not self.has_change_permission(request, obj):
            raise PermissionDenied
        obj.save(update_fields=["anonymous", "updated_at"])


@admin.register(LegacyBookCredit)
class LegacyBookCreditAdmin(SnapshotAdmin):
    scoped_field = "record__edition__scope_id"
    list_select_related = ("record", "original", "proof")
    list_display = ("record", "match", "original", "proof")
    list_filter = ("match",)
    search_fields = ("record__headword", "record__source_key")

    def restrict(self, rows, scope):
        return (
            super()
            .restrict(rows, scope)
            .filter(record__entry__usage_dialect_id__in=scope)
            .filter(
                Q(original__isnull=True)
                | Q(
                    original__edition__scope_id__in=scope,
                    original__entry__usage_dialect_id__in=scope,
                )
            )
        )


@admin.register(SourceRecord)
class SourceRecordAdmin(SnapshotAdmin):
    scoped_field = "edition__scope_id"
    list_display = ("headword", "edition", "locator", "kind")
    search_fields = ("headword", "source_key", "locator")
    list_filter = ("kind", ("edition", admin.RelatedOnlyFieldListFilter))

    def restrict(self, rows, scope):
        return super().restrict(rows, scope).filter(entry__usage_dialect_id__in=scope)


@admin.register(LiteraryRevision)
class LiteraryRevisionAdmin(SnapshotAdmin):
    scoped_field = "record__edition__scope_id"
    list_display = ("record", "corrected_form", "corrected", "questionable", "flags")
    list_filter = ("questionable", "corrected")
    search_fields = ("record__headword", "corrected_form", "suggestion")
    list_select_related = ("record",)

    def restrict(self, rows, scope):
        return (
            super()
            .restrict(rows, scope)
            .filter(record__entry__usage_dialect_id__in=scope)
        )

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(SourceIssue)
class SourceIssueAdmin(SnapshotAdmin):
    scoped_field = "record__edition__scope_id"
    list_display = ("record", "code", "sense_number", "resolved")
    list_filter = ("resolved", "code")
    search_fields = ("record__headword", "excerpt")

    def restrict(self, rows, scope):
        return (
            super()
            .restrict(rows, scope)
            .filter(record__entry__usage_dialect_id__in=scope)
        )

    def get_readonly_fields(self, request, obj=None):
        return tuple(
            field.name
            for field in self.model._meta.fields
            if field.name not in {"resolved", "detail"}
        )


@admin.register(ConceptRelation, SenseRelation)
class RelationAdmin(SnapshotAdmin):
    list_display = ("source", "kind", "target", "region", "status", "origin", "locked")
    list_filter = ("status", "origin", "locked", "kind")
    actions = ("withdraw_relations", "lock_relations", "publish_relations")

    def restrict(self, rows, scope):
        if self.model is SenseRelation:
            rows = rows.filter(
                source__entry__usage_dialect_id__in=scope,
                target__entry__usage_dialect_id__in=scope,
            )
        else:
            rows = rows.filter(
                source__lexicon_profile__scope_id__in=scope,
                target__lexicon_profile__scope_id__in=scope,
            )
        return rows.filter(Q(region_id__in=scope) | Q(region__isnull=True))

    def lock_relations(self, request, queryset):
        queryset.update(locked=True)

    # SimpleUI serializes action attributes, including any ActionLocation enum.
    # Leave the location implicit and set the changelist permissions directly.
    lock_relations.short_description = "锁定人工复核的关系"
    lock_relations.allowed_permissions = ["change"]

    def publish_relations(self, request, queryset):
        valid = queryset.filter(
            evidence__edition__public=True,
            evidence__entry__visibility=True,
        ).values("pk")
        count = self.model.objects.filter(pk__in=valid).update(
            status=self.model.Status.PUBLISHED, locked=True
        )
        self.message_user(
            request, f"已发布并锁定 {count} 条关系", level=messages.SUCCESS
        )

    publish_relations.short_description = "发布已复核且有公开来源的关系"
    publish_relations.allowed_permissions = ["change"]

    def withdraw_relations(self, request, queryset):
        queryset.update(status=self.model.Status.WITHDRAWN, locked=True)

    withdraw_relations.short_description = "撤回并锁定选中的关系"
    withdraw_relations.allowed_permissions = ["change"]


@admin.register(GraphBatch)
class GraphBatchAdmin(SnapshotAdmin):
    list_display = ("key", "state", "created_at", "withdrawn_at", "withdrawn_by")
    list_filter = ("state",)
    actions = ("withdraw_selected",)

    def restrict(self, rows, scope):
        local = local_decisions(scope)
        outside = GraphDecision.objects.exclude(pk__in=local.values("pk"))
        return rows.filter(pk__in=local.values("batch_id")).exclude(
            pk__in=outside.values("batch_id")
        )

    def withdraw_selected(self, request, queryset):
        count = sum(withdraw_batch(batch.pk, request.user) for batch in queryset)
        self.message_user(
            request, f"已撤回 {count} 条未锁定关系", level=messages.SUCCESS
        )

    withdraw_selected.short_description = "撤回所选模型批次的未锁定关系"
    withdraw_selected.allowed_permissions = ["change"]


@admin.register(GraphDecision)
class GraphDecisionAdmin(SnapshotAdmin):
    list_display = ("batch", "candidate_key", "result", "relation")
    list_filter = ("result",)
    search_fields = ("candidate_key", "batch__key")

    def restrict(self, rows, scope):
        return rows.filter(pk__in=local_decisions(scope).values("pk"))


@admin.register(SemanticNeighbor)
class SemanticNeighborAdmin(SnapshotAdmin):
    list_display = ("source", "target", "topic", "rank", "score", "batch", "public")
    list_select_related = ("source", "target", "topic")
    list_filter = ("public", "batch", ("topic", admin.RelatedOnlyFieldListFilter))
    search_fields = ("source__label", "target__label", "=source__code", "=target__code")
    actions = ("disable_neighbors",)

    def restrict(self, rows, scope):
        return rows.filter(
            source__lexicon_profile__scope_id__in=scope,
            target__lexicon_profile__scope_id__in=scope,
        )

    def disable_neighbors(self, request, queryset):
        count = queryset.filter(public=True).update(public=False)
        self.message_user(request, f"已停用 {count} 条语义检索邻居。", messages.SUCCESS)

    disable_neighbors.short_description = "停用选中的语义检索邻居"
    disable_neighbors.allowed_permissions = ["change"]


@admin.register(ConceptProfile, ConceptAlias)
class VocabularyAdmin(LexiconAdmin):
    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser

    def restrict(self, rows, scope):
        if self.model is ConceptProfile:
            return rows.filter(scope_id__in=scope)
        return rows.filter(concept__lexicon_profile__scope_id__in=scope)


@admin.register(Topic)
class TopicAdmin(VocabularyAdmin):
    list_display = ("title", "parent", "sort_order", "public")
    list_select_related = ("parent",)
    list_filter = ("public",)
    search_fields = ("title", "slug")
    raw_id_fields = ("concepts",)

    def restrict(self, rows, scope):
        local = Concept.objects.filter(lexicon_profile__scope_id__in=scope)
        outside = Concept.objects.exclude(lexicon_profile__scope_id__in=scope)
        return (
            rows.filter(Q(concepts__in=local) | Q(children__concepts__in=local))
            .exclude(Q(concepts__in=outside) | Q(children__concepts__in=outside))
            .distinct()
        )


class AnchorState(admin.SimpleListFilter):
    title = "概念整理状态"
    parameter_name = "alignment"

    def lookups(self, request, model_admin):
        return (
            ("unmatched", "先核对原义项"),
            ("draft", "待审库内义项"),
            ("waiting", "待关联概念"),
            ("similar", "相同短释义的不同写法"),
            ("matched", "已有精确对应"),
        )

    def queryset(self, request, queryset):
        if self.value() == "unmatched":
            return queryset.filter(sense__isnull=True)
        if self.value() == "matched":
            return queryset.filter(has_match=True)
        if self.value() in ("waiting", "draft", "similar"):
            waiting = queryset.filter(sense__isnull=False, has_match=False)
            if self.value() == "draft":
                return waiting.exclude(sense__status=EntrySense.Status.REVIEWED)
            if self.value() == "similar":
                hints = (
                    waiting.exclude(cue="")
                    .order_by()
                    .values("cue")
                    .annotate(forms=Count("record__headword", distinct=True))
                    .filter(forms__gt=1)
                    .values("cue")
                )
                return waiting.filter(cue__in=hints).order_by(
                    "cue", "record_id", "number"
                )
            return waiting.filter(sense__status=EntrySense.Status.REVIEWED)
        return queryset


class ReviewedConceptForm(forms.Form):
    code = forms.RegexField(
        r"^[a-z0-9][a-z0-9_-]{0,79}$",
        label="概念代码",
        help_text="沿用已有代码即可补充新说法。新建概念可保留建议代码，代码不随名称变化。",
    )
    label = forms.CharField(label="概念名称", max_length=160)
    confirmed = forms.BooleanField(
        label="已核对所有义项和来源，确认它们都精确表达这一概念并允许公开"
    )


@admin.register(SourceSenseAnchor)
class SourceSenseAdmin(SnapshotAdmin):
    list_display = (
        "record",
        "number",
        "gloss",
        "cue",
        "progress",
        "matched_concept",
        "code",
    )
    list_filter = (AnchorState, ("record__edition", admin.RelatedOnlyFieldListFilter))
    list_select_related = ("record", "record__edition", "sense")
    search_fields = ("record__headword", "gloss", "=code", "=cue")
    actions = ("confirm_concept",)
    scoped_field = "record__edition__scope_id"

    def get_queryset(self, request):
        return with_match_state(super().get_queryset(request))

    def restrict(self, rows, scope):
        return (
            super()
            .restrict(rows, scope)
            .filter(record__entry__usage_dialect_id__in=scope)
        )

    @admin.display(description="概念代码")
    def matched_concept(self, obj):
        return obj.concept_code

    @admin.display(description="整理状态")
    def progress(self, obj):
        if obj.sense_id is None:
            return "先核对原义项"
        if obj.has_match:
            return "已有精确对应"
        if obj.sense.status != EntrySense.Status.REVIEWED:
            return "待审库内义项"
        return "待关联概念"

    def confirm_concept(self, request, queryset):
        root = root_for("pxm")
        if not self.has_change_permission(request) or (
            not request.user.is_superuser and root.pk not in managed_scope(request)
        ):
            raise PermissionDenied
        chosen = list(queryset.select_related("record__edition").order_by("code")[:101])
        if (
            not chosen
            or len(chosen) > 100
            or len({row.record.edition.edition for row in chosen}) != 1
        ):
            self.message_user(
                request, "请在同一批版次中选取 1 到 100 条义项。", messages.ERROR
            )
            return
        hints = {row.cue for row in chosen}
        form = ReviewedConceptForm(
            request.POST if request.POST.get("confirm_group") else None,
            initial={
                "code": "hh-idea-" + chosen[0].code[4:],
                "label": next(iter(hints)) if len(hints) == 1 else "",
            },
        )
        if form.is_valid():
            try:
                with transaction.atomic():
                    result = attach_reviewed(
                        [row.code for row in chosen],
                        DictionaryEdition.objects.filter(
                            edition=chosen[0].record.edition.edition, scope=root
                        ),
                        root,
                        concept_code=form.cleaned_data["code"],
                        label=form.cleaned_data["label"],
                        reviewer=request.user,
                    )
                    for row in chosen:
                        self.log_change(request, row, f"精确对应 {result['code']}")
            except ValueError as err:
                form.add_error(None, str(err))
            else:
                self.message_user(
                    request,
                    f"概念 {result['code']} 新增 {result['new_links']} 项精确对应。",
                    messages.SUCCESS,
                )
                return
        return TemplateResponse(
            request,
            "admin/hinghwa/confirm_concept.html",
            {
                **self.admin_site.each_context(request),
                "title": "核对来源义项",
                "form": form,
                "opts": self.model._meta,
                "selected": chosen,
                "action_checkbox_name": admin.helpers.ACTION_CHECKBOX_NAME,
            },
        )

    confirm_concept.short_description = "核对所选义项并关联同一个概念"
    confirm_concept.allowed_permissions = ["change"]
