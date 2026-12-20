import demjson3
from django.contrib.auth.models import User
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache

from guantou.models import Entry, EntrySense, EvidenceRecord, Recording
from guantou.v2_permissions import active_curator_grants
from inbox.models import Notification
from user.dto.user_all import user_all
from user.forms import UserInfoForm
from user.preview_login_index import reserved_login_name
from user.utils import get_user_by_id
from user.passwords import validate_password_policy
from user.avatar import upload_avatar
from utils.exceptions.payload import api_error_payload, field_error, request_id
from utils.exceptions.types.bad_request import BadRequestException
from utils.exceptions.types.forbidden import ForbiddenException
from utils.exceptions.types.unauthorized import WrongPassword
from user.tokens import get_authorization_token, get_request_user, generate_token
from user.models import EmailVerification
from user.verification import check_email_code, normalize_email
from user.verification import is_valid_phone, normalize_phone
from user.models import UserFollow, UserInfo

USERNAME_MAX_LENGTH = 20
USERNAME_VALIDATOR = UnicodeUsernameValidator()


def managed_identity(user):
    from user.preview_staff import is_managed_staff

    return is_managed_staff(user)


def protect_identity(user):
    if managed_identity(user):
        raise ForbiddenException("请使用用户名和密码登录，不能在此修改登录信息")


def username_error(request, message, status):
    return JsonResponse(
        api_error_payload(
            message,
            status,
            data={"username": field_error(message)},
            rid=request_id(request),
        ),
        status=status,
    )


def apply_username_change(request, user, username):
    # Some clients echo the complete profile. An unchanged legacy handle
    # must not block unrelated nickname or dialect edits.
    if username == user.username:
        return None
    protect_identity(user)
    next_name = str(username or "").strip()
    if not next_name:
        return username_error(request, "请输入用户名", 400)
    if len(next_name) > USERNAME_MAX_LENGTH:
        return username_error(request, "用户名不要超过 20 个字", 400)
    try:
        USERNAME_VALIDATOR(next_name)
    except ValidationError:
        return username_error(request, "用户名只能包含字母、数字和 @/./+/-/_", 400)
    if next_name != user.username and (
        reserved_login_name(next_name)
        or User.objects.exclude(pk=user.pk).filter(username__iexact=next_name).exists()
    ):
        return username_error(request, "用户名已被占用", 409)
    user.username = next_name
    return None


def contribution_payload(user, is_owner):
    public_recordings = Recording.objects.filter(recorder=user, visibility=True)
    public_entries = Entry.objects.filter(created_by=user, visibility=True)
    public_senses = EntrySense.objects.filter(created_by=user, entry__visibility=True)
    payload = {
        "recordings": public_recordings.count(),
        "entries": public_entries.count(),
        "senses": public_senses.count(),
        "evidence": EvidenceRecord.objects.filter(contributor=user).count(),
    }
    if not is_owner:
        return payload
    payload.update(
        {
            "recordings_total": Recording.objects.filter(recorder=user).count(),
            "entries_total": Entry.objects.filter(created_by=user).count(),
            "senses_total": EntrySense.objects.filter(created_by=user).count(),
        }
    )
    return payload


class Manage(View):
    # US0201 获取用户信息
    @method_decorator(never_cache)
    def get(self, request, id):
        user = get_user_by_id(id)

        # 创建默认用户信息
        if not hasattr(user, "user_info"):
            user.userinfo = UserInfo.objects.create(user=user, nickname=user.username)
            user.save()

        request_user = get_request_user(request)
        is_owner = request_user.id == id
        profile = user_all(user, private=is_owner)
        profile.update(
            {
                "follower_count": user.follower_relationships.count(),
                "following_count": user.following_relationships.count(),
                "is_following": bool(
                    request_user.is_authenticated
                    and request_user.id != user.id
                    and UserFollow.objects.filter(
                        follower=request_user, followed=user
                    ).exists()
                ),
            }
        )
        response = {
            "user": profile,
            "contribution": contribution_payload(user, is_owner),
        }

        # 如果是本人额外返回邮件
        if is_owner:
            if request_user.is_staff and request_user.is_active:
                from guantou.admin_workbench import admin_links

                profile["admin_links"] = admin_links(request)
            profile["can_curate"] = (
                user.is_superuser or active_curator_grants(user).exists()
            )
            sent = Notification.objects.filter(actor_id=id)
            received = Notification.objects.filter(recipient_id=id)
            unread = received.filter(unread=True)
            response.update(
                {
                    "notification": {
                        "statistics": {
                            "total": sent.count() + received.count(),
                            "sent": sent.count(),
                            "received": received.count(),
                            "unread": unread.count(),
                        },
                    }
                }
            )
        return JsonResponse(response, status=200)

    # US0301 修改用户信息
    @transaction.atomic
    def put(self, request, id):
        request_user = get_request_user(request)
        if request_user.id != id:
            raise ForbiddenException
        user = request_user
        managed = managed_identity(user)
        body = demjson3.decode(request.body)
        info = body["user"]
        mutable_info = dict(info)
        next_username = (
            mutable_info.pop("username") if "username" in mutable_info else None
        )
        if managed:
            # Some clients echo their whole profile. Never rewrite the phone
            # binding while saving a nickname, dialect or avatar.
            current = user.user_info
            if (
                mutable_info.get("telephone", current.telephone) != current.telephone
                or mutable_info.get("email", user.email) != user.email
                or (
                    "wechat" in mutable_info
                    and not isinstance(mutable_info["wechat"], bool)
                )
                or any(key in mutable_info for key in ("password", "newpassword", "qq"))
            ):
                raise ForbiddenException("请使用用户名和密码登录，不能在此修改登录信息")
        if "primary_dialect_id" in mutable_info:
            mutable_info["primary_dialect"] = mutable_info.pop("primary_dialect_id")
        elif isinstance(mutable_info.get("primary_dialect"), dict):
            mutable_info["primary_dialect"] = mutable_info["primary_dialect"].get("id")
        if not managed and "telephone" in mutable_info:
            telephone = normalize_phone(mutable_info["telephone"])
            if telephone and not is_valid_phone(telephone):
                return JsonResponse({"message": "请输入有效的 11 位手机号"}, status=400)
            if (
                telephone
                and UserInfo.objects.exclude(user_id=id)
                .filter(telephone=telephone)
                .exists()
            ):
                return JsonResponse({"message": "手机号已被其他账号使用"}, status=409)
            mutable_info["telephone"] = telephone
        if next_username is not None:
            username_response = apply_username_change(request, user, next_username)
            if username_response:
                return username_response
        form_data = {
            field: (
                user.user_info.primary_dialect_id
                if field == "primary_dialect"
                else getattr(user.user_info, field)
            )
            for field in UserInfoForm.Meta.fields
        }
        previous_avatar = form_data["avatar"]
        form_data.update(mutable_info)
        user_info_form = UserInfoForm(form_data, instance=user.user_info)
        if not user_info_form.is_valid():
            raise ValueError(user_info_form.errors)
        if (
            "avatar" in info
            and user_info_form.cleaned_data["avatar"] != previous_avatar
        ):
            user_info_form.instance.avatar = upload_avatar(
                user.id, user_info_form.cleaned_data["avatar"]
            )
        if managed:
            profile = user_info_form.save(commit=False)
            profile.telephone = form_data["telephone"]
            profile.save(
                update_fields=[
                    "nickname",
                    "avatar",
                    "birthday",
                    "primary_dialect",
                    "updated_at",
                ]
            )
        else:
            user_info_form.save()
        if user.user_info.primary_dialect_id:
            user.user_info.followed_dialects.add(user.user_info.primary_dialect_id)
        try:
            if not managed:
                user.save()
        except IntegrityError:
            if next_username is None:
                raise
            transaction.set_rollback(True)
            return username_error(request, "用户名已被占用", 409)

        return JsonResponse(
            {
                "user": user_all(user, private=True),
                "token": (
                    get_authorization_token(request)
                    if managed
                    else generate_token(user)
                ),
            },
            status=200,
        )


class ManagePassword(View):
    # US0302 更新用户密码
    def put(self, request, id) -> JsonResponse:
        user = get_request_user(request)
        if user.id != id:
            raise ForbiddenException
        protect_identity(user)
        body = demjson3.decode(request.body)
        validate_password_policy(body["newpassword"])
        if user.has_usable_password():
            if not user.check_password(body.get("oldpassword") or ""):
                raise WrongPassword()
        user.set_password(body["newpassword"])
        user.save()
        return JsonResponse(
            {
                "user": user_all(user, private=True),
                "token": generate_token(user),
            },
            status=200,
        )


class ManageEmail(View):
    # US0303 更新用户邮箱
    def put(self, request, id) -> JsonResponse:
        user = get_request_user(request)
        if user.id != id:
            raise ForbiddenException
        protect_identity(user)
        body = demjson3.decode(request.body)
        email = normalize_email(body["email"])
        if User.objects.exclude(pk=user.pk).filter(email__iexact=email).exists():
            return JsonResponse({"msg": "该邮箱已被绑定"}, status=409)
        try:
            with transaction.atomic():
                if not check_email_code(
                    email,
                    body["code"],
                    EmailVerification.Purpose.BIND,
                ):
                    raise BadRequestException("验证码错误")
                user.email = email
                user.save(update_fields=["email"])
        except IntegrityError:
            return JsonResponse({"msg": "该邮箱已被绑定"}, status=409)
        return JsonResponse({"user": user_all(user, private=True)}, status=200)

    # US0306 解绑邮箱
    def delete(self, request, id) -> JsonResponse:
        user = get_request_user(request)
        if user.id != id:
            raise ForbiddenException
        protect_identity(user)
        # 确保至少绑定了微信
        if not user.user_info.wechat:
            return JsonResponse({"msg": "未绑定微信，无法解绑邮箱"}, status=403)
        user.email = ""
        user.save()
        return JsonResponse({"user": user_all(user, private=True)}, status=200)
