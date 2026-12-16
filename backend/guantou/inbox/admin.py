from django.contrib import admin
from django.db.models import Q

from .models import Notification


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .filter(Q(public=True) | Q(actor=request.user) | Q(recipient=request.user))
        )

    search_fields = ["recipient__username", "actor__username"]
    list_display = (
        "id",
        "recipient",
        "actor",
        "level",
        "verb",
        "timestamp",
        "unread",
        "public",
    )
    date_hierarchy = "timestamp"
