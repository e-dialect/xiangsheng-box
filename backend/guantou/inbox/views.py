import demjson3
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db import OperationalError, connection
from django.db.models import Q
from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt

from user.recipients import eligible_recipients
from user.tokens import get_authorization_token, get_request_user, token_check
from utils.exceptions.types.bad_request import BadRequestException
from utils.exceptions.types.unauthorized import UnauthorizedException

from .dto import notification_normal
from .kinship import send_kinship
from .models import Notification
from .services import mark_notification_read, send_notification


class Notifications(View):
    def post(self, request):
        user = get_request_user(request)
        if not user.id:
            raise UnauthorizedException()
        body = demjson3.decode(request.body)
        raw_recipients = body.get("recipients")
        if not isinstance(raw_recipients, list) or not raw_recipients:
            raise BadRequestException("请选择收件人")
        recipient_ids = set()
        for value in raw_recipients:
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, str))
                or not str(value).isascii()
                or not (str(value) == "-1" or str(value).isdigit())
                or len(str(value)) > 11
            ):
                raise BadRequestException("收件人无效")
            recipient_id = int(value)
            if recipient_id != -1 and not 0 < recipient_id <= 2147483647:
                raise BadRequestException("收件人无效")
            recipient_ids.add(recipient_id)
        if recipient_ids == {-1}:
            recipients = list(
                User.objects.filter(is_superuser=True, is_active=True).exclude(
                    id=user.id
                )
            )
        else:
            recipients = list(eligible_recipients(user).filter(id__in=recipient_ids))
            if len(recipients) != len(recipient_ids):
                raise BadRequestException("收件人不可用，请重新选择")
        if not recipients:
            raise BadRequestException("暂无可用收件人")
        if "kinship_dialect" in body:
            if recipient_ids != {-1}:
                raise BadRequestException("称谓投稿仅限管理员收件箱")
            try:
                ids = send_kinship(request, user, recipients, body)
            except OperationalError as error:
                if connection.vendor != "sqlite" or "locked" not in str(error).lower():
                    raise
                return JsonResponse({"detail": "正在处理投稿，请稍后重试"}, status=409)
            return JsonResponse({"notifications": ids})
        title = body["title"] if "title" in body else None
        notifications = send_notification(
            user, recipients, body["content"], title=title
        )
        return JsonResponse({"notifications": notifications}, status=200)

    @method_decorator(never_cache)
    def get(self, request):
        user = get_request_user(request)
        if not user.id:
            raise UnauthorizedException()
        allowed = Q(actor_id=user.id) | Q(recipient_id=user.id)
        if user.is_staff:
            allowed |= Q(public=True)
        notifications = Notification.objects.filter(allowed).select_related(
            "actor__user_info", "recipient__user_info"
        )
        if "from" in request.GET:
            notifications = notifications.filter(actor_id=request.GET["from"])
        elif "to" in request.GET:
            notifications = notifications.filter(recipient_id=request.GET["to"])
        else:
            notifications = notifications.filter(recipient_id=user.id)
        if "unread" in request.GET:
            if request.GET["unread"] in ["True", "true", "1"]:
                notifications = notifications.filter(unread=True)
            elif request.GET["unread"] in ["False", "false", "0"]:
                notifications = notifications.filter(unread=False)
            else:
                raise BadRequestException("unread should be True or False")
        if "verb" in request.GET:
            verbs = [item for item in request.GET["verb"].split(",") if item]
            if not verbs:
                raise BadRequestException("verb 不能为空")
            known_verbs = {value for value, _label in Notification.Verb.choices} | {
                "curation.review"
            }
            unknown = [value for value in verbs if value not in known_verbs]
            if unknown:
                raise BadRequestException(f"未知 verb: {', '.join(unknown)}")
            notifications = notifications.filter(verb__in=verbs)

        page_size = int(request.GET.get("pageSize", 10))
        page = int(request.GET.get("page", 1))
        pages = Paginator(notifications, page_size)
        unread_count = Notification.objects.filter(recipient=user, unread=True).count()
        return JsonResponse(
            {
                "notifications": [
                    notification_normal(notification)
                    for notification in pages.page(page)
                ],
                "total": notifications.count(),
                "pages": pages.num_pages,
                "unread_count": unread_count,
            },
            status=200,
        )


@csrf_exempt
@never_cache
def manage_notification(request, id):
    if request.method != "GET":
        return JsonResponse({}, status=405)
    user = get_request_user(request)
    if not user.id:
        return JsonResponse({}, status=401)
    allowed = Q(actor_id=user.id) | Q(recipient_id=user.id)
    if user.is_superuser:
        allowed |= Q(public=True)
    notification = Notification.objects.filter(allowed, id=id).first()
    if not notification:
        return JsonResponse({}, status=404)
    if user.id == notification.recipient_id:
        mark_notification_read(notification)
    return JsonResponse(notification_normal(notification), status=200)


@csrf_exempt
def mark_notifications_read(request):
    user = token_check(get_authorization_token(request))
    if not user:
        return JsonResponse({}, status=401)
    if request.method != "PUT":
        return JsonResponse({}, status=405)
    body = demjson3.decode(request.body) if len(request.body) else {}
    notifications = Notification.objects.filter(recipient_id=user.id)
    if "notifications" in body:
        notifications = notifications.filter(id__in=body["notifications"])
    for notification in notifications:
        mark_notification_read(notification)
    return JsonResponse({}, status=200)
