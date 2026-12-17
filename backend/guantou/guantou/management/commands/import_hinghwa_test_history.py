"""Only accept an explicitly rehearsed, same-application projection over stdin."""

import json
import secrets
import sys

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from user.preview_history import HistoryPlan
from user.preview_history_projection import MAX_BYTES, parse
from user.preview_identity_projection import SHA
from user.preview_wechat import enabled


class Command(BaseCommand):
    help = "从标准输入读取原账号历史，默认只核对，限兴化语记测试站。"

    def add_arguments(self, parser):
        parser.add_argument("--apply", action="store_true")
        parser.add_argument("--expect", help="确认预演返回的批次摘要")

    def handle(self, *args, **options):
        if not enabled():
            raise CommandError("仅允许在兴化语记测试站恢复个人历史")
        apply = options["apply"]
        expect = options["expect"]
        if (apply or expect is not None) and not SHA.fullmatch(expect or ""):
            raise CommandError("请先核对个人历史的预演摘要")
        try:
            data = parse(sys.stdin.buffer.read(MAX_BYTES + 1))
        except ValueError as error:
            raise CommandError(str(error)) from None
        lock = apply and connection.vendor == "sqlite"
        if lock:
            connection.ensure_connection()
            old_mode = connection.transaction_mode
            connection.transaction_mode = "IMMEDIATE"
        try:
            with transaction.atomic():
                plan = HistoryPlan(data)
                if expect and not secrets.compare_digest(plan.sha256, expect):
                    raise CommandError("来源或测试站关联有变化，请重新预演")
                if apply:
                    plan.apply()
                    if HistoryPlan(data).receipts:
                        raise CommandError("写入后复核仍有待恢复记录，已回滚")
        finally:
            if lock:
                connection.transaction_mode = old_mode
        self.stdout.write(
            json.dumps(
                dict(applied=apply, sha256=plan.sha256, **plan.counts), sort_keys=True
            )
        )
