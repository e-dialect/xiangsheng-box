from django.contrib.auth.models import User
from django.db import models, transaction


class UserInfo(models.Model):
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="user_info",
        verbose_name="用户",
        primary_key=True,
    )
    wechat = models.CharField(
        max_length=128, blank=True, verbose_name="微信标识码"
    )  # openid
    xhs = models.CharField(
        max_length=128, blank=True, verbose_name="小红书标识码"
    )  # openid
    qq = models.CharField(max_length=128, blank=True, verbose_name="qq标识码")  # openid
    nickname = models.CharField(blank=True, max_length=100, verbose_name="昵称")
    birthday = models.DateField(
        blank=True, null=True, default=None, verbose_name="生日"
    )
    telephone = models.CharField(blank=True, max_length=50, verbose_name="电话")
    # A verified binding must never be used to merge a historical identity.
    phone_verified_at = models.DateTimeField(null=True, editable=False)
    avatar = models.URLField(
        default="",
        blank=True,
        verbose_name="头像",
    )
    primary_dialect = models.ForeignKey(
        "guantou.Dialect",
        on_delete=models.SET_NULL,
        related_name="primary_users",
        null=True,
        blank=True,
        verbose_name="主要方言点",
    )
    followed_dialects = models.ManyToManyField(
        "guantou.Dialect",
        related_name="subscribers",
        blank=True,
        verbose_name="关注的方言点",
    )
    legacy_location = models.JSONField(
        default=dict,
        blank=True,
        editable=False,
        verbose_name="迁移前行政地点",
    )
    points_sum = models.IntegerField(default=0, verbose_name="总积分")
    points_now = models.IntegerField(default=0, verbose_name="当前积分")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    def save(self, *args, **kwargs):
        from files.assets import (
            AssetConflict,
            bind_avatar_url,
            managed_url_id,
            retire_replaced_reference,
        )
        from files.models import MediaReference
        from utils.exceptions.types.bad_request import BadRequestException

        update_fields = kwargs.get("update_fields")
        if update_fields is not None and "avatar" not in update_fields:
            return super().save(*args, **kwargs)
        is_managed = managed_url_id(self.avatar) is not None
        if self._state.adding and not is_managed:
            return super().save(*args, **kwargs)
        with transaction.atomic():
            User.objects.select_for_update().only("pk").get(pk=self.user_id)
            if is_managed:
                try:
                    bind_avatar_url(self.avatar, self.user_id)
                except AssetConflict as exc:
                    raise BadRequestException(str(exc)) from exc
            else:
                retire_replaced_reference(MediaReference.Kind.AVATAR, self.user_id)
            return super().save(*args, **kwargs)

    def __str__(self):
        return self.user.username

    def ID(self):
        return self.user.id

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["wechat"],
                condition=~models.Q(wechat=""),
                name="unique_nonempty_user_wechat",
            ),
            models.UniqueConstraint(
                fields=["xhs"],
                condition=~models.Q(xhs=""),
                name="unique_nonempty_user_xhs",
            ),
            models.UniqueConstraint(
                fields=["qq"],
                condition=~models.Q(qq=""),
                name="unique_nonempty_user_qq",
            ),
            models.UniqueConstraint(
                fields=["telephone"],
                condition=~models.Q(telephone=""),
                name="unique_nonempty_user_telephone",
            ),
        ]
        verbose_name_plural = "用户详细信息"
        verbose_name = "用户详细信息"


class UserFollow(models.Model):
    follower = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="following_relationships",
        verbose_name="关注者",
    )
    followed = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name="follower_relationships",
        verbose_name="被关注者",
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["follower", "followed"], name="unique_user_follow"
            ),
            models.CheckConstraint(
                condition=~models.Q(follower=models.F("followed")),
                name="prevent_self_follow",
            ),
        ]
        verbose_name = "用户关注"
        verbose_name_plural = "用户关注"


class EmailVerification(models.Model):
    class Purpose(models.TextChoices):
        REGISTER = "register", "注册"
        BIND = "bind", "绑定邮箱"
        RESET_PASSWORD = "reset_password", "重置密码"

    normalized_email = models.EmailField(max_length=254)
    purpose = models.CharField(max_length=32, choices=Purpose.choices)
    subject = models.CharField(max_length=150, blank=True, default="")
    code_digest = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    delivered_at = models.DateTimeField(null=True, blank=True)
    consumed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["normalized_email", "purpose", "subject"],
                name="unique_email_verification_scope",
            )
        ]
        indexes = [models.Index(fields=["expires_at"], name="email_code_expires_idx")]
        verbose_name = "邮箱验证码"
        verbose_name_plural = "邮箱验证码"


class WechatLoginRequest(models.Model):
    class Channel(models.TextChoices):
        WEB = "web"
        WEB_QR = "web_qr"
        APP = "app"

    class Status(models.TextChoices):
        PENDING = "pending"
        CONFIRMED = "confirmed"
        REDEEMED = "redeemed"
        CANCELLED = "cancelled"

    id = models.CharField(primary_key=True, max_length=32)
    channel = models.CharField(max_length=6, choices=Channel.choices)
    exchange_digest = models.CharField(max_length=64)
    expires_at = models.DateTimeField(db_index=True)
    status = models.CharField(
        max_length=9, choices=Status.choices, default=Status.PENDING
    )
    user = models.ForeignKey(User, null=True, on_delete=models.CASCADE)
    openid_digest = models.CharField(max_length=64, blank=True)
    is_new = models.BooleanField(default=False)


class PhoneChallenge(models.Model):
    """Only the most recently delivered code is usable, across all workers."""

    phone_key = models.CharField(max_length=64, primary_key=True)
    reservation = models.UUIDField()
    digest = models.CharField(max_length=64, blank=True)
    expires_at = models.DateTimeField(db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    decision_digest = models.CharField(max_length=64, blank=True, editable=False)
    decision_snapshot = models.CharField(max_length=64, blank=True, editable=False)


class SmsWindow(models.Model):
    key = models.CharField(max_length=64, primary_key=True)
    resets_at = models.DateTimeField(db_index=True)
    count = models.PositiveIntegerField(default=0)


class XhsPhoneGrant(models.Model):
    """Short-lived replay guard. Never persist the number or provider secrets."""

    payload_digest = models.CharField(max_length=64, primary_key=True)
    code_digest = models.CharField(max_length=64, unique=True)
    decision_digest = models.CharField(max_length=64, unique=True)
    decision_snapshot = models.CharField(max_length=64)
    expires_at = models.DateTimeField(db_index=True)
    used = models.BooleanField(default=False)
