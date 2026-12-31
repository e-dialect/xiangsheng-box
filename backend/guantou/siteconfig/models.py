from django.db import models

from .capabilities import default_remote_capabilities, validate_remote_capabilities
from .profile_layout import default_enabled_tools, default_home_sections


class SiteSettings(models.Model):
    announcements = models.JSONField(default=list, blank=True, verbose_name="公告排序")
    featured_announcements = models.JSONField(
        default=list, blank=True, verbose_name="推荐公告"
    )
    # Kept only so historical deployments can be migrated without destroying data.
    # No public or admin surface reads or writes this retired legacy setting.
    featured_cans = models.JSONField(default=list, blank=True, verbose_name="推荐罐头")
    carousel = models.JSONField(default=list, blank=True, verbose_name="首页轮播")
    remote_capabilities = models.JSONField(
        default=default_remote_capabilities,
        blank=True,
        validators=[validate_remote_capabilities],
        verbose_name="远程能力开关",
        help_text="只能关闭客户端已编译的能力；不能凭空启用未编译能力。",
    )
    updated_at = models.DateTimeField(auto_now=True, verbose_name="更新时间")

    @classmethod
    def get_solo(cls):
        item, _ = cls.objects.get_or_create(pk=1)
        return item

    def save(self, *args, **kwargs):
        self.pk = 1
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        return None

    def __str__(self):
        return "乡声集盒站点运营配置"

    class Meta:
        verbose_name = "站点运营配置"
        verbose_name_plural = "站点运营配置"


class ProductProfile(models.Model):
    """A registered product identity, independent of global site settings."""

    key = models.SlugField(max_length=40, primary_key=True, verbose_name="站点标识")
    # Restoring an older revision is a new publication too.
    publication_version = models.PositiveBigIntegerField(default=0, editable=False)
    editors = models.ManyToManyField(
        "auth.User",
        blank=True,
        related_name="editable_product_profiles",
        verbose_name="站点编辑",
    )
    active_revision = models.ForeignKey(
        "ProductProfileRevision",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
        verbose_name="线上版本",
    )

    class Meta:
        verbose_name = "产品站点"
        verbose_name_plural = "产品站点"

    def __str__(self):
        return self.key


class ProductProfileRevision(models.Model):
    profile = models.ForeignKey(
        ProductProfile,
        related_name="revisions",
        on_delete=models.PROTECT,
        verbose_name="站点",
    )
    name = models.CharField(max_length=60, verbose_name="产品名称")
    credit = models.CharField(max_length=80, blank=True, verbose_name="署名")
    default_dialect = models.CharField(
        max_length=160, blank=True, verbose_name="默认查词方言限定码"
    )
    local_tools_dialect = models.CharField(
        max_length=160, blank=True, verbose_name="地方工具方言限定码"
    )
    home_sections = models.JSONField(
        default=default_home_sections, blank=True, verbose_name="首页栏目"
    )
    enabled_tools = models.JSONField(
        default=default_enabled_tools, blank=True, verbose_name="启用工具"
    )
    featured = models.JSONField(default=list, blank=True, verbose_name="精选")
    # Existing drafts have no verifiable base. Copy after review to start afresh.
    base_version = models.PositiveBigIntegerField(null=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="创建时间")
    first_published_at = models.DateTimeField(
        null=True, blank=True, editable=False, verbose_name="首次发布时间"
    )

    class Meta:
        ordering = ["-id"]
        verbose_name = "站点版本"
        verbose_name_plural = "站点版本"

    def clean(self):
        super().clean()
        from .product_profiles import validate_profile_revision

        validate_profile_revision(self)

    def save(self, *args, **kwargs):
        if self._state.adding and self.base_version is None:
            self.base_version = ProductProfile.objects.values_list(
                "publication_version", flat=True
            ).get(pk=self.profile_id)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.profile_id} / {self.pk or '草稿'}"


class RegionalGrant(models.Model):
    """One bounded role. Delegation records a parent so revocation cascades."""

    class Role(models.TextChoices):
        MANAGER = "manager", "地区管理员"
        RECORDING = "recording", "录音审核"
        LOCATION = "location", "采录精确定位查阅"
        TOOLS = "tools", "资料包维护"
        EDITOR = "editor", "词典编辑"
        ARTICLE = "article", "文章运营"
        MEDIA = "media", "文件管理"
        EXAM = "exam", "考试管理"
        ISSUER = "issuer", "证书签发"
        REWARD = "reward", "积分管理"

    user = models.ForeignKey(
        "auth.User", on_delete=models.CASCADE, verbose_name="后台用户"
    )
    dialect = models.ForeignKey(
        "guantou.Dialect", on_delete=models.PROTECT, verbose_name="地区及下级"
    )
    role = models.CharField(max_length=16, choices=Role.choices, verbose_name="角色")
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        editable=False,
        related_name="delegations",
    )
    curator = models.OneToOneField(
        "guantou.CuratorGrant", on_delete=models.PROTECT, null=True, editable=False
    )
    valid_until = models.DateTimeField(verbose_name="授权截止时间")
    reason = models.CharField(max_length=240, verbose_name="授权原因")

    class Meta:
        verbose_name = verbose_name_plural = "地区授权"
        constraints = [
            models.UniqueConstraint(
                fields=("user", "dialect", "role"), name="unique_station_role"
            )
        ]

    def __str__(self):
        return f"{self.user} · {self.dialect} · {self.get_role_display()}"


class StationRule(models.Model):
    class Action(models.TextChoices):
        RECORD = "recording", "上传录音"
        CREATE = "entry_create", "补充词条"
        CORRECT = "correction", "提出纠错"
        ATTEST = "usage_attestation", "地区补证"
        COMMENT_READ = "comment_read", "阅读评论及点赞"
        COMMENT = "comment_write", "发表评论及回复"
        ARTICLE_READ = "article_read", "阅读文章及点赞"
        ARTICLE = "article_write", "发表文章"
        EXAM = "self_test", "在线自测"

    profile = models.ForeignKey(
        ProductProfile, on_delete=models.PROTECT, verbose_name="站点"
    )
    dialect = models.ForeignKey(
        "guantou.Dialect", on_delete=models.PROTECT, verbose_name="生效地区"
    )
    platform = models.CharField(
        max_length=10,
        choices=[
            ("h5", "网页"),
            ("mp-weixin", "微信小程序"),
            ("mp-xhs", "小红书小程序"),
        ],
        verbose_name="客户端",
    )
    action = models.CharField(
        max_length=32, choices=Action.choices, verbose_name="操作"
    )
    enabled = models.BooleanField(default=True, verbose_name="允许（仍遵循上级配置）")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = verbose_name_plural = "地区功能开关"
        constraints = [
            models.UniqueConstraint(
                fields=("profile", "dialect", "platform", "action"),
                name="unique_station_action",
            )
        ]

    def __str__(self):
        return f"{self.profile} · {self.dialect} · {self.get_platform_display()} · {self.get_action_display()}"
