from django.contrib import admin
from django.utils import timezone
from exams.admin import PuxianAdmin
from .models import (
    Article,
    ArticleComment,
    Correction,
    Order,
    Product,
    PointEvent,
    Reading,
    Expression,
)


@admin.register(Article)
class ArticleAdmin(PuxianAdmin):
    role = "article"
    list_display = ("title", "author", "published", "visible", "views")
    list_filter = ("visible",)
    search_fields = ("title", "author__username")
    readonly_fields = ("author", "dialect", "views", "published", "updated", "cover")
    exclude = ("likes",)

    def has_add_permission(self, request):
        return False

    def save_model(self, request, obj, form, change):
        obj.updated = timezone.now()
        super().save_model(request, obj, form, change)
        if obj.visible and "visible" in form.changed_data:
            from heritage.rewards import credit_publication

            credit_publication(obj, request.user)


@admin.register(ArticleComment)
class CommentAdmin(PuxianAdmin):
    role = "article"
    list_display = ("article", "author", "created", "visible")
    readonly_fields = ("author", "article", "parent", "created", "body")
    exclude = ("likes",)

    def has_add_permission(self, request):
        return False


@admin.register(Correction)
class CorrectionAdmin(PuxianAdmin):
    role = "editor"
    list_display = ("writing", "dialect", "author", "created", "feedback_status")

    @admin.display(description="反馈处理", ordering="status")
    def feedback_status(self, obj):
        return "已采纳反馈" if obj.status == "accepted" else obj.get_status_display()

    def formfield_for_choice_field(self, db_field, request, **kwargs):
        if db_field.name == "status":
            kwargs["label"] = "反馈处理"
            kwargs["help_text"] = (
                "采纳只记录反馈处理结果，不会自动新增或修改公开词条。"
                "请在词条编辑流程中另行核对并发布。"
            )
        return super().formfield_for_choice_field(db_field, request, **kwargs)

    list_filter = ("status",)
    readonly_fields = (
        "author",
        "entry",
        "dialect",
        "created",
        "body",
        "writing",
        "reason",
        "reviewer",
    )

    def has_add_permission(self, request):
        return False

    def save_model(self, request, obj, form, change):
        obj.reviewer = request.user
        super().save_model(request, obj, form, change)


@admin.register(Product)
class ProductAdmin(PuxianAdmin):
    role = "reward"
    list_display = ("name", "quantity", "points", "active")


@admin.register(Order)
class OrderAdmin(PuxianAdmin):
    role = "reward"
    list_display = ("id", "user", "product", "created", "status")
    readonly_fields = ("user", "product", "event", "created", "note", "request_key")

    def has_add_permission(self, request):
        return False


@admin.register(PointEvent)
class LedgerAdmin(PuxianAdmin):
    role = "reward"
    list_display = ("user", "points", "reason", "created")

    def has_change_permission(self, request, obj=None):
        return False

    has_add_permission = has_change_permission


@admin.register(Reading, Expression)
class ReadingAdmin(PuxianAdmin):
    role = "tools"

    def get_list_display(self, request):
        return (
            ("character", "ipa", "pinyin", "locality")
            if self.model == Reading
            else ("character", "mandarin", "english")
        )

    def get_search_fields(self, request):
        return ("character", "pinyin")

    def has_add_permission(self, request):
        return self.model == Expression and self.has_module_permission(request)
