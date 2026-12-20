from django.contrib import admin
from django.core.exceptions import PermissionDenied, ValidationError
from django.utils import timezone
from django import forms
from siteconfig.stations import role_ids, root_for
from .models import Certificate, Question


class PuxianAdmin(admin.ModelAdmin):
    actions = None

    def has_module_permission(self, request):
        try:
            root = root_for("pxm")
        except LookupError:
            return False
        scope = getattr(request, "station_scope_ids", None)
        return bool(
            root
            and (scope is None or root.pk in scope)
            and root.pk in role_ids(request.user, self.role)
        )

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    has_change_permission = has_view_permission
    has_add_permission = has_view_permission

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Question)
class QuestionAdmin(PuxianAdmin):
    role = "exam"
    list_display = ("id", "question", "visible")
    search_fields = ("question",)
    list_filter = ("visible",)

    def save_model(self, request, obj, form, change):
        if not change:
            obj.author = request.user
        super().save_model(request, obj, form, change)
        if obj.visible and "visible" in form.changed_data:
            from heritage.rewards import credit_publication

            credit_publication(obj, request.user)


class IssueForm(forms.ModelForm):
    confirm = forms.BooleanField(label="确认签发新证书，或按填写的理由撤销已签发证书")

    class Meta:
        model = Certificate
        fields = "__all__"

    def clean(self):
        data = super().clean()
        if self.instance.pk and not data.get("reason"):
            raise ValidationError("撤销需注明理由")
        return data


@admin.register(Certificate)
class CertificateAdmin(PuxianAdmin):
    role = "issuer"
    form = IssueForm
    list_display = ("number", "name", "level", "issued_at", "issuer", "revoked_at")
    search_fields = ("=number", "=name")
    raw_id_fields = ("user",)

    def get_fields(self, request, obj=None):
        details = ("user", "name", "place", "level", "grade", "sequence", "scores")
        return (
            (
                "number",
                *details,
                "issuer",
                "issued_at",
                "reason",
                "revoked_at",
                "revoked_by",
                "confirm",
            )
            if obj
            else (*details, "confirm")
        )

    def get_readonly_fields(self, request, obj=None):
        return (
            tuple(f.name for f in self.model._meta.fields if f.name != "reason")
            if obj
            else ()
        )

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and (
            obj is None or not obj.revoked_at
        )

    def save_model(self, request, obj, form, change):
        if not self.has_module_permission(request):
            raise PermissionDenied
        if not change:
            obj.issuer = request.user
            obj.save(force_insert=True)
        else:
            if Certificate.objects.select_for_update().get(pk=obj.pk).revoked_at:
                raise PermissionDenied
            obj.revoked_at = timezone.now()
            obj.revoked_by = request.user
            obj.save(update_fields=["revoked_at", "revoked_by", "reason"])
