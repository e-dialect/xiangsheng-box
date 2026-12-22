"""Read-only, daily-session observations for the contribution journey."""

from collections import Counter
from datetime import datetime, time, timedelta
from itertools import groupby
from operator import itemgetter

from django.conf import settings
from django.utils import timezone

from .models import ProductEvent, ProductEventName as Event

# Only client outcomes with a defined meaning enter the report. In particular
# a feed impression is not playback and curation completion is not publication.
OUTCOMES = {
    (Event.LISTEN_FEED_VIEW, "view"): "feed",
    (Event.ENTRY_SEARCH, "success"): "search_found",
    (Event.ENTRY_SEARCH, "empty"): "search_empty",
    (Event.ENTRY_SEARCH, "error"): "search_error",
    (Event.RECORDING_SUBMIT, "success"): "submitted",
    (Event.RECORDING_SUBMIT, "error"): "submit_error",
    (Event.SHARE_CLIPBOARD, "success"): "copied",
    (Event.SHARE_CLIPBOARD, "error"): "copy_error",
    (Event.SHARE_SYSTEM, "attempt"): "share_attempt",
    (Event.SHARE_SYSTEM, "success"): "shared",
    (Event.SHARE_SYSTEM, "error"): "share_error",
    (Event.SHARE_SYSTEM, "cancelled"): "share_cancelled",
    (Event.SHARE_OPENED, "success"): "share_opened",
}
LABELS = {
    "browse": "浏览听音流或发起查词",
    "submit_after_browse": "浏览后收到录音提交结果",
    "success_after_browse": "浏览后收到提交成功",
    "feed": "听音流展示",
    "search": "查词",
    "search_found": "查到结果",
    "search_empty": "未查到结果",
    "search_error": "查词失败",
    "submit": "录音提交有结果",
    "submitted": "录音提交成功",
    "submit_error": "录音提交流程报错",
    "success_after_error": "同一会话先收到错误、后收到成功",
    "copied": "复制分享链接",
    "copy_error": "复制链接出错",
    "share_attempt": "调起系统分享",
    "shared": "系统分享成功回调",
    "share_error": "系统分享失败",
    "share_cancelled": "系统分享取消",
    "share_opened": "接收端冷启动打开",
}
DENOMINATORS = {
    "submit_after_browse": "browse",
    "success_after_browse": "submit_after_browse",
    "submitted": "submit",
    "submit_error": "submit",
    "success_after_error": "submit_error",
    "search_empty": "search",
    "search_error": "search",
}
GAPS = (
    "活动与模型版本",
    "任务开始",
    "真实播放",
    "上传阶段",
    "审核公开",
    "有效 Candidate",
    "遥测丢失量",
)


def session_stages(events):
    """Return each reached stage once, respecting receipt order within the day."""
    seen = set()
    for *_, name, result in events:
        stage = OUTCOMES.get((name, result))
        if not stage:
            continue
        seen.add(stage)
        if name in (Event.LISTEN_FEED_VIEW, Event.ENTRY_SEARCH):
            seen.add("browse")
            if name == Event.ENTRY_SEARCH:
                seen.add("search")
        if name == Event.RECORDING_SUBMIT:
            seen.add("submit")
            if "browse" in seen:
                seen.add("submit_after_browse")
                if stage == "submitted":
                    seen.add("success_after_browse")
            if stage == "submitted" and "submit_error" in seen:
                seen.add("success_after_error")
    return seen


def report(start, end, *, site=None, platform=None, now=None):
    now = now or timezone.now()
    zone = timezone.get_current_timezone()
    since = datetime.combine(start, time.min, tzinfo=zone)
    before = datetime.combine(end + timedelta(days=1), time.min, tzinfo=zone)
    cutoff = now - timedelta(days=min(settings.PRODUCT_EVENT_RETENTION_DAYS, 90))
    if since < cutoff:
        raise ValueError("时间窗超出原始事件保留范围，无法按日会话复算")
    query = ProductEvent.objects.filter(
        received_at__gte=since,
        received_at__lt=before,
        received_at__lte=now,
        event_name__in={name for name, _ in OUTCOMES},
    )
    if site:
        query = query.filter(site=site)
    if platform:
        query = query.filter(platform=platform)
    # Session hashes stay in grouping keys. No raw metadata or identity lookups.
    keys = ("received_at__date", "platform", "site", "session_hash")
    rows = query.order_by(*keys, "received_at", "pk").values_list(
        *keys, "event_name", "result"
    )
    counts = Counter()
    dates = set()
    for key, events in groupby(rows.iterator(), key=itemgetter(0, 1, 2, 3)):
        stages = session_stages(events)
        if stages:
            dates.add(key[0])
            counts.update(stages)

    metrics = {}
    for stage, label in LABELS.items():
        base = DENOMINATORS.get(stage)
        total = counts[base] if base else None
        # Without an observed denominator, absence is not evidence of zero.
        count = counts[stage] if total or stage in counts else None
        if stage == "submit_after_browse" and not counts["submit"]:
            count = None  # No evidence that submission results were reported at all.
        metrics[stage] = {
            "label": label,
            "sessions": count,
            "denominator": base,
            "sample": total or None,
            "rate": round(count / total, 6) if total and count is not None else None,
        }
    warnings = [
        "比例仅基于已收到的客户端事件。漏报与延迟会影响分子和分母。",
        "浏览与提交按接收顺序统计。成功和报错会话可重叠，先错后成功可能来自不同录音。",
        "复制、调起系统分享和接收端打开分别计数，不能推算独立接收人数。",
    ]
    if site:
        warnings.append("仅含已归属该站的事件。当前仅 H5 分享登记站点。")
    if before > now:
        warnings.append("包含未结束的自然日。")
    if len(dates) < (end - start).days + 1:
        warnings.append("窗口内有无可用事件的日期。")
    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "timezone": str(zone),
        "site": site,
        "platform": platform,
        "days_observed": len(dates),
        "unit": "自然日内按平台、站点和临时会话去重",
        "metrics": metrics,
        "unmeasured": list(GAPS),
        "warnings": warnings,
    }
