from django.core.management.base import BaseCommand, CommandError

from themes.services import DEFAULT_THEME_EVENT_RETENTION_DAYS, prune_theme_events


class Command(BaseCommand):
    help = "清理超过指定保留天数的装扮行为事件明细（ThemeEventLog）"

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=DEFAULT_THEME_EVENT_RETENTION_DAYS,
            help="保留最近 N 天内的事件记录（默认 90 天）",
        )

    def handle(self, *args, **options):
        try:
            deleted = prune_theme_events(days=options["days"])
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS(f"deleted {deleted} theme events"))
