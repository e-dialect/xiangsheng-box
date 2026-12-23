import json
from datetime import date

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from config.product_origins import PROFILE_KEY
from productanalytics.funnel import report
from productanalytics.models import ProductPlatform


def markdown(data):
    rows = [
        "# 投稿旅程观测",
        "",
        f"{data['start']} 至 {data['end']}（{data['timezone']}） · "
        f"{data['site'] or '全部站点含未归属'} · {data['platform'] or '全部平台'}",
        f"{data['unit']}，有事件的日期共 {data['days_observed']} 天。缺少样本或分母显示为 —。",
        "",
        "| 观察项 | 日会话数 | 分母 | 比例 |",
        "| --- | ---: | --- | ---: |",
    ]
    for item in data["metrics"].values():
        count = item["sessions"] if item["sessions"] is not None else "—"
        base = "—"
        if item["sample"]:
            label = data["metrics"][item["denominator"]]["label"]
            base = f"{label}（{item['sample']}）"
        percent = "—" if item["rate"] is None else f"{item['rate']:.1%}"
        rows.append(f"| {item['label']} | {count} | {base} | {percent} |")
    rows += [
        "",
        "尚未观测到独立口径的项目包括" + "、".join(data["unmeasured"]) + "。",
        "",
    ]
    rows.extend("- " + note for note in data["warnings"])
    return "\n".join(rows)


class Command(BaseCommand):
    help = "只读导出指定日期范围的匿名日会话漏斗，不清理或回写事件"

    def add_arguments(self, parser):
        parser.add_argument("--start", required=True, type=date.fromisoformat)
        parser.add_argument("--end", required=True, type=date.fromisoformat)
        parser.add_argument("--site")
        parser.add_argument("--platform", choices=ProductPlatform.values)
        parser.add_argument(
            "--format", choices=("json", "markdown"), default="markdown"
        )

    def handle(self, *args, **options):
        start, end = options["start"], options["end"]
        if not start <= end <= timezone.localdate():
            raise CommandError("日期必须按先后排列，结束日不能晚于今天")
        site = options["site"]
        if site is not None and not PROFILE_KEY.fullmatch(site):
            raise CommandError("站点标识无效")
        try:
            data = report(start, end, site=site, platform=options["platform"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        if options["format"] == "json":
            return json.dumps(data, ensure_ascii=False, indent=2)
        return markdown(data)
