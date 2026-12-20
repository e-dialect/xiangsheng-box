from django.contrib import admin

from . import profile_admin  # Registers the per-profile administration views.
from .models import SiteSettings


@admin.register(SiteSettings)
class SiteSettingsAdmin(admin.ModelAdmin):
    # Retained for old installations only. It has no current publication route.
    exclude = ("featured_cans",)
    list_display = (
        "id",
        "announcements",
        "featured_announcements",
        "carousel",
        "remote_capabilities",
    )

    def has_add_permission(self, request):
        return super().has_add_permission(request) and not SiteSettings.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.utils import timezone
from guantou.models import CuratorGrant, Dialect
from .models import RegionalGrant, StationRule
from .stations import role_ids, root_for


@receiver(pre_delete, sender=RegionalGrant)
def revoke_linked_grant(sender, instance, using, **kwargs):
    if instance.curator_id:
        CuratorGrant.objects.using(using).filter(
            pk=instance.curator_id, revoked_at__isnull=True
        ).update(revoked_at=timezone.now(), revocation_reason="地区授权已收回")


class RegionalAdmin(admin.ModelAdmin):
    actions = None

    def regions(self, request):
        return role_ids(request.user, RegionalGrant.Role.MANAGER)

    def get_queryset(self, request):
        rows = (
            super().get_queryset(request).select_related("dialect", "dialect__parent")
        )
        if request.user.is_superuser:
            return rows
        return rows.filter(dialect_id__in=self.regions(request))

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "dialect":
            kwargs["queryset"] = Dialect.objects.filter(pk__in=self.regions(request))
        if db_field.name == "user":
            kwargs["queryset"] = get_user_model().objects.filter(
                is_staff=True, is_active=True, is_superuser=False
            )
        if db_field.name == "profile" and not request.user.is_superuser:
            from .models import ProductProfile
            from django.conf import settings

            kwargs["queryset"] = ProductProfile.objects.filter(
                pk__in=settings.BOX_STATION_ROOTS
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    def has_view_permission(self, request, obj=None):
        if request.user.is_superuser:
            return True
        regions = self.regions(request)
        return bool(regions) and (not obj or obj.dialect_id in regions)

    has_add_permission = has_view_permission
    has_change_permission = has_view_permission
    has_delete_permission = has_view_permission


@admin.register(RegionalGrant)
class RegionalGrantAdmin(RegionalAdmin):
    list_display = ("user", "dialect", "role", "valid_until", "reason")
    list_filter = ("role",)
    search_fields = ("user__username", "dialect__name")
    delegable = {
        RegionalGrant.Role.MANAGER,
        RegionalGrant.Role.ARTICLE,
        RegionalGrant.Role.TOOLS,
        RegionalGrant.Role.RECORDING,
        RegionalGrant.Role.EDITOR,
        RegionalGrant.Role.MEDIA,
    }

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs if request.user.is_superuser else qs.filter(parent__user=request.user)

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser or (
            self.has_view_permission(request, obj)
            and (
                obj is None or (obj.parent_id and obj.parent.user_id == request.user.pk)
            )
        )

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == "role" and not request.user.is_superuser:
            kwargs["choices"] = [
                (k, v) for k, v in db_field.choices if k in self.delegable
            ]
        return super().formfield_for_choice_field(db_field, request, **kwargs)

    def save_model(self, request, obj, form, change):
        if (
            change
            or obj.valid_until <= timezone.now()
            or obj.user_id == request.user.pk
            or not obj.user.is_staff
        ):
            raise PermissionDenied("请检查授权对象和截止日期")
        if not request.user.is_superuser:
            grants = RegionalGrant.objects.select_for_update().filter(
                user=request.user,
                role=RegionalGrant.Role.MANAGER,
                valid_until__gte=obj.valid_until,
            )
            obj.parent = next(
                (g for g in grants if obj.dialect_id in g.dialect.descendant_ids()),
                None,
            )
            if not obj.parent or obj.role not in self.delegable:
                raise PermissionDenied("超出可下授的地区、权限或期限")
        if obj.role == RegionalGrant.Role.RECORDING:
            obj.curator = CuratorGrant.objects.create(
                user=obj.user,
                role=CuratorGrant.Role.REGIONAL,
                dialect=obj.dialect,
                valid_until=obj.valid_until,
                granted_by=request.user,
                reason=obj.reason,
            )
        super().save_model(request, obj, form, change)


@admin.register(StationRule)
class StationRuleAdmin(RegionalAdmin):
    list_display = ("profile", "dialect", "platform", "action", "enabled", "updated_at")
    list_filter = ("platform", "action", "enabled")
    list_editable = ("enabled",)
    search_fields = ("profile__key", "dialect__name", "dialect__code")
    fieldsets = (
        (
            None,
            {
                "fields": ("profile", "dialect", "platform", "action", "enabled"),
                "description": (
                    "微信小程序默认可以阅读，发表文章、发表评论和回复需分别启用。"
                    "仅在相应功能已获准的平台版本上开放。关闭阅读后，相关发表入口一起关闭。"
                    "地区规则覆盖全部下级，不能覆盖全站或上级的关闭设置。莆仙文章按莆仙根节点管理。"
                ),
            },
        ),
    )

    def get_queryset(self, request):
        rows = super().get_queryset(request)
        if request.user.is_superuser:
            return rows
        from django.conf import settings

        return rows.filter(profile_id__in=settings.BOX_STATION_ROOTS)

    def get_readonly_fields(self, request, obj=None):
        return ("profile", "dialect", "platform", "action") if obj else ()

    def save_model(self, request, obj, form, change):
        try:
            root = root_for(obj.profile_id)
        except LookupError as error:
            raise PermissionDenied("本站尚未配置可用的方言范围") from error
        if (
            not request.user.is_superuser
            and (root is None or obj.dialect_id not in self.regions(request))
        ) or (root and obj.dialect_id not in root.descendant_ids()):
            raise PermissionDenied("该地区不在本站授权范围内")
        super().save_model(request, obj, form, change)
