"""Credit each new Puxian contribution at most once, after independent review."""

from bisect import bisect_right

from django.db import transaction
from django.db.models import F

from guantou.models import LegacyImportRecord
from siteconfig.stations import root_for
from user.models import UserInfo
from .models import PointEvent


def rank(total):
    return {
        "level": 1 + bisect_right((100, 500, 1000, 2000, 5000), total),
        "title": ("语言小白", "语言学者", "语言大师")[bisect_right((200, 500), total)],
    }


def _in_reward_region(dialect_id):
    # The shared publishing workflow also runs without the Puxian catalog.
    try:
        root = root_for("pxm")
    except LookupError:
        return False
    return root is not None and dialect_id in root.descendant_ids()


@transaction.atomic
def credit_publication(obj, reviewer):
    label = obj._meta.label
    if label == "guantou.Recording":
        if not obj.media_id or not obj.visibility or obj.status != obj.Status.PUBLISHED:
            return False
        if not _in_reward_region(obj.usage_dialect_id):
            return False
        user_id, value, reason = obj.recorder_id, 30, "贡献语音"
    elif label == "heritage.Article" and obj.visible:
        if not _in_reward_region(obj.dialect_id):
            return False
        user_id, value, reason = obj.author_id, 50, "贡献文章"
    elif label == "exams.Question" and obj.visible and obj.source_id is None:
        user_id, value, reason = obj.author_id, 30, "贡献题库"
    else:
        return False
    if (
        not user_id
        or user_id == reviewer.pk
        or LegacyImportRecord.objects.filter(
            target_model=label, target_id=obj.pk
        ).exists()
    ):
        return False
    info = UserInfo.objects.select_for_update().filter(user_id=user_id).first()
    if not info:
        return False
    _, created = PointEvent.objects.get_or_create(
        source_key=f"{label}/{obj.pk}",
        defaults={"user_id": user_id, "points": value, "reason": reason},
    )
    if created:
        UserInfo.objects.filter(pk=info.pk).update(
            points_now=F("points_now") + value, points_sum=F("points_sum") + value
        )
    return created
