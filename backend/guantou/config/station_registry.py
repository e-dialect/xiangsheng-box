"""Load optional server bindings from the same public catalog as the exporter."""

import json
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

from .product_origins import PROFILE_KEY, exact_host


def bind_station_hosts(path, environment, roots, web_hosts, mini_hosts, xhs_hosts=None):
    """Do not use client-provided region codes as server authorization input."""
    if xhs_hosts is None:
        xhs_hosts = {}
    if not isinstance(roots, dict):
        raise ImproperlyConfigured("请使用站点与方言根的对应表")
    for mapping in (web_hosts, mini_hosts, xhs_hosts):
        if not isinstance(mapping, dict) or any(
            not exact_host(name)
            or not isinstance(key, str)
            or not PROFILE_KEY.fullmatch(key)
            for name, key in mapping.items()
        ):
            raise ImproperlyConfigured("站点绑定需要精确主机名和有效的站点标识")

    def check_hosts():
        if set(web_hosts).intersection(mini_hosts):
            raise ImproperlyConfigured("网页和微信专用 API 的主机名冲突")
        if set(xhs_hosts) & (set(web_hosts) | set(mini_hosts)):
            raise ImproperlyConfigured("小红书专用 API 需要独立主机名")

    check_hosts()
    if not path:
        return ()
    if environment not in ("test", "production"):
        raise ImproperlyConfigured("地区清单环境只支持 test 或 production")
    try:
        catalog = json.loads(Path(path).read_text(encoding="utf-8"))
    except (ValueError, OSError) as exc:
        raise ImproperlyConfigured("无法读取地区清单") from exc
    if not isinstance(catalog, dict) or not catalog:
        raise ImproperlyConfigured("地区清单必须是非空的地区配置对象")

    def register(mapping, name, value):
        if name in mapping and mapping[name] != value:
            raise ImproperlyConfigured(f"地区或主机配置冲突 {name}")
        mapping[name] = value

    def hostname(record, field):
        mapping = record.get(field)
        raw = mapping.get(environment) if isinstance(mapping, dict) else None
        try:
            url = urlsplit(raw if isinstance(raw, str) else "")
            if (
                url.scheme != "https"
                or not exact_host(url.hostname)
                or url.port not in (None, 443)
                or raw != raw.strip()
                or any(ch.isspace() for ch in raw)
                or url.username is not None
                or url.password is not None
                or url.query
                or url.fragment
            ):
                raise ValueError
            return url.hostname
        except ValueError as exc:
            raise ImproperlyConfigured(f"请核对地区清单 {field} 的 HTTPS 域名") from exc

    shared = set()
    for key, record in catalog.items():
        if not PROFILE_KEY.fullmatch(key) or not isinstance(record, dict):
            raise ImproperlyConfigured("地区清单有无效标识或格式")
        xhs = record.get("xhs_api", {})
        if not isinstance(xhs, dict):
            raise ImproperlyConfigured("小红书专用 API 需要按环境配置")
        if environment in xhs:
            name = hostname(record, "xhs_api")
            if xhs[environment] not in (f"https://{name}", f"https://{name}/"):
                raise ImproperlyConfigured("小红书专用 API 需要精确的 HTTPS 域名")
            register(xhs_hosts, name, key)
        code = record.get("dialect")
        if key == "box" and code == "":
            # Shared gateways accept registered origins without pinning one region.
            for field in ("api", "h5"):
                if field in record:
                    shared.add(hostname(record, field))
            continue
        if not isinstance(code, str) or not all(
            part.strip() == part and part for part in code.split(".")
        ):
            raise ImproperlyConfigured(f"地区 {key} 缺少有效的方言限定码")
        register(roots, key, code)
        web = hostname(record, "api")
        register(web_hosts, web, key)
        register(web_hosts, hostname(record, "h5"), key)
        if record.get("separate_mini_api") or record.get("mini_api"):
            mini = hostname(record, "mini_api")
            if mini != web:
                register(mini_hosts, mini, key)
            elif record.get("separate_mini_api"):
                raise ImproperlyConfigured(f"地区 {key} 需要独立的小程序 API 域名")
    check_hosts()
    if shared & (set(web_hosts) | set(mini_hosts) | set(xhs_hosts)):
        raise ImproperlyConfigured("综合站和地区站的主机名冲突")
    return tuple(sorted(shared))
