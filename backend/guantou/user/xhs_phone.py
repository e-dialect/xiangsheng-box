"""XHS phone consent is separate from OpenID login and platform binding."""

import base64
import json
import secrets
from datetime import timedelta

from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad
from django.conf import settings
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.views.decorators.debug import sensitive_variables

from config.settings import xhs_auth_configured
from siteconfig.capabilities import resolved_remote_capabilities
from siteconfig.models import SiteSettings
from utils.exceptions.types.not_found import NotFoundException

from .models import XhsPhoneGrant
from .verification import PHONE_PATTERN
from .view.xhs import XhsOpenId


def scope(request):
    host = request.get_host().lower().split(":")[0].rstrip(".")
    if (
        not settings.XHS_PHONE_ENABLED
        or not xhs_auth_configured()
        or settings.SECRET_KEY in ("DEFAULT_SECRET_KEY", "dev-secret-key")
        or host not in settings.BOX_XHS_API_HOSTS
        or not resolved_remote_capabilities(
            SiteSettings.get_solo().remote_capabilities
        )["xhs_auth"]
    ):
        return None
    return (settings.XHS_MINI_APP_ID.strip(), host, settings.BOX_XHS_API_HOSTS[host])


def _digest(purpose, *values):
    return salted_hmac(
        "xhs-phone-v1:" + purpose, json.dumps(values), algorithm="sha256"
    ).hexdigest()


def _unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


@sensitive_variables()
def verify(body, context):
    """Exchange the pre-consent code once. Do not log provider data or failures."""
    if set(body) != {"code", "encryptedData", "iv"}:
        return None
    code, data, iv = body["code"], body["encryptedData"], body["iv"]
    if not all(
        isinstance(v, str) and 0 < len(v) <= limit
        for v, limit in [(code, 512), (data, 4096), (iv, 24)]
    ):
        return None
    if not code.isascii() or not code.isprintable() or code != code.strip():
        return None
    try:
        ciphertext = base64.b64decode(data, validate=True)
        vector = base64.b64decode(iv, validate=True)
        if len(vector) != 16 or not ciphertext or len(ciphertext) % 16:
            return None
        session = XhsOpenId(code)
        session.get_openid()
        key = base64.b64decode(session.get_session_key(), validate=True)
        # The official Java example uses the complete decoded key, no resizing.
        if len(key) not in (16, 24):
            return None
        plaintext = unpad(AES.new(key, AES.MODE_CBC, iv=vector).decrypt(ciphertext), 16)
        info = json.loads(plaintext.decode("utf-8"), object_pairs_hook=_unique_keys)
        if not isinstance(info, dict) or set(info) != {
            "watermark",
            "countryCode",
            "purePhoneNumber",
            "phoneNumber",
        }:
            return None
        watermark = info["watermark"]
        if not isinstance(watermark, dict) or watermark.get("appId") != context[0]:
            return None
        timestamp = watermark.get("timestamp")
        if type(timestamp) is not int or timestamp <= 0:
            return None
        # Local freshness policy, independent of the provider's session lifetime.
        if timestamp >= 10**12:
            timestamp //= 1000
        if not -30 <= int(timezone.now().timestamp()) - timestamp <= 180:
            return None
        phone = info["purePhoneNumber"]
        if (
            info["countryCode"] != "86"
            or not isinstance(phone, str)
            or not PHONE_PATTERN.fullmatch(phone)
            or info["phoneNumber"] != phone
        ):
            return None
        return (
            phone,
            _digest("code", context[0], code),
            _digest("payload", context[0], ciphertext.hex()),
        )
    except (ValueError, TypeError, NotFoundException, RecursionError):
        return None


@sensitive_variables()
def issue(proof, context):
    phone, code_digest, payload_digest = proof
    now = timezone.now()
    ticket = secrets.token_urlsafe(32)
    # Unique inserts reject replays across workers and gateways. Keep the row
    # beyond the entire watermark and provider code validity window.
    grant = XhsPhoneGrant.objects.create(
        payload_digest=payload_digest,
        code_digest=code_digest,
        decision_digest=_digest("decision", context, phone, ticket),
        expires_at=now + timedelta(minutes=3),
    )
    XhsPhoneGrant.objects.filter(expires_at__lt=now - timedelta(minutes=5)).delete()
    return grant, ticket


@sensitive_variables()
def claim(phone, ticket, context):
    rows = XhsPhoneGrant.objects.filter(
        decision_digest=_digest("decision", context, phone, ticket)
    )
    if not rows.filter(expires_at__gt=timezone.now(), used=False).update(used=True):
        return None
    return rows.get().decision_snapshot
