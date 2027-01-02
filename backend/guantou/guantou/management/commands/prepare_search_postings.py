from django.core.management.base import BaseCommand, CommandError

from guantou.search_profiles.shared_postings import prepare_station


class Command(BaseCommand):
    help = "资料发布提交后，为一个地区站预计算可选的本机公开检索倒排"

    def add_arguments(self, parser):
        parser.add_argument("--station", required=True, help="已配置方言根的站点键")

    def handle(self, *args, **options):
        try:
            size = prepare_station(options["station"])
        except LookupError as exc:
            raise CommandError("无法解析地区站方言根") from exc
        except OSError as exc:
            raise CommandError("无法访问私有倒排文件，请检查目录和存储空间") from exc
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(f"已回读校验本机倒排，共 {size} 字节")
