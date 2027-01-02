"""Community views. Only an approved article can expose its discussion."""

import uuid
from html import unescape

from django.db import transaction
from django.db.models import Q, F, Count, Exists, OuterRef, Value
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.html import strip_tags
from django.views.decorators.cache import never_cache
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError, NotAuthenticated
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from guantou.search_profiles.buc import nasalized_reading_prefixes, parse_buc_query
from guantou.reading_scheme import (
    flat_spelling,
    legacy_reading,
    spellings,
)
from guantou.models import Entry
from guantou.pagination import ApiPageNumberPagination
from siteconfig.stations import require_action, root_for
from user.models import UserInfo
from user.public_identity import public_name
from .models import (
    Article,
    ArticleComment,
    Correction,
    Expression,
    Order,
    PointEvent,
    Product,
    Reading,
)


def region(request):
    root = root_for("pxm")
    scope = getattr(request, "station_scope_ids", None)
    if root is None or scope is not None and root.pk not in scope:
        raise Http404
    return root


def write(request, action, node):
    if not request.user.is_authenticated:
        raise NotAuthenticated()
    require_action(request, action, node.pk)


def field(request, key, max_length, required=True):
    if not isinstance(request.data, dict):
        raise ValidationError("请提交表单")
    value = request.data.get(key, "")
    if (
        not isinstance(value, str)
        or len(value) > max_length
        or (required and not value.strip())
    ):
        raise ValidationError({key: "请核对内容和长度"})
    return value.strip()


def positive(value):
    if (
        type(value) not in (int, str)
        or not str(value).isascii()
        or not str(value).isdecimal()
        or len(str(value)) > 18
        or int(value) <= 0
    ):
        raise ValidationError("编号不正确")
    return int(value)


def page(request, qs, serialize):
    pager = ApiPageNumberPagination()
    data = pager.paginate_queryset(qs, request)
    return pager.get_paginated_response([serialize(item) for item in data])


def with_likes(request, rows, field_name):
    me = (
        Exists(
            rows.model.likes.through.objects.filter(
                **{field_name: OuterRef("pk")}, user_id=request.user.pk
            )
        )
        if request.user.is_authenticated
        else Value(False)
    )
    return rows.annotate(
        like_count=Count("likes", distinct=True), liked=me
    ).select_related("author", "author__user_info")


def author_name(obj):
    return public_name(obj.author)


def article_data(obj):
    return dict(
        id=obj.pk,
        title=obj.title,
        description=unescape(strip_tags(obj.description))[:300],
        author=author_name(obj),
        published=obj.published,
        visible=obj.visible,
        likes=obj.like_count,
        liked=obj.liked,
        views=obj.views,
    )


def articles_for(request):
    root = region(request)
    require_action(request, "article_read", root.pk)
    return with_likes(
        request,
        Article.objects.filter(dialect=root, visible=True),
        "article_id",
    )


@never_cache
@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def articles(request):
    root = region(request)
    if request.method == "POST":
        write(request, "article_write", root)
        item = Article.objects.create(
            dialect=root,
            title=field(request, "title", 200),
            author=request.user,
            description=field(request, "description", 500, False),
            content=field(request, "content", 50000),
        )
        return Response({"id": item.pk, "visible": False}, status=201)
    q = request.query_params.get("q", "").strip()[:100]
    items = articles_for(request).order_by("-published", "-id")
    if q:
        items = items.filter(Q(title__icontains=q) | Q(description__icontains=q))
    return page(request, items, article_data)


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def article(request, pk):
    row = get_object_or_404(articles_for(request), pk=pk)
    Article.objects.filter(pk=pk).update(views=F("views") + 1)
    data = article_data(row)
    data.update(
        content=unescape(
            strip_tags(row.content.replace("</p>", "</p>\n").replace("<br>", "\n"))
        ),
        views=row.views + 1,
    )
    return Response(data)


@never_cache
@api_view(["GET", "POST"])
@permission_classes([AllowAny])
def comments(request, pk):
    item = get_object_or_404(articles_for(request), pk=pk)
    require_action(request, "comment_read", item.dialect_id)
    rows = item.comments.filter(visible=True)
    if request.method == "POST":
        write(request, "comment_write", item.dialect)
        body = field(request, "body", 2000)
        parent = request.data.get("parent_id")
        reply = (
            get_object_or_404(rows, pk=positive(parent)) if parent is not None else None
        )
        obj = ArticleComment.objects.create(
            article=item, author=request.user, body=body, parent=reply
        )
        return Response({"id": obj.pk}, status=201)
    return page(
        request,
        with_likes(request, rows, "articlecomment_id").order_by("-created", "-id"),
        lambda r: dict(
            id=r.pk,
            parent_id=r.parent_id,
            created=r.created,
            author=author_name(r),
            body=r.body,
            liked=r.liked,
            likes=r.like_count,
        ),
    )


@api_view(["PUT", "DELETE"])
@permission_classes([IsAuthenticated])
def like(request, pk, comment=None):
    item = get_object_or_404(articles_for(request), pk=pk)
    if comment is not None:
        require_action(request, "comment_read", item.dialect_id)
        item = get_object_or_404(item.comments, pk=comment, visible=True)
    enabled = request.method == "PUT"
    if enabled:
        item.likes.add(request.user)
    else:
        item.likes.remove(request.user)
    return Response({"liked": enabled, "likes": item.likes.count()})


@never_cache
@api_view(["GET", "POST"])
@permission_classes([IsAuthenticated])
def corrections(request):
    root = region(request)
    if request.method == "GET":
        return page(
            request,
            Correction.objects.filter(
                author=request.user, dialect_id__in=root.descendant_ids()
            ).order_by("-created", "-pk"),
            lambda r: dict(
                id=r.pk,
                entry_id=r.entry_id,
                writing=r.writing,
                body=r.body,
                reason=r.reason,
                status=r.get_status_display(),
            ),
        )
    body = field(request, "body", 4000)
    key = request.data.get("entry_id")
    entry = (
        get_object_or_404(
            Entry.objects.filter(
                usage_dialect_id__in=root.descendant_ids(), visibility=True
            ),
            pk=positive(key),
        )
        if key is not None
        else None
    )
    node = entry.usage_dialect if entry else root
    write(request, "correction" if entry else "entry_create", node)
    obj = Correction.objects.create(
        entry=entry,
        author=request.user,
        dialect=node,
        body=body,
        writing=field(request, "writing", 160, entry is None),
        reason=field(request, "reason", 400, False),
    )
    return Response({"id": obj.pk, "status": obj.status}, status=201)


@api_view(["GET"])
@permission_classes([AllowAny])
def readings(request):
    region(request)
    q = request.query_params.get("q", "").strip()[:128]
    items = Reading.objects.all()
    if q:
        sounds = Q(pinyin__istartswith=q)
        for prefix in nasalized_reading_prefixes(q):
            sounds |= Q(pinyin__istartswith=prefix)
        buc = parse_buc_query(q)
        if (
            buc
            and (buc["explicit_diacritic"] or not buc["native_compatible"])
            and buc["untoned_stems"]
            and " " not in buc["untoned_stems"][0]
        ):
            if buc["has_mark"] and buc["toned"]:
                sounds |= Q(pinyin__in=buc["toned"])
            else:
                for stem in buc["untoned_stems"]:
                    sounds |= Q(pinyin__iexact=stem) | Q(
                        pinyin__in=[stem + str(n) for n in range(1, 9)]
                    )
        search_keys = (
            buc["untoned_flats"]
            if buc and buc["explicit_diacritic"]
            else tuple(filter(None, (flat_spelling(q),)))
        )
        for key in search_keys:
            _, options = spellings(key)
            for option in filter(None, options.split("|")):
                candidates = [option]
                if option.endswith("n") and len(option) > 1 and option[-2] in "aeiouy":
                    candidates.append(option[:-1] + "ⁿ")
                for candidate in candidates:
                    sounds |= Q(pinyin__iexact=candidate) | Q(
                        pinyin__in=[candidate + str(n) for n in range(1, 8)]
                    )
        items = items.filter(
            Q(character=q) | Q(traditional=q) | sounds | Q(ipa__istartswith=q)
        )
    for key in ("initial", "final", "tone", "locality", "reading_type"):
        value = request.query_params.get(key, "").strip()
        if key == "locality" and value in {"山里 游洋", "仙游 游洋"}:
            items = items.filter(locality__in=["山里 游洋", "仙游 游洋"])
        elif value:
            items = items.filter(**{key: value})
    return page(
        request,
        items.values(
            "id",
            "character",
            "traditional",
            "pinyin",
            "ipa",
            "initial",
            "final",
            "tone",
            "locality",
            "reading_type",
        ),
        legacy_reading,
    )


@api_view(["GET"])
@permission_classes([AllowAny])
def expressions(request):
    region(request)
    phrases = Expression.objects.order_by("id").values(
        "id", "mandarin", "character", "pinyin", "english"
    )
    q = request.query_params.get("q", "").strip()[:100]
    if q:
        phrases = phrases.filter(
            Q(character__icontains=q)
            | Q(mandarin__icontains=q)
            | Q(english__icontains=q)
            | Q(pinyin__icontains=q)
        )
    if request.query_params.get("today") == "1":
        total = phrases.count()
        return Response(
            legacy_reading(phrases[timezone.localdate().toordinal() % total])
            if total
            else {}
        )
    return page(request, phrases, legacy_reading)


@never_cache
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def points(request):
    from .rewards import rank

    region(request)
    info = get_object_or_404(UserInfo, user=request.user)
    return Response(
        dict(
            balance=info.points_now,
            total=info.points_sum,
            **rank(info.points_sum),
            products=list(
                Product.objects.filter(active=True)
                .order_by("points", "pk")
                .values("id", "name", "quantity", "points", "details")[:100]
            ),
            orders=[
                dict(
                    id=r.pk,
                    name=r.product.name if r.product else "旧站兑换",
                    status=r.get_status_display(),
                )
                for r in Order.objects.filter(user=request.user)
                .select_related("product")
                .order_by("-created", "-id")[:25]
            ],
        )
    )


@never_cache
@api_view(["GET"])
@permission_classes([IsAuthenticated])
def events(request):
    region(request)
    return page(
        request,
        PointEvent.objects.filter(user=request.user)
        .order_by("-created", "-pk")
        .values("id", "points", "reason", "created"),
        dict,
    )


@api_view(["POST"])
@permission_classes([IsAuthenticated])
@transaction.atomic
def redeem(request, pk):
    region(request)
    try:
        key = uuid.UUID(field(request, "request_key", 36))
    except ValueError:
        raise ValidationError("请提供本次兑换的唯一编号")
    info = get_object_or_404(UserInfo.objects.select_for_update(), user=request.user)
    prior = Order.objects.filter(user=request.user, request_key=key).first()
    if prior:
        if prior.product_id != pk:
            raise ValidationError("兑换编号已使用")
        return Response({"id": prior.pk, "balance": info.points_now})
    product = get_object_or_404(Product.objects.select_for_update(), pk=pk, active=True)
    if not Product.objects.filter(pk=pk, quantity__gt=0).update(
        quantity=F("quantity") - 1
    ):
        raise ValidationError("库存不足")
    if not UserInfo.objects.filter(pk=info.pk, points_now__gte=product.points).update(
        points_now=F("points_now") - product.points
    ):
        raise ValidationError("可用积分不足")
    event = PointEvent.objects.create(
        user=request.user, points=-product.points, reason=f"兑换 · {product.name}"
    )
    order = Order.objects.create(
        user=request.user,
        product=product,
        event=event,
        request_key=key,
        note=field(request, "note", 250, False),
    )
    return Response(
        {"id": order.pk, "balance": info.points_now - product.points}, status=201
    )


@never_cache
@api_view(["GET"])
@permission_classes([AllowAny])
def legacy_destination(request, kind, key):
    from guantou.models import Collection, LegacyImportRecord
    from guantou.legacy_import import SOURCE_SYSTEM
    from django.contrib.auth.models import User

    root = region(request)
    targets = {
        "article": (
            "article_article",
            Article.objects.filter(visible=True, dialect=root),
        ),
        "list": (
            "word_list",
            Collection.objects.filter(Q(is_public=True) | Q(owner_id=request.user.pk)),
        ),
        "user": (
            "auth_user",
            User.objects.filter(is_active=True, user_info__isnull=False),
        ),
    }
    if kind not in targets or len(key) > 120:
        raise Http404
    if kind == "article":
        require_action(request, "article_read", root.pk)
    table, query = targets[kind]
    link = get_object_or_404(
        LegacyImportRecord,
        source_system=SOURCE_SYSTEM,
        source_table=table,
        source_id=key,
        target_model=query.model._meta.label,
    )
    target = get_object_or_404(query, pk=link.target_id)
    return Response({"id": target.pk})
