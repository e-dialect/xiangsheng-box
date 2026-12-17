from django.core.exceptions import ImproperlyConfigured
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from files.assets import (
    AssetConflict,
    QUARANTINE_AGE,
    finalize_purge,
    is_referenced,
    quarantine_asset,
    schedule_purge,
)
from files.models import MediaAsset, MediaObject
from files.private_storage import MediaStorageError


class Command(BaseCommand):
    help = (
        "Plan or apply retention for unreferenced managed media. Defaults to dry run."
    )

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument(
            "--purge",
            action="store_true",
            help="Process at least 30-day-old quarantine",
        )
        parser.add_argument("--limit", type=int, default=50)

    def handle(self, *args, **options):
        limit = options["limit"]
        if not 1 <= limit <= 100:
            raise CommandError("单次处理上限应为 1–100")
        purge = options["purge"]
        apply = options["apply"]
        now = timezone.now()
        queryset = MediaAsset.objects.filter(historical=False)
        if purge:
            queryset = queryset.filter(
                state=MediaAsset.State.QUARANTINED,
                quarantined_at__lte=now - QUARANTINE_AGE,
            ).order_by("quarantined_at", "id")
        else:
            queryset = queryset.filter(
                state=MediaAsset.State.PENDING,
                expires_at__lte=now,
            ).order_by("expires_at", "id")
        candidates = [
            asset.id for asset in queryset[:limit] if not is_referenced(asset)
        ]
        pending = MediaObject.objects.filter(purge_pending_at__isnull=False).order_by(
            "purge_pending_at", "id"
        )
        if not apply:
            self.stdout.write(
                f"预演：候选文件 {len(candidates)}，待重试对象 {min(pending.count(), limit) if purge else 0}"
            )
            return
        changed = 0
        for asset_id in candidates:
            try:
                changed += (
                    schedule_purge(asset_id)
                    if purge
                    else quarantine_asset(asset_id, expired_only=True)
                )
            except (AssetConflict, MediaAsset.DoesNotExist):
                continue
        finalized = 0
        errors = 0
        if purge:
            for object_id in pending.values_list("id", flat=True)[:limit]:
                try:
                    finalized += finalize_purge(object_id)
                except (MediaStorageError, ImproperlyConfigured):
                    errors += 1
        self.stdout.write(
            f"已更新文件 {changed}，已清除对象 {finalized}，待重试失败 {errors}"
        )
        if errors:
            raise CommandError("部分私有对象清除失败，待重试状态已保留")
