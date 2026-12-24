from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils.html import format_html
from utils.admin.audio import audio_player

from .assets import AssetConflict, quarantine_asset, restore_asset
from .illustrations import activate_illustration, deactivate_illustration
from .models import (
    MediaAsset,
    MediaIllustration,
    MediaObject,
    MediaReference,
    MediaUsageDaily,
)
from .permissions import allows_dialect, media_scope


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        return [field.name for field in self.model._meta.fields]


class ScopedAdmin(ReadOnlyAdmin):
    scope_lookup = "asset__dialect_id"
    allows_actions = False

    def model_scope(self, request, *, write=False):
        return media_scope(request, self.model._meta.model_name, write=write)

    def restrict(self, queryset, scope):
        return (
            queryset
            if scope is None
            else queryset.filter(**{f"{self.scope_lookup}__in": scope})
        )

    def get_queryset(self, request):
        return self.restrict(super().get_queryset(request), self.model_scope(request))

    def allows(self, scope, obj):
        if obj is None:
            return scope is None or bool(scope)
        dialect_id = (
            obj.dialect_id
            if self.scope_lookup == "dialect_id"
            else obj.asset.dialect_id
        )
        return allows_dialect(scope, dialect_id)

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    def has_view_permission(self, request, obj=None):
        return self.allows(self.model_scope(request), obj)

    def has_change_permission(self, request, obj=None):
        return self.allows_actions and self.allows(
            self.model_scope(request, write=True), obj
        )


@admin.register(MediaAsset)
class MediaAssetAdmin(ScopedAdmin):
    list_display = (
        "id",
        "kind",
        "state",
        "owner_id",
        "dialect",
        "size",
        "historical",
        "created_at",
        "preview",
    )
    list_filter = ("kind", "state", "historical", "created_at")
    search_fields = ("=id", "=owner__id")
    list_select_related = ("object", "dialect")
    ordering = ("-created_at", "id")
    actions = ("quarantine", "restore")
    scope_lookup = "dialect_id"
    allows_actions = True

    @admin.display(description="大小（字节）", ordering="object__size")
    def size(self, asset):
        return asset.object.size

    @admin.display(description="预览")
    def preview(self, asset):
        if asset.state == MediaAsset.State.PURGED:
            return "—"
        url = reverse("managed-media-preview", args=[asset.id])
        if asset.kind == MediaAsset.Kind.IMAGE:
            return format_html(
                '<img src="{}" alt="图片缩略图" width="64" loading="lazy">', url
            )
        return audio_player(url, f"试听文件 {asset.pk}")

    def apply_action(self, request, queryset, action):
        changed = 0
        blocked = 0
        scope = self.model_scope(request, write=True)
        eligible = self.restrict(queryset, scope)
        for asset_id in eligible.values_list("id", flat=True):
            try:
                changed += action(asset_id, dialect_scope=scope)
            except (AssetConflict, MediaAsset.DoesNotExist):
                blocked += 1
        return changed, blocked

    def quarantine(self, request, queryset):
        changed, blocked = self.apply_action(request, queryset, quarantine_asset)
        self.message_user(
            request, f"已隔离 {changed} 项，跳过 {blocked} 项", messages.SUCCESS
        )

    def restore(self, request, queryset):
        changed, blocked = self.apply_action(request, queryset, restore_asset)
        self.message_user(
            request, f"已恢复 {changed} 项，跳过 {blocked} 项", messages.SUCCESS
        )

    quarantine.short_description = "隔离所选无引用文件"
    quarantine.allowed_permissions = ["change"]
    restore.short_description = "恢复所选隔离文件"
    restore.allowed_permissions = ["change"]


@admin.register(MediaObject)
class MediaObjectAdmin(ReadOnlyAdmin):
    list_display = (
        "id",
        "content_type",
        "size",
        "created_at",
        "purge_pending_at",
        "purged_at",
    )
    list_filter = ("content_type", "created_at")
    search_fields = ("=id", "=sha256")

    def get_queryset(self, request):
        queryset = super().get_queryset(request)
        return queryset if self.has_view_permission(request) else queryset.none()

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    def has_view_permission(self, request, obj=None):
        return media_scope(request, "mediaobject", allow_regional=False) is None

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(MediaReference)
class MediaReferenceAdmin(ScopedAdmin):
    list_display = ("asset_id", "kind", "target_id", "created_at")
    list_filter = ("kind",)


@admin.register(MediaUsageDaily)
class MediaUsageDailyAdmin(ScopedAdmin):
    list_display = ("asset_id", "day", "requests", "bytes")
    list_filter = ("day",)


@admin.register(MediaIllustration)
class MediaIllustrationAdmin(ScopedAdmin):
    allows_actions = True

    def model_scope(self, request, *, write=False):
        return media_scope(
            request, self.model._meta.model_name, write=write, allow_regional=False
        )

    def has_add_permission(self, request):
        return admin.ModelAdmin.has_add_permission(self, request) and self.allows(
            self.model_scope(request, write=True), None
        )

    def has_change_permission(self, request, obj=None):
        return admin.ModelAdmin.has_change_permission(
            self, request, obj
        ) and super().has_change_permission(request, obj)

    def has_delete_permission(self, request, obj=None):
        return admin.ModelAdmin.has_delete_permission(
            self, request, obj
        ) and self.allows(self.model_scope(request, write=True), obj)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "asset":
            assets = MediaAsset.objects.filter(kind=MediaAsset.Kind.IMAGE)
            scope = self.model_scope(request, write=True)
            if scope is not None:
                assets = assets.filter(dialect_id__in=scope)
            kwargs["queryset"] = assets
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def writable(self, request, queryset):
        return self.restrict(queryset, self.model_scope(request, write=True))

    def delete_queryset(self, request, queryset):
        super().delete_queryset(request, self.writable(request, queryset))

    def delete_model(self, request, obj):
        if not self.has_delete_permission(request, obj):
            raise PermissionDenied
        super().delete_model(request, obj)

    list_display = (
        "target_kind",
        "target_id",
        "asset",
        "thumbnail",
        "credit",
        "license_code",
        "is_active",
        "updated_at",
    )
    list_filter = ("target_kind", "license_code", "is_active", "updated_at")
    search_fields = ("=target_id", "=asset__id", "alt_text", "credit")
    list_select_related = ("asset", "asset__object")
    raw_id_fields = ("asset", "created_by")
    ordering = ("-updated_at", "-id")
    actions = ("deactivate_selected", "activate_selected")

    def get_readonly_fields(self, request, obj=None):
        base = ["created_by", "created_at", "updated_at", "thumbnail"]
        if obj is not None:
            return ["target_kind", "target_id", *base]
        return base

    @admin.display(description="缩略图")
    def thumbnail(self, obj):
        if not obj.asset_id or obj.asset.state == MediaAsset.State.PURGED:
            return "—"
        url = reverse("managed-media-preview", args=[obj.asset_id])
        return format_html(
            '<img src="{}" alt="{}" width="64" loading="lazy">', url, obj.alt_text
        )

    def save_model(self, request, obj, form, change):
        scope = self.model_scope(request, write=True)
        if not self.allows(scope, obj):
            raise PermissionDenied
        if (
            change
            and not self.writable(request, self.model.objects)
            .filter(pk=obj.pk)
            .exists()
        ):
            raise PermissionDenied
        if not change and obj.created_by_id is None:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def deactivate_selected(self, request, queryset):
        changed = 0
        scope = self.model_scope(request, write=True)
        for pk in self.restrict(queryset, scope).values_list("pk", flat=True):
            changed += int(deactivate_illustration(pk, dialect_scope=scope))
        self.message_user(request, f"已停用 {changed} 张风物配图", messages.SUCCESS)

    def activate_selected(self, request, queryset):
        changed = 0
        blocked = 0
        scope = self.model_scope(request, write=True)
        for pk in self.restrict(queryset, scope).values_list("pk", flat=True):
            try:
                changed += int(activate_illustration(pk, dialect_scope=scope))
            except AssetConflict:
                blocked += 1
        self.message_user(
            request, f"已启用 {changed} 张，跳过 {blocked} 张", messages.SUCCESS
        )

    deactivate_selected.short_description = "停用所选风物配图（立即下架）"
    deactivate_selected.allowed_permissions = ["change"]
    activate_selected.short_description = "启用所选风物配图"
    activate_selected.allowed_permissions = ["change"]
