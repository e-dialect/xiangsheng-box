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
