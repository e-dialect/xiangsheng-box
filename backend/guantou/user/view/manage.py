import demjson3
from django.contrib.auth.models import User
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError
from django.db import IntegrityError, OperationalError, transaction
from django.http import JsonResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables
from user import sms
from user.phone_identity import ambiguous_binding, binding_review, record_binding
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


@transaction.atomic
@sensitive_variables()
def bind_phone(user, phone, code):
    if not is_valid_phone(phone):
        return JsonResponse({"message": "请输入有效的 11 位手机号"}, status=400)
    if not code or not sms.consume(
        phone, code, binding=sms.binding_scope(user.user_info)
    ):
        return JsonResponse({"message": "请验证新手机号"}, status=400)
    if ambiguous_binding(phone):
        return binding_review()
    try:
        with transaction.atomic():
            locked = User.objects.select_for_update().get(pk=user.pk)
            protect_identity(locked)
            profile = UserInfo.objects.select_for_update().get(user=locked)
            if (
                not locked.is_active
                or profile.telephone != user.user_info.telephone
                or profile.updated_at != user.user_info.updated_at
            ):
                return JsonResponse({"message": "请刷新账号信息"}, status=409)
            profile.telephone = phone
            profile.phone_verified_at = timezone.now()
            profile.save(update_fields=["telephone", "phone_verified_at", "updated_at"])
            record_binding(profile, "phone_bound", locked)
    except IntegrityError:
        return JsonResponse(
            {"message": "该号码无法直接绑定，请使用手机号登录入口"}, status=409
        )
    return JsonResponse(
        {"user": user_all(locked, private=True), "token": generate_token(locked)}
    )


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
    @method_decorator(never_cache)
    @method_decorator(sensitive_variables())
    def put(self, request, id):
        user = get_request_user(request)
        if user.id != id:
            raise ForbiddenException
        info = demjson3.decode(request.body)["user"]
        # Older clients echo the stored (sometimes formatted) value. Profile
        # writes drop telephone below, so an exact echo requires no rebinding.
        if "telephone" in info and info["telephone"] != user.user_info.telephone:
            phone = normalize_phone(info["telephone"])
            try:
                if phone != user.user_info.telephone:
                    protect_identity(user)
                    if set(info) - {"telephone", "phone_code"}:
                        return JsonResponse(
                            {"message": "请单独验证新手机号"}, status=400
                        )
                    # Consume the code as the first write in the transaction.
                    return bind_phone(user, phone, info.get("phone_code"))
            except OperationalError as error:
                if "locked" not in str(error).lower():
                    raise
                return JsonResponse({"message": "请刷新账号信息"}, status=409)
        if "phone_code" in info:
            return JsonResponse({"message": "请验证新手机号"}, status=400)
        return self._save_profile(request, user, info)

    @transaction.atomic
    def _save_profile(self, request, user, info):
        managed = managed_identity(user)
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
        mutable_info.pop("telephone", None)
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
        # Never restore an old binding from a stale profile form.
        profile = user_info_form.save(commit=False)
        profile.save(
            update_fields=[
                "nickname",
                "avatar",
                "birthday",
                "primary_dialect",
                "updated_at",
            ]
        )
        if user.user_info.primary_dialect_id:
            user.user_info.followed_dialects.add(user.user_info.primary_dialect_id)
        try:
            if not managed and next_username is not None:
                user.save(update_fields=["username"])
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
