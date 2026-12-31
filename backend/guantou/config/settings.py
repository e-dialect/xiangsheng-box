import os
import time

import environ
from django.core.exceptions import ImproperlyConfigured
from .station_registry import bind_station_hosts

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROJECT_ROOT = os.path.dirname(os.path.dirname(BASE_DIR))

env = environ.Env()
explicit_env_file = os.environ.get("ENV_FILE")
if explicit_env_file:
    environ.Env.read_env(explicit_env_file)
else:
    # Keep direct ``manage.py`` invocations and repository-root launches in
    # agreement. Real environment variables always win over either file.
    environ.Env.read_env(os.path.join(PROJECT_ROOT, ".env"))
    environ.Env.read_env(os.path.join(BASE_DIR, ".env"))

ENVIRONMENT = env.str("ENVIRONMENT", "development").strip().lower()
# Resolve writable defaults before this module creates the log directory.
DEFAULT_DATA_DIR = "/data" if ENVIRONMENT == "production" else BASE_DIR

# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/3.0/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = env.str("SECRET_KEY", "DEFAULT_SECRET_KEY")

# Default closed. See docs/platform/auth.md before enabling reviewed purposes.
RECORDING_OPTIONAL_PURPOSES = env.list("RECORDING_OPTIONAL_PURPOSES", default=[])

# Throttle anonymous-visitor last_seen_at refreshes to reduce SQLite write
# lock contention when many requests reuse one visitor id.
AUDIT_VISITOR_LAST_SEEN_THROTTLE_SECONDS = env.int(
    "AUDIT_VISITOR_LAST_SEEN_THROTTLE_SECONDS", 60
)

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = env.bool("DEBUG", False)

# An unconfigured backend must not issue any phone credentials.
PHONE_CODE_DEMO_MODE = env.bool("PHONE_CODE_DEMO_MODE", False)
SMS_TRUSTED_PROXY_IPS = env.list("SMS_TRUSTED_PROXY_IPS", default=[])
SMS_ENABLED = env.bool("SMS_ENABLED", False)
SMS_SECRET_ID = env.str("SMS_SECRET_ID", "").strip()
SMS_SECRET_KEY = env.str("SMS_SECRET_KEY", "").strip()
SMS_APP_ID = env.str("SMS_APP_ID", "").strip()
SMS_SIGN_NAME = env.str("SMS_SIGN_NAME", "").strip()
SMS_TEMPLATE_ID = env.str("SMS_TEMPLATE_ID", "").strip()
SMS_DAY_LIMIT = env.int("SMS_DAY_LIMIT", 100)
SMS_PHONE_DAY_LIMIT = env.int("SMS_PHONE_DAY_LIMIT", 5)
SMS_IP_HOUR_LIMIT = env.int("SMS_IP_HOUR_LIMIT", 30)
SMS_DEVICE_HOUR_LIMIT = env.int("SMS_DEVICE_HOUR_LIMIT", 10)
PHONE_CODE_TTL_SECONDS = env.int("PHONE_CODE_TTL_SECONDS", 300)
PHONE_CODE_THROTTLE_SECONDS = env.int("PHONE_CODE_THROTTLE_SECONDS", 60)
if not (1 <= PHONE_CODE_TTL_SECONDS <= 600 and PHONE_CODE_THROTTLE_SECONDS >= 1):
    raise ImproperlyConfigured("Invalid phone verification lifetime or cooldown")
if PHONE_CODE_DEMO_MODE and SMS_ENABLED:
    raise ImproperlyConfigured("Disable phone demo mode before enabling SMS")

ALLOWED_HOSTS = ["*"]

# Public H5 profile lookup only. These origins do not grant API permissions.
BOX_PRODUCT_PROFILE_ORIGINS = env.json("BOX_PRODUCT_PROFILE_ORIGINS", default=None)

BOX_STATION_ROOTS = env.json("BOX_STATION_ROOTS", default={"pxm": "闽.莆仙"})
BOX_STATION_HOSTS = env.json(
    "BOX_STATION_HOSTS",
    default=(
        {}
        if ENVIRONMENT == "production"
        else {
            host: "pxm"
            for host in (
                "hinghwa.example.invalid",
                "www.hinghwa.example.invalid",
                "m.hinghwa.example.invalid",
                "pxm.example.invalid",
                "api.pxm.example.invalid",
                "api.pxm.test.example.invalid",
            )
        }
    ),
)
BOX_MINI_API_HOSTS = env.json(
    "BOX_MINI_API_HOSTS",
    default=(
        {}
        if ENVIRONMENT == "production"
        else {
            "mp-api.pxm.example.invalid": "pxm",
            "mp-api.pxm.test.example.invalid": "pxm",
        }
    ),
)

# Only the deployment's shared station registry can bind an XHS gateway.
BOX_XHS_API_HOSTS = {}
BOX_SHARED_HOSTS = bind_station_hosts(
    env.str("BOX_STATION_REGISTRY", ""),
    env.str("BOX_STATION_ENV", "production" if ENVIRONMENT == "production" else "test"),
    BOX_STATION_ROOTS,
    BOX_STATION_HOSTS,
    BOX_MINI_API_HOSTS,
    BOX_XHS_API_HOSTS,
)

# Application definition

INSTALLED_APPS = [
    "config.admin_theme.AdminThemeConfig",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "announcements",
    "user",
    "guantou",
    "audit",
    "siteconfig",
    "files",
    "lexicon",
    "heritage",
    "exams",
    "inbox",
    "themes",
    "productanalytics",
    "localtools",
    "corsheaders",
]

PRODUCT_EVENT_RETENTION_DAYS = env.int("PRODUCT_EVENT_RETENTION_DAYS", 90)
if not 1 <= PRODUCT_EVENT_RETENTION_DAYS <= 90:
    raise ImproperlyConfigured("PRODUCT_EVENT_RETENTION_DAYS must be between 1 and 90")

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "config.admin_theme.history_dialog",
    "utils.exceptions.middleware.ExceptionMiddleware",
    "siteconfig.stations.StationMiddleware",
    "audit.middleware.VisitorTrackingMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [os.path.join(BASE_DIR, "templates")],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Database
# https://docs.djangoproject.com/en/3.0/ref/settings/#databases

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": env.str("SQLITE_PATH", os.path.join(DEFAULT_DATA_DIR, "db.sqlite3")),
    }
}

# Password validation
# https://docs.djangoproject.com/en/3.0/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 6},
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

# Internationalization
# https://docs.djangoproject.com/en/3.0/topics/i18n/

LANGUAGE_CODE = "zh-hans"

TIME_ZONE = "Asia/Shanghai"

USE_I18N = True

USE_TZ = False

STATIC_URL = "/static/"
STATIC_ROOT = os.path.join(BASE_DIR, "staticfiles")
STATICFILES_DIRS = (
    [os.path.join(BASE_DIR, "static")]
    if os.path.isdir(os.path.join(BASE_DIR, "static"))
    else []
)

LOGIN_REDIRECT_URL = "/home/"
LOGIN_URL = "/login"
EMAIL_HOST = env.str("EMAIL_HOST", "DEFAULT_EMAIL_HOST")
EMAIL_HOST_USER = env.str("EMAIL_HOST_USER", "DEFAULT_EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = env.str("EMAIL_HOST_PASSWORD", "DEFAULT_EMAIL_HOST_PASSWORD")
EMAIL_PORT = env.int("EMAIL_PORT", 465)
EMAIL_USE_SSL = env.bool("EMAIL_USE_SSL", True)
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", False)
DEFAULT_FROM_EMAIL = env.str("DEFAULT_FROM_EMAIL", "DEFAULT_DEFAULT_FROM_EMAIL")
EMAIL_CODE_TTL_SECONDS = env.int("EMAIL_CODE_TTL_SECONDS", 600)
EMAIL_CODE_THROTTLE_SECONDS = env.int("EMAIL_CODE_THROTTLE_SECONDS", 60)
EMAIL_CODE_MAX_ATTEMPTS = env.int("EMAIL_CODE_MAX_ATTEMPTS", 5)
DEFAULT_AVATAR_URL = env.str(
    "DEFAULT_AVATAR_URL",
    "",
)
# EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# 媒体图片下载到media/下
MEDIA_URL = "/media/"
MEDIA_ROOT = env.str("MEDIA_ROOT", os.path.join(DEFAULT_DATA_DIR, "media"))
# Public origin used to build local file URLs when COS is not configured.
PUBLIC_BACKEND_URL = env.str("PUBLIC_BACKEND_URL", "http://localhost:8000")
BOX_ATLAS_ASSET_BASE_URL = env.str("BOX_ATLAS_ASSET_BASE_URL", "")
HINGHWA_PREVIEW_API_ORIGIN = env.str("HINGHWA_PREVIEW_API_ORIGIN", "")
HINGHWA_PREVIEW_WEB_ORIGIN = env.str("HINGHWA_PREVIEW_WEB_ORIGIN", "")
HINGHWA_PREVIEW_MINI_HOST = env.str("HINGHWA_PREVIEW_MINI_HOST", "")
HINGHWA_ORIGINAL_LOGIN_HOST = env.str("HINGHWA_ORIGINAL_LOGIN_HOST", "")
COS_PUBLIC_HOST = env.str("COS_PUBLIC_HOST", "")


# 跨域访问设置
CORS_ALLOW_ALL_ORIGINS = True

APPEND_SLASH = False

CORS_ALLOW_CREDENTIALS = True
CORS_ALLOWED_ORIGINS = (
    "http://127.0.0.1:*",
    "https://api.pxm.example.invalid:*",
    "https://pxm.example.invalid:*",
    "https://localhost:*",
)
CORS_ALLOW_METHODS = (
    "DELETE",
    "GET",
    "OPTIONS",
    "PATCH",
    "POST",
    "PUT",
    "VIEW",
)
CORS_ALLOW_HEADERS = (
    "XMLHttpRequest",
    "X_FILENAME",
    "accept-encoding",
    "authorization",
    "content-type",
    "dnt",
    "origin",
    "user-agent",
    "x-csrftoken",
    "x-requested-with",
    "x-visitor-id",
    "x-visitor-proof",
    "x-box-station",
    "x-box-platform",
    "Pragma",
)

CORS_EXPOSE_HEADERS = (
    "X-Request-ID",
    "X-Visitor-ID",
)

CSRF_TRUSTED_ORIGINS = [
    "http://127.0.0.1:*",
    "https://api.pxm.example.invalid",
    "https://api.pxm.test.example.invalid",
    "https://pxm.example.invalid:*",
    "https://localhost:*",
]

# Managed user uploads never share public/static COS credentials.
HINGHWA_MEDIA_PRIVATE_ROOT = env.str("HINGHWA_MEDIA_PRIVATE_ROOT", "")
HINGHWA_MANAGED_MEDIA_ENABLED = env.bool("HINGHWA_MANAGED_MEDIA_ENABLED", False)
HINGHWA_MEDIA_COS_BUCKET = env.str("HINGHWA_MEDIA_COS_BUCKET", "")
HINGHWA_MEDIA_COS_PREFIX = env.str("HINGHWA_MEDIA_COS_PREFIX", "managed-media")
HINGHWA_MEDIA_COS_REGION = env.str("HINGHWA_MEDIA_COS_REGION", "")
HINGHWA_MEDIA_COS_SECRET_ID = env.str("HINGHWA_MEDIA_COS_SECRET_ID", "")
HINGHWA_MEDIA_COS_SECRET_KEY = env.str("HINGHWA_MEDIA_COS_SECRET_KEY", "")
HINGHWA_MEDIA_USER_QUOTA_BYTES = env.int(
    "HINGHWA_MEDIA_USER_QUOTA_BYTES", 100 * 1024**2
)
HINGHWA_MEDIA_MAX_UPLOAD_BYTES = env.int("HINGHWA_MEDIA_MAX_UPLOAD_BYTES", 10 * 1024**2)

# parameter of Tencent cos
COS_SECRET_ID = env.str(
    "COS_SECRET_ID", "DEFAULT_COS_SECRET_ID"
)  # 替换为用户的 secretId
COS_SECRET_KEY = env.str(
    "COS_SECRET_KEY", "DEFAULT_COS_SECRET_KEY"
)  # 替换为用户的 secretKey
COS_BUCKET = env.str("COS_BUCKET", "DEFAULT_COS_BUCKET")  # BucketName-APPID
COS_REGION = env.str("COS_REGION", "DEFAULT_COS_REGION")

# parameter of wechat login
# 小程序 AppID and Secret
APP_ID = env.str("APP_ID", "DEFAULT_APP_ID")
APP_SECRET = env.str("APP_SECRET", env.str("APP_SECRECT", "DEFAULT_APP_SECRET"))
# Backward-compatible alias for old code paths and old local env files.
APP_SECRECT = APP_SECRET
WECHAT_BRIDGE_WEB_ENABLED = env.bool("WECHAT_BRIDGE_WEB_ENABLED", False)
HINGHWA_ORIGINAL_LOGIN = env.bool("HINGHWA_ORIGINAL_LOGIN", False)
if env.str("BOX_STATION_ENV", "") == "test" and HINGHWA_ORIGINAL_LOGIN:
    AUTHENTICATION_BACKENDS = ["user.preview_staff.PreviewBackend"]
WECHAT_BRIDGE_APP_ENABLED = env.bool("WECHAT_BRIDGE_APP_ENABLED", False)
WECHAT_BRIDGE_MINI_VERSION = env.str("WECHAT_BRIDGE_MINI_VERSION", "release")
if WECHAT_BRIDGE_MINI_VERSION not in ("release", "trial", "develop") or (
    WECHAT_BRIDGE_MINI_VERSION != "release" and env.str("BOX_STATION_ENV", "") != "test"
):
    raise ImproperlyConfigured(
        "Only a test station may open a trial or development mini program"
    )

# Web OAuth credentials are a different WeChat application identity. Never
# silently reuse mini-program credentials for web authorization.
WEB_APP_ID = env.str("WEB_APP_ID", "")
WEB_APP_SECRET = env.str("WEB_APP_SECRET", "")

# parameter of xiaohongshu mini-program login (optional; closed when unconfigured)
XHS_PHONE_ENABLED = env.bool("XHS_PHONE_ENABLED", False)
XHS_MINI_APP_ID = env.str("XHS_MINI_APP_ID", "")
XHS_MINI_APP_SECRET = env.str("XHS_MINI_APP_SECRET", "")


def xhs_auth_configured():
    from django.conf import settings as django_settings

    app_id = str(getattr(django_settings, "XHS_MINI_APP_ID", "") or "").strip()
    app_secret = str(getattr(django_settings, "XHS_MINI_APP_SECRET", "") or "").strip()
    return bool(
        app_id
        and not app_id.startswith("DEFAULT_")
        and app_secret
        and not app_secret.startswith("DEFAULT_")
    )


# parameter of jwt
JWT_KEY = env.str("JWT_KEY", "DEFAULT_JWT_KEY")


def _is_placeholder(value):
    return not str(value).strip() or str(value).startswith("DEFAULT_")


# Production rejects a placeholder EMAIL_HOST.
EMAIL_CODE_DEMO_MODE = env.bool(
    "EMAIL_CODE_DEMO_MODE",
    _is_placeholder(EMAIL_HOST),
)
WECHAT_BIND_DEMO_MODE = env.bool(
    "WECHAT_BIND_DEMO_MODE",
    _is_placeholder(APP_ID),
)


if EMAIL_USE_SSL and EMAIL_USE_TLS:
    raise ImproperlyConfigured("EMAIL_USE_SSL and EMAIL_USE_TLS cannot both be true")
if (
    min(
        EMAIL_CODE_TTL_SECONDS,
        EMAIL_CODE_THROTTLE_SECONDS,
        EMAIL_CODE_MAX_ATTEMPTS,
    )
    <= 0
):
    raise ImproperlyConfigured("Email verification limits must be positive")

if ENVIRONMENT == "production":
    required_secrets = {
        "SECRET_KEY": SECRET_KEY,
        "JWT_KEY": JWT_KEY,
        "EMAIL_HOST": EMAIL_HOST,
        "EMAIL_HOST_USER": EMAIL_HOST_USER,
        "EMAIL_HOST_PASSWORD": EMAIL_HOST_PASSWORD,
        "DEFAULT_FROM_EMAIL": DEFAULT_FROM_EMAIL,
        "APP_ID": APP_ID,
        "APP_SECRET": APP_SECRET,
    }
    if HINGHWA_MANAGED_MEDIA_ENABLED:
        if HINGHWA_MEDIA_PRIVATE_ROOT:
            if HINGHWA_MEDIA_COS_BUCKET or env.str("BOX_STATION_ENV", "") != "test":
                raise ImproperlyConfigured(
                    "Private volume requires an isolated test site and no managed COS bucket"
                )
        else:
            required_secrets.update(
                HINGHWA_MEDIA_COS_BUCKET=HINGHWA_MEDIA_COS_BUCKET,
                HINGHWA_MEDIA_COS_REGION=HINGHWA_MEDIA_COS_REGION,
                HINGHWA_MEDIA_COS_SECRET_ID=HINGHWA_MEDIA_COS_SECRET_ID,
                HINGHWA_MEDIA_COS_SECRET_KEY=HINGHWA_MEDIA_COS_SECRET_KEY,
            )
            if HINGHWA_MEDIA_COS_BUCKET and HINGHWA_MEDIA_COS_BUCKET == COS_BUCKET:
                raise ImproperlyConfigured(
                    "Managed uploads require a separate private bucket"
                )
    else:
        required_secrets.update(
            COS_SECRET_ID=COS_SECRET_ID,
            COS_SECRET_KEY=COS_SECRET_KEY,
            COS_BUCKET=COS_BUCKET,
            COS_REGION=COS_REGION,
        )
    missing = [
        name for name, value in required_secrets.items() if _is_placeholder(value)
    ]
    if missing:
        raise ImproperlyConfigured(
            "Missing production settings: " + ", ".join(sorted(missing))
        )

log_path = env.str("LOG_DIR", os.path.join(DEFAULT_DATA_DIR, "logs"))
os.makedirs(log_path, exist_ok=True)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {
            "format": "[%(asctime)s] [%(levelname)s] : "
            "[%(filename)s:%(lineno)d] [%(module)s:%(funcName)s] "
            "- %(message)s"
        },
        "simple": {"format": "%(levelname)s %(module)s %(lineno)d %(message)s"},
        "verbose": {
            "format": "%(levelname)s %(asctime)s %(module)s %(lineno)d %(message)s"
        },
    },
    "filters": {"require_debug_true": {"()": "django.utils.log.RequireDebugTrue"}},
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "level": "DEBUG",
            "formatter": "simple",
            "filters": ["require_debug_true"],
        },
        # 默认记录所有日志
        "default": {
            "level": "INFO",
            "class": "logging.handlers.RotatingFileHandler",
            "filename": os.path.join(
                log_path, "all-{}.log".format(time.strftime("%Y-%m-%d"))
            ),
            "maxBytes": 1024 * 1024 * 5,  # 文件大小
            "backupCount": 5,  # 备份数
            "formatter": "standard",  # 输出格式
            "encoding": "utf-8",  # 设置默认编码，否则打印出来汉字乱码
        },
        # 输出错误日志
        "error": {
            "level": "ERROR",
            "class": "logging.handlers.RotatingFileHandler",
            "filename": os.path.join(
                log_path, "error-{}.log".format(time.strftime("%Y-%m-%d"))
            ),
            "maxBytes": 1024 * 1024 * 5,  # 文件大小
            "backupCount": 5,  # 备份数
            "formatter": "standard",  # 输出格式
            "encoding": "utf-8",  # 设置默认编码
        },
        # 输出info日志
        "info": {
            "level": "INFO",
            "class": "logging.handlers.RotatingFileHandler",
            "filename": os.path.join(
                log_path, "info-{}.log".format(time.strftime("%Y-%m-%d"))
            ),
            "maxBytes": 1024 * 1024 * 5,
            "backupCount": 5,
            "formatter": "standard",
            "encoding": "utf-8",  # 设置默认编码
        },
    },
    # 配置日志处理器
    "loggers": {
        "django": {
            "handlers": ["default", "console"],
            "level": "INFO",  # 日志器接收的最低日志级别
            "propagate": True,
        },
        # log 调用时需要当作参数传入
        "log": {
            "handlers": ["error", "info", "console", "default"],
            "level": "INFO",
            "propagate": True,
        },
    },
}
DATA_UPLOAD_MAX_NUMBER_FIELDS = 10240

REST_FRAMEWORK = {
    "EXCEPTION_HANDLER": "utils.exceptions.handler.drf_exception_handler",
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "guantou.authentication.BearerTokenAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticatedOrReadOnly",
    ],
    "DEFAULT_PAGINATION_CLASS": "guantou.pagination.ApiPageNumberPagination",
    "PAGE_SIZE": 15,
}

# 保存的拼音语料.mp3
# 分为submit和combine两个文件夹
SAVED_PINYIN = os.path.join(BASE_DIR, "material", "audio")
TIME_ZONE = "Asia/Shanghai"
USE_TZ = True
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "default_cache_table",
    },
}
# The shared file cache lives on a private, size-bounded ephemeral volume,
# separate from all user uploads and static files. One pod may run many workers.
RECORDING_LOCATION_KEY = env.str("RECORDING_LOCATION_KEY", "")
CITY_TTS_INTERNAL_URL = env.str("CITY_TTS_INTERNAL_URL", "")
CITY_TTS_SHARED_KEY = env.str("CITY_TTS_SHARED_KEY", "")
CITY_TTS_CACHE_DIR = env.str("CITY_TTS_CACHE_DIR", "")
CACHES["city_speech"] = {
    "BACKEND": (
        "django.core.cache.backends.filebased.FileBasedCache"
        if CITY_TTS_CACHE_DIR
        else "django.core.cache.backends.locmem.LocMemCache"
    ),
    "LOCATION": CITY_TTS_CACHE_DIR or "city-speech-previews",
    "OPTIONS": {"MAX_ENTRIES": 240},
}
SIMPLEUI_LOGO = ""
SIMPLEUI_HOME_INFO = False
SIMPLEUI_HOME_ACTION = False
SIMPLEUI_ANALYSIS = False
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
