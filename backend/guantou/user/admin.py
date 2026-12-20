from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group, User
from django.conf import settings
from django.core.exceptions import PermissionDenied
from django import forms

from .models import UserInfo
from utils.admin.widgets import ImagePreviewWidget


class UserInfoAdminForm(forms.ModelForm):
    """Custom form for UserInfo admin with image preview for avatar."""

    class Meta:
        model = UserInfo
        fields = "__all__"
        widgets = {
            "avatar": ImagePreviewWidget(max_width=200, max_height=200),
        }


class UserInfoAdmin(admin.ModelAdmin):
    form = UserInfoAdminForm
    list_display = ["ID", "user", "nickname", "telephone"]
    search_fields = ["user__username", "nickname", "telephone", "user__email", "id"]
    ordering = ["user__id"]
    list_per_page = 50


admin.site.register(UserInfo, UserInfoAdmin)
admin.site.unregister(Group)
admin.site.site_url = "/"
admin.site.site_header = "乡声集盒后台管理"
admin.site.site_title = "乡声集盒后台管理"
UserAdmin.list_display = ("id", "username", "email", "is_staff", "is_superuser")
UserAdmin.ordering = ("id",)

if "user.preview_staff.PreviewBackend" in settings.AUTHENTICATION_BACKENDS:
    from .preview_staff import is_managed_staff

    class PreviewUserAdmin(UserAdmin):
        def get_readonly_fields(self, request, obj=None):
            fields = tuple(super().get_readonly_fields(request, obj))
            if is_managed_staff(obj):
                return fields + (
                    "username",
                    "password",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                )
            return fields

        def user_change_password(self, request, id, form_url=""):
            if is_managed_staff(self.get_object(request, id)):
                raise PermissionDenied("此账号仅通过原站验证身份")
            return super().user_change_password(request, id, form_url)

    admin.site.unregister(User)
    admin.site.register(User, PreviewUserAdmin)
