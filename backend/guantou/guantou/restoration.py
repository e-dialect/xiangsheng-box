"""Entry-first collections and lightweight Recording interactions (no legacy writes)."""

from collections import Counter
from heapq import nlargest

from siteconfig.stations import scoped, require_action
from django.db import transaction
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.db.models import Q, Count, Prefetch
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from files.assets import AssetConflict
from files.illustrations import (
    bind_illustration,
    public_illustrations,
    unbind_illustration,
)
from files.models import MediaIllustration, MediaReference
from inbox.models import Notification
from inbox.services import send_event_notification
from user.public_identity import public_name
from utils.exceptions.types.conflict import ConflictException
from .models import (
    Entry,
    Collection,
    CollectionEntry,
    CollectionRecording,
    Recording,
    RecordingEntryLink,
    RecordingLike,
    RecordingComment,
    RecordingCommentLike,
    DailyRecordingSelection,
    UsageAttestation,
)
from .v2_views import (
    selected_dialect_ids,
    visible_entries_for_user,
    visible_recordings_for_user,
    entry_api_queryset,
    recording_card_links,
    with_collection_state,
)
from .v2_serializers import EntryCardSerializer, RecordingSerializer


def active_links(user, *, direct_scope=False):
    return (
        RecordingEntryLink.objects.filter(is_current=True)
        .exclude(status="rejected")
        .filter(
            entry__in=visible_entries_for_user(user, direct_scope=direct_scope),
            recording__in=visible_recordings_for_user(user),
        )
    )


def recording_data(recording, request):
    data = RecordingSerializer(recording, context={"request": request}).data
    links = active_links(request.user).filter(recording=recording)
    ids = set(links.values_list("id", flat=True))
    data["entry_links"] = [link for link in data["entry_links"] if link["id"] in ids]
    data["like_count"] = recording.likes.count()
    data["liked"] = (
        request.user.is_authenticated
        and recording.likes.filter(user=request.user).exists()
    )
    data["comment_count"] = (
        recording.comments.filter(hidden=False)
        .filter(Q(parent=None) | Q(parent__hidden=False))
        .count()
    )
    return data


_UNSET = object()


class CollectionMediaInputSerializer(serializers.Serializer):
    asset_id = serializers.UUIDField()
    alt = serializers.CharField(max_length=240, allow_blank=False, trim_whitespace=True)
    credit = serializers.CharField(
        max_length=160, allow_blank=False, trim_whitespace=True
    )
    license = serializers.ChoiceField(choices=MediaIllustration.LicenseCode.choices)
    license_note = serializers.CharField(
        max_length=240,
        required=False,
        allow_blank=True,
        default="",
        trim_whitespace=True,
    )


class CollectionSerializer(serializers.ModelSerializer):
    media_input = CollectionMediaInputSerializer(
        required=False, allow_null=True, write_only=True
    )

    class Meta:
        model = Collection
        fields = [
            "id",
            "title",
            "description",
            "is_public",
            "owner_id",
            "created_at",
            "updated_at",
            "media_input",
        ]
        read_only_fields = ["owner_id", "created_at", "updated_at"]

    def _apply_media(self, instance, media_input):
        if media_input is _UNSET:
            return
        if media_input is None:
            unbind_illustration(MediaReference.Kind.COLLECTION, instance.pk)
            return
        request = self.context.get("request")
        actor = request.user if request is not None else instance.owner
        try:
            bind_illustration(
                target_kind=MediaReference.Kind.COLLECTION,
                target_id=instance.pk,
                asset_id=media_input["asset_id"],
                alt_text=media_input["alt"],
                credit=media_input["credit"],
                license_code=media_input["license"],
                license_note=media_input.get("license_note", ""),
                is_active=True,
                actor=actor,
                owner_id=instance.owner_id,
                request=request,
            )
        except AssetConflict as exc:
            raise ValidationError({"media_input": str(exc)}) from exc

    @transaction.atomic
    def create(self, validated_data):
        media_input = validated_data.pop("media_input", _UNSET)
        instance = super().create(validated_data)
        self._apply_media(instance, media_input)
        return instance

    @transaction.atomic
    def update(self, instance, validated_data):
        media_input = validated_data.pop("media_input", _UNSET)
        instance = super().update(instance, validated_data)
        self._apply_media(instance, media_input)
        return instance

    def to_representation(self, instance):
        data = super().to_representation(instance)
        illustrations = self.context.get("illustrations")
        if illustrations is None:
            illustrations = public_illustrations(
                MediaReference.Kind.COLLECTION,
                [instance.pk],
                request=self.context.get("request"),
                include_owner_collections=True,
            )
        media = illustrations.get(instance.pk)
        if media:
            data["media"] = media
        return data


class SectionInput(serializers.Serializer):
    entry_id = serializers.IntegerField(min_value=1)
    sort_order = serializers.IntegerField(min_value=0, required=False)


class RecordingInput(serializers.Serializer):
    recording_id = serializers.IntegerField(min_value=1)
    entry_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    sort_order = serializers.IntegerField(min_value=0, required=False)


class OrderInput(serializers.Serializer):
    previous_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), max_length=1000, required=False
    )
    ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), max_length=1000
    )
    section_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)


def append_order(rows):
    last = (
        rows.order_by("-sort_order", "-id").values_list("sort_order", flat=True).first()
    )
    return (last + 1) if last is not None else 0


@method_decorator(never_cache, name="dispatch")
class CollectionViewSet(viewsets.ModelViewSet):
    serializer_class = CollectionSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        # A personal collection has no dialect. Check its publication and
        # ownership here, then filter each member for the actual viewer.
        collections = Collection.objects.all()
        public = collections.filter(is_public=True)
        if self.request.query_params.get("mine") == "true":
            return (
                collections.filter(owner=self.request.user)
                if self.request.user.is_authenticated
                else Collection.objects.none()
            )
        if self.action == "list":
            keyword = self.request.query_params.get("search", "").strip()
            if keyword:
                public = public.filter(
                    Q(title__icontains=keyword) | Q(description__icontains=keyword)
                )
            return public
        return (
            collections.filter(Q(is_public=True) | Q(owner=self.request.user))
            if self.request.user.is_authenticated
            else public
        )

    def owned(self):
        box = self.get_object()
        if box.owner_id != self.request.user.id:
            raise PermissionDenied("只有集盒所有者可以修改")
        return box

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)

    def update(self, request, *args, **kwargs):
        self.owned()
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        self.owned()
        serializer.save()

    def perform_destroy(self, instance):
        self.owned()
        instance.delete()

    def list(self, request, *args, **kwargs):
        queryset = self.filter_queryset(self.get_queryset())
        page = self.paginate_queryset(queryset)
        items = list(page) if page is not None else list(queryset)
        illustrations = public_illustrations(
            MediaReference.Kind.COLLECTION,
            [item.pk for item in items],
            request=request,
            include_owner_collections=True,
        )
        serializer = self.get_serializer(
            items,
            many=True,
            context={**self.get_serializer_context(), "illustrations": illustrations},
        )
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    def retrieve(self, request, *args, **kwargs):
        box = self.get_object()
        data = self.get_serializer(box).data
        data["editable"] = request.user.id == box.owner_id
        viewer = request.user
        directory = list(box.sections.all())
        entries = entry_api_queryset(viewer, direct_scope=True).filter(
            pk__in=[row.entry_id for row in directory]
        )
        entry_map = {
            entry.id: EntryCardSerializer(entry, context={"request": request}).data
            for entry in entries
        }
        collected = list(box.recording_items.all())
        links_qs = active_links(viewer, direct_scope=True).filter(
            recording_id__in=[row.recording_id for row in collected]
        )
        links = set(links_qs.values_list("entry_id", "recording_id"))
        recordings = (
            with_collection_state(visible_recordings_for_user(viewer))
            .filter(pk__in=[row.recording_id for row in collected])
            .select_related(
                "usage_dialect", "usage_dialect__parent", "recorder__user_info"
            )
            .prefetch_related(recording_card_links(request, direct_scope=True))
        )
        recording_map = {
            row["id"]: row
            for row in RecordingSerializer(
                recordings, many=True, context={"request": request}
            ).data
        }

        def collected_item(item):
            recording = recording_map[item.recording_id]
            return {
                "id": item.id,
                "created_at": serializers.DateTimeField().to_representation(
                    item.created_at
                ),
                "recording": recording,
            }

        sections = []
        seen = set()
        grouped = {}
        for item in collected:
            grouped.setdefault(item.section_id, []).append(item)
        for section in directory:
            if section.entry_id not in entry_map:
                continue
            items = []
            for item in grouped.get(section.id, []):
                if item.recording_id not in recording_map:
                    continue
                valid = (section.entry_id, item.recording_id) in links
                if not valid and not data["editable"]:
                    continue
                items.append({**collected_item(item), "needs_review": not valid})
                seen.add(item.recording_id)
            sections.append(
                {
                    "id": section.id,
                    "created_at": (
                        serializers.DateTimeField().to_representation(
                            section.created_at
                        )
                        if section.created_at
                        else None
                    ),
                    "entry": entry_map[section.entry_id],
                    "recordings": items,
                    "recording_count": len(items),
                }
            )
        pending = []
        for item in grouped.get(None, []):
            if item.recording_id not in recording_map:
                continue
            pending.append(collected_item(item))
            seen.add(item.recording_id)
        if data["editable"]:
            shown_items = len(pending) + sum(len(row["recordings"]) for row in sections)
            data["unavailable_count"] = (
                len(directory) - len(sections) + len(collected) - shown_items
            )
        data.update(
            sections=sections,
            pending=pending,
            recording_count=len(seen),
            entry_count=len(sections),
        )
        return Response(data)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def entries(self, request, pk=None):
        box = self.owned()
        Collection.objects.select_for_update().get(pk=box.pk)
        values = SectionInput(data=request.data)
        values.is_valid(raise_exception=True)
        entry = get_object_or_404(
            visible_entries_for_user(request.user, direct_scope=True),
            pk=values.validated_data["entry_id"],
        )
        section, section_created = CollectionEntry.objects.get_or_create(
            collection=box,
            entry=entry,
            defaults={"sort_order": append_order(box.sections)},
        )
        if section_created:
            box.save(update_fields=["updated_at"])
        return Response({"id": section.id})

    @action(detail=True, methods=["delete"], url_path=r"entries/(?P<item_id>[0-9]+)")
    @transaction.atomic
    def remove_entry(self, request, pk=None, item_id=None):
        box = self.owned()
        Collection.objects.select_for_update().get(pk=box.pk)
        get_object_or_404(box.sections, pk=item_id).delete()
        box.save(update_fields=["updated_at"])
        return Response(status=204)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def recordings(self, request, pk=None):
        box = self.owned()
        Collection.objects.select_for_update().get(pk=box.pk)
        values = RecordingInput(data=request.data)
        values.is_valid(raise_exception=True)
        values = values.validated_data
        recording = get_object_or_404(
            visible_recordings_for_user(request.user), pk=values["recording_id"]
        )
        links = active_links(request.user, direct_scope=True).filter(
            recording=recording
        )
        section = None
        section_created = False
        if values.get("entry_id"):
            if not links.filter(entry_id=values["entry_id"]).exists():
                raise ValidationError("请选择录音当前关联的词条")
            section, section_created = CollectionEntry.objects.get_or_create(
                collection=box,
                entry_id=values["entry_id"],
                defaults={"sort_order": append_order(box.sections)},
            )
        elif links.exists():
            raise ValidationError("这段录音已有词条，请选择盒内归属")
        item, item_created = CollectionRecording.objects.get_or_create(
            collection=box,
            section=section,
            recording=recording,
            defaults={
                "sort_order": append_order(box.recording_items.filter(section=section))
            },
        )
        # Explicitly assigning a linked entry confirms organization of a pending item.
        removed = 0
        if section:
            removed, _ = box.recording_items.filter(
                section=None, recording=recording
            ).delete()
        if section_created or item_created or removed:
            box.save(update_fields=["updated_at"])
        return Response({"id": item.id})

    @action(detail=True, methods=["delete"], url_path=r"recordings/(?P<item_id>[0-9]+)")
    @transaction.atomic
    def remove_recording(self, request, pk=None, item_id=None):
        box = self.owned()
        Collection.objects.select_for_update().get(pk=box.pk)
        get_object_or_404(box.recording_items, pk=item_id).delete()
        box.save(update_fields=["updated_at"])
        return Response(status=204)

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def order(self, request, pk=None):
        box = self.owned()
        Collection.objects.select_for_update().get(pk=box.pk)
        values = OrderInput(data=request.data)
        values.is_valid(raise_exception=True)
        data = values.validated_data
        if "section_id" in data:
            if data["section_id"] is not None:
                get_object_or_404(box.sections, pk=data["section_id"])
            rows = box.recording_items.filter(section_id=data["section_id"])
        else:
            rows = box.sections.all()
        if "section_id" in data:
            available = rows.filter(
                recording__in=visible_recordings_for_user(request.user)
            )
        else:
            available = rows.filter(
                entry__in=visible_entries_for_user(request.user, direct_scope=True)
            )
        ids = data["ids"]
        expected = set(available.values_list("id", flat=True))
        ordered = list(rows)
        visible_order = [row.id for row in ordered if row.id in expected]
        previous_ids = data.get("previous_ids")
        if (
            previous_ids is not None
            and ids != visible_order
            and previous_ids != visible_order
        ):
            raise ConflictException("目录顺序已更新，请根据当前顺序重新调整")
        if len(ids) != len(set(ids)) or set(ids) != expected:
            raise ValidationError("排序必须包含该目录全部可见条目且不能重复")
        original_ids = [row.id for row in ordered]
        by_id = {row.id: row for row in ordered}
        positions = [index for index, row in enumerate(ordered) if row.id in expected]
        for position, item_id in zip(positions, ids):
            ordered[position] = by_id[item_id]
        changed = [row.id for row in ordered] != original_ids
        if changed:
            for index, row in enumerate(ordered):
                row.sort_order = index
            rows.model.objects.bulk_update(ordered, ["sort_order"])
            box.save(update_fields=["updated_at"])
        return Response({"ordered": True})


def event_once(actor, recipient, verb, recording, comment=None):
    if not recipient or actor.pk == recipient.pk:
        return
    target_type = "entry" if isinstance(recording, Entry) else "recording"
    metadata = {
        "target_type": target_type,
        "target_id": recording.id,
        "target_url": f"/pages/{'entries' if target_type == 'entry' else 'recordings'}/details?id={recording.id}",
    }
    if comment is not None:
        metadata.update(
            {
                "comment_id": comment.id,
                "parent_comment_id": comment.parent_id,
            }
        )
    obj = comment or recording
    # One notification per actor/object/verb, including unlike/re-like.
    from django.contrib.contenttypes.models import ContentType

    if Notification.objects.filter(
        actor=actor,
        recipient=recipient,
        verb=verb,
        related_content_type=ContentType.objects.get_for_model(obj),
        related_object_id=str(obj.pk),
    ).exists():
        return
    send_event_notification(
        actor=actor,
        recipient=recipient,
        verb=verb,
        action_object=obj,
        metadata=metadata,
        description="你的乡音有了新的回应",
    )


def recording_like(view, request, pk):
    recording = get_object_or_404(visible_recordings_for_user(request.user), pk=pk)
    if request.method == "PUT":
        _, created = RecordingLike.objects.get_or_create(
            recording=recording, user=request.user
        )
        if created:
            event_once(request.user, recording.recorder, "recording.like", recording)
    else:
        RecordingLike.objects.filter(recording=recording, user=request.user).delete()
    return Response(
        {"liked": request.method == "PUT", "like_count": recording.likes.count()}
    )


def discover_recording(view, request, daily=False):
    candidates = (
        scoped(Recording.objects.filter(visibility=True))
        .prefetch_related(recording_card_links(request))
        .order_by("id")
    )
    ids = selected_dialect_ids(request)
    if ids is not None:
        candidates = candidates.filter(usage_dialect_id__in=ids)
    if daily:
        today = timezone.localdate()
        selection = DailyRecordingSelection.objects.filter(date=today).first()
        recording = (
            candidates.filter(pk=selection.recording_id).first() if selection else None
        )
        if recording is None:
            count = candidates.count()
            if not count:
                return Response(None, status=204)
            recording = candidates[today.toordinal() % count]
            if (
                ids is not None
                or getattr(request, "station_scope_ids", None) is not None
            ):
                return Response(recording_data(recording, request))
            if selection:
                DailyRecordingSelection.objects.filter(pk=selection.pk).update(
                    recording=recording
                )
            else:
                selection, _ = DailyRecordingSelection.objects.get_or_create(
                    date=today, defaults={"recording": recording}
                )
                recording = (
                    candidates.filter(pk=selection.recording_id).first() or recording
                )
    else:
        from random import randrange

        count = candidates.count()
        recording = candidates[randrange(count)] if count else None
    return (
        Response(recording_data(recording, request))
        if recording
        else Response(None, status=204)
    )


class CommentInput(serializers.Serializer):
    recording_id = serializers.IntegerField(min_value=1, required=False)
    entry_id = serializers.IntegerField(min_value=1, required=False)
    parent_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    reply_to_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    body = serializers.CharField(max_length=2000)
    client_id = serializers.UUIDField()


class CommentSerializer(serializers.ModelSerializer):
    author_name = serializers.SerializerMethodField()
    author_id = serializers.IntegerField(read_only=True)
    reply_to_id = serializers.IntegerField(read_only=True)
    reply_to_author_name = serializers.SerializerMethodField()
    reply_count = serializers.IntegerField(read_only=True)
    recent_replies = serializers.SerializerMethodField()
    like_count = serializers.SerializerMethodField()
    liked = serializers.SerializerMethodField()
    editable = serializers.SerializerMethodField()

    def get_recent_replies(self, obj):
        if obj.parent_id:
            return []
        replies = getattr(obj, "prefetched_replies", None)
        if replies is None:
            replies = obj.replies.filter(hidden=False).order_by("created_at", "id")
        return CommentSerializer(replies[:3], many=True, context=self.context).data

    def get_author_name(self, obj):
        return public_name(obj.author)

    def get_reply_to_author_name(self, obj):
        if not obj.reply_to_id:
            return ""
        return public_name(obj.reply_to.author)

    def get_like_count(self, obj):
        likes = getattr(obj, "_prefetched_objects_cache", {}).get("likes")
        return len(likes) if likes is not None else obj.likes.count()

    def get_liked(self, obj):
        user = self.context["request"].user
        if not user.is_authenticated:
            return False
        likes = getattr(obj, "_prefetched_objects_cache", {}).get("likes")
        if likes is not None:
            return any(like.user_id == user.id for like in likes)
        return obj.likes.filter(user_id=user.id).exists()

    def get_editable(self, obj):
        user = self.context["request"].user
        return user.is_authenticated and (user.id == obj.author_id or user.is_superuser)

    class Meta:
        model = RecordingComment
        fields = [
            "id",
            "recording_id",
            "entry_id",
            "parent_id",
            "body",
            "author_name",
            "author_id",
            "reply_to_id",
            "reply_to_author_name",
            "reply_count",
            "recent_replies",
            "created_at",
            "like_count",
            "liked",
            "editable",
        ]


@method_decorator(never_cache, name="dispatch")
class RecordingCommentViewSet(viewsets.GenericViewSet):
    target_type = "recording"

    def visible_targets(self):
        return (
            visible_entries_for_user(self.request.user)
            if self.target_type == "entry"
            else visible_recordings_for_user(self.request.user)
        )

    def target_filter(self, target):
        return {self.target_type: target}

    def recipient(self, target):
        return target.created_by if self.target_type == "entry" else target.recorder

    serializer_class = CommentSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    def get_queryset(self):
        recent_replies = (
            RecordingComment.objects.filter(hidden=False)
            .select_related("author__user_info", "reply_to__author__user_info")
            .prefetch_related("likes")
            .order_by("created_at", "id")
        )
        return (
            RecordingComment.objects.filter(
                **{f"{self.target_type}__in": self.visible_targets()},
                hidden=False,
            )
            .filter(Q(parent=None) | Q(parent__hidden=False))
            .annotate(
                reply_count=Count(
                    "replies",
                    filter=Q(replies__hidden=False),
                    distinct=True,
                )
            )
            # annotate 引入 GROUP BY 后 Meta.ordering 不再生效，分页前必须显式排序，
            # 否则 Paginator 会抛 UnorderedObjectListWarning，且并发新增回复时跨页重复/漏项。
            .order_by("created_at", "id")
            .select_related(
                "author__user_info",
                "recording",
                "entry",
                "parent__author",
                "reply_to__author__user_info",
            )
            .prefetch_related(
                "likes",
                Prefetch(
                    "replies",
                    queryset=recent_replies,
                    to_attr="prefetched_replies",
                ),
            )
        )

    def list(self, request):
        values = serializers.IntegerField(min_value=1).run_validation(
            request.query_params.get(f"{self.target_type}_id")
        )
        target = get_object_or_404(self.visible_targets(), pk=values)
        require_action(request, "comment_read", target.usage_dialect_id)
        rows = self.get_queryset().filter(**{f"{self.target_type}_id": values})
        parent_id = request.query_params.get("parent_id")
        if parent_id:
            parent_id = serializers.IntegerField(min_value=1).run_validation(parent_id)
            get_object_or_404(
                self.get_queryset().filter(
                    parent=None,
                    **{f"{self.target_type}_id": values},
                ),
                pk=parent_id,
            )
            rows = rows.filter(parent_id=parent_id)
        else:
            rows = rows.filter(parent=None)
        page = self.paginate_queryset(rows)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    @transaction.atomic
    def create(self, request):
        values = CommentInput(data=request.data)
        values.is_valid(raise_exception=True)
        data = values.validated_data
        target_key = f"{self.target_type}_id"
        other_key = "recording_id" if self.target_type == "entry" else "entry_id"
        if target_key not in data or other_key in data:
            raise ValidationError("评论必须且只能属于当前接口的一种内容")
        recording = get_object_or_404(self.visible_targets(), pk=data[target_key])
        require_action(request, "comment_write", recording.usage_dialect_id)
        if not recording.visibility:
            raise PermissionDenied("内容未公开，不能新增评论")
        parent = None
        reply_to = None
        if data.get("parent_id"):
            parent = get_object_or_404(
                self.get_queryset(),
                pk=data["parent_id"],
                **self.target_filter(recording),
                parent=None,
            )
        if data.get("reply_to_id"):
            if parent is None:
                raise ValidationError("回复具体评论时必须同时提供一级评论")
            reply_to = get_object_or_404(
                self.get_queryset(),
                pk=data["reply_to_id"],
                **self.target_filter(recording),
            )
            if reply_to.parent_id != parent.id:
                raise ValidationError("回复目标不在同一讨论串")
        comment, created = RecordingComment.objects.get_or_create(
            author=request.user,
            client_id=data["client_id"],
            defaults={
                **self.target_filter(recording),
                "parent": parent,
                "reply_to": reply_to,
                "body": data["body"],
            },
        )
        if (
            getattr(comment, target_key) != recording.id
            or comment.parent_id != data.get("parent_id")
            or comment.reply_to_id != data.get("reply_to_id")
            or comment.body != data["body"]
            or comment.hidden
        ):
            raise ValidationError("重复请求标识对应的评论不一致")
        if created:
            owner = self.recipient(recording)
            event_once(
                request.user,
                owner,
                f"{self.target_type}.comment",
                recording,
                comment,
            )
            reply_recipient = reply_to or parent
            if reply_recipient and reply_recipient.author != owner:
                event_once(
                    request.user,
                    reply_recipient.author,
                    f"{self.target_type}.reply",
                    recording,
                    comment,
                )
        return Response(
            self.get_serializer(comment).data, status=201 if created else 200
        )

    def destroy(self, request, pk=None):
        comment = self.get_object()
        if not (comment.author_id == request.user.id or request.user.is_superuser):
            raise PermissionDenied()
        comment.hidden = True
        comment.save(update_fields=["hidden"])
        return Response(status=204)

    @action(
        detail=True,
        methods=["put", "delete"],
        permission_classes=[permissions.IsAuthenticated],
    )
    @transaction.atomic
    def like(self, request, pk=None):
        comment = self.get_object()
        require_action(
            request, "comment_read", getattr(comment, self.target_type).usage_dialect_id
        )
        if request.method == "PUT":
            _, created = RecordingCommentLike.objects.get_or_create(
                comment=comment, user=request.user
            )
            if created:
                event_once(
                    request.user,
                    comment.author,
                    f"{self.target_type}.comment_like",
                    getattr(comment, self.target_type),
                    comment,
                )
        else:
            comment.likes.filter(user=request.user).delete()
        like_count = RecordingCommentLike.objects.filter(comment_id=comment.id).count()
        return Response({"liked": request.method == "PUT", "like_count": like_count})


class EntryCommentViewSet(RecordingCommentViewSet):
    target_type = "entry"


def popular_entries(rows, limit):
    visible = visible_entries_for_user(None)
    likes = (
        active_links(None)
        .filter(recording__likes__isnull=False)
        .order_by()
        .values("entry_id")
        .annotate(total=Count("recording__likes", distinct=True))
        .values_list("entry_id", "total")
    )
    attestations = (
        scoped(UsageAttestation.objects.filter(active=True), "dialect_id")
        .filter(entry__in=visible)
        .order_by()
        .values("entry_id")
        .annotate(total=Count("pk"))
        .values_list("entry_id", "total")
    )
    # Only hydrate evidence, pronunciations and senses after taking the top page.
    scores = Counter(dict(likes))
    scores.update(dict(attestations))
    ranked = nlargest(limit, scores, key=lambda pk: (scores[pk], pk))
    if len(ranked) < limit:
        ranked.extend(
            visible.exclude(pk__in=ranked)
            .order_by("-pk")
            .values_list("pk", flat=True)[: limit - len(ranked)]
        )
    entries = {entry.pk: entry for entry in rows.filter(pk__in=ranked)}
    return [entries[pk] for pk in ranked if pk in entries]


def entry_suggestions(view, request, popular=False):
    # Public only: suggestions and aggregate ranks must not disclose private terms.
    rows = entry_api_queryset(None)
    term = str(request.query_params.get("q", "")).strip()[:120]
    if not popular:
        if not term:
            return Response([])
        from .smart_search import suggest, hint

        suggested = suggest(
            term,
            getattr(request, "station_scope_ids", None),
            selected_dialect_ids(request),
        )
        from .v2_serializers import page_register_annotations

        entries = list(rows.filter(pk__in=suggested))
        cards = EntryCardSerializer(
            entries,
            many=True,
            context={
                "request": request,
                "page_register_annotations": page_register_annotations(entries),
            },
        ).data
        indexed = {r["id"]: r for r in cards}
        result = []
        for pk, (kind, plan) in suggested.items():
            if pk in indexed:
                result.append(
                    {
                        **indexed[pk],
                        "match_info": hint(kind, term),
                        "plan_romanization": plan,
                    }
                )
        return Response(result)
    else:
        rows = popular_entries(rows, limit=8)
    return Response(
        EntryCardSerializer(rows[:8], many=True, context={"request": request}).data
    )
