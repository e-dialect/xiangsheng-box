"""Owner-only activity. The tab is a filter, never an authorization hint."""

from html import unescape

from django.db.models import OuterRef, Subquery, Sum
from django.utils.html import strip_tags
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from guantou.models import Entry, EntryWriting, Recording
from siteconfig.stations import effective_actions, require_action
from user.preview_history import HOLD
from .models import Article, ArticleComment, LegacyRow
from .rewards import rank
from .views import page, region


def plain(value):
    return unescape(
        strip_tags(value.replace("</p>", "</p>\n").replace("<br>", "\n"))
    ).strip()


def held(user, *kinds):
    return LegacyRow.objects.filter(
        table__in=[HOLD + k for k in kinds],
        payload__owner_id=user.pk,
        withdrawn=False,
    ).order_by("-pk")


def overview(request, root):
    user = request.user
    info = user.user_info
    scope = root.descendant_ids()
    audio = Recording.objects.filter(recorder=user, usage_dialect_id__in=scope)
    words = Entry.objects.filter(created_by=user, usage_dialect_id__in=scope)
    old_audio = held(user, "recording").count()
    old_words = held(user, "word").count()
    result = {
        "balance": info.points_now,
        "total": info.points_sum,
        **rank(info.points_sum),
        "recordings": audio.count() + old_audio,
        "words": words.count() + old_words,
        "held_recordings": audio.filter(visibility=False).count() + old_audio,
        "held_words": old_words,
        "held_files": held(user, "file").count(),
        "held_comment_likes": held(user, "comment_like").count(),
    }
    actions = effective_actions(request, root.pk)
    if actions.get("article_read"):
        articles = Article.objects.filter(dialect=root)
        by_owner = articles.filter(author=user)
        result.update(
            article_views=(by_owner.aggregate(n=Sum("views"))["n"] or 0)
            + sum(held(user, "article").values_list("payload__views", flat=True)),
            liked=articles.filter(likes=user).count() + held(user, "like").count(),
            articles=by_owner.count() + held(user, "article").count(),
        )
        if actions.get("comment_read"):
            result["comments"] = (
                ArticleComment.objects.filter(
                    author=user, article__dialect=root
                ).count()
                + held(user, "comment").count()
            )
    return result


class OwnerRows:
    """Page across native rows and private receipts without fetching all bodies."""

    def __init__(self, native, receipts):
        self.native = native
        self.receipts = receipts
        self.split = native.count()

    def __len__(self):
        return self.split + self.receipts.count()

    def __getitem__(self, part):
        result = list(self.native[part]) if part.start < self.split else []
        if part.stop > self.split:
            result.extend(
                self.receipts[max(0, part.start - self.split) : part.stop - self.split]
            )
        return result


def rows_for(request, root, tab):
    user = request.user
    if tab in ("articles", "liked", "comments"):
        require_action(request, "article_read", root.pk)
        if tab == "comments":
            require_action(request, "comment_read", root.pk)
            native = (
                ArticleComment.objects.filter(
                    author=user,
                    article__dialect=root,
                )
                .select_related("article")
                .order_by("-created", "-pk")
            )
            return OwnerRows(native, held(user, "comment"))
        articles = Article.objects.filter(dialect=root).order_by("-updated", "-pk")
        if tab == "liked":
            return OwnerRows(articles.filter(likes=user), held(user, "like"))
        return OwnerRows(articles.filter(author=user), held(user, "article"))
    if tab == "words":
        writing = EntryWriting.objects.filter(
            entry_id=OuterRef("pk"),
            relation_type=EntryWriting.RelationType.PRIMARY,
            is_current=True,
        ).order_by("pk")
        native = (
            Entry.objects.filter(
                created_by=user,
                usage_dialect_id__in=root.descendant_ids(),
            )
            .annotate(heading=Subquery(writing.values("writing__text")[:1]))
            .order_by("-updated_at", "-pk")
        )
        return OwnerRows(native, held(user, "word"))
    if tab in ("private", "recordings"):
        native = Recording.objects.filter(
            recorder=user,
            usage_dialect_id__in=root.descendant_ids(),
        ).order_by("-created_at", "-pk")
        if tab == "recordings":
            return OwnerRows(native, held(user, "recording"))
        return OwnerRows(
            native.filter(visibility=False),
            held(user, "recording", "word", "file", "comment_like"),
        )
    raise ValidationError("请选择记录类别")


def serialize(row, tab):
    data = dict(
        id=row.pk * 2,
        title="",
        detail="",
        date=None,
        status="",
        article_id=None,
        entry_id=None,
        recording_id=None,
    )
    if isinstance(row, LegacyRow):
        value = row.payload
        kind = row.table.removeprefix(HOLD)
        label = {
            "like": "已赞的文章",
            "comment_like": "已赞的评论",
            "comment": "我的评论",
            "article": "文章",
            "recording": "录音",
            "word": "词条",
            "file": "文件",
        }[kind]
        data.update(
            id=row.pk * 2 + 1,
            title=value["title"] or label,
            detail=plain(value["detail"]),
            status=f"{label} · 未公开",
            date=value["date"],
        )
    elif isinstance(row, Article):
        if row.visible or tab == "articles":
            data.update(
                title=row.title,
                date=row.updated,
                detail=(
                    plain(row.description)[:300] if row.visible else plain(row.content)
                ),
                status=f"{row.views} 次阅读" if row.visible else "未公开",
                article_id=row.pk if row.visible else None,
            )
        else:
            data.update(title="已赞的文章", status="未公开")
    elif isinstance(row, ArticleComment):
        visible = row.article.visible and row.visible
        data.update(
            title=row.article.title if visible else "我的评论",
            detail=row.body,
            date=row.created,
            status="" if visible else "未公开",
            article_id=row.article_id if visible else None,
        )
    elif isinstance(row, Entry):
        data.update(
            title=row.heading or "词条",
            detail=row.summary,
            status="" if row.visibility else "未公开",
            entry_id=row.pk if row.visibility else None,
        )
    elif isinstance(row, Recording):
        data.update(
            title=row.original_gloss or "录音",
            status=row.get_status_display(),
            date=row.created_at,
            recording_id=(
                row.pk if (row.visibility or row.media_id is not None) else None
            ),
        )
        review_reason = (row.review_reason or "").strip()
        if row.status == Recording.Status.REJECTED and review_reason:
            data["review_reason"] = review_reason
    return data


@never_cache
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def mine(request):
    root = region(request)
    tab = request.query_params.get("tab", "liked")
    if tab == "overview":
        return Response(overview(request, root))
    return page(request, rows_for(request, root, tab), lambda row: serialize(row, tab))
