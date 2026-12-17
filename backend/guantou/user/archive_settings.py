"""Explicit source configuration for optional archival migrations."""

import os
import re


def archive_source_ids():
    book = int(os.environ.get("HINGHWA_ARCHIVE_BOOK_SOURCE_ID", "0"))
    anonymous = int(os.environ.get("HINGHWA_ARCHIVE_ANONYMOUS_SOURCE_ID", "0"))
    if not (book > 0 and anonymous > 0 and book != anonymous):
        raise ValueError("请配置不同的机构与匿名档案源编号")
    return book, anonymous


def personal_archive_id(source_id):
    """A missing role mapping must never give a system account login access."""
    try:
        system_ids = archive_source_ids()
    except ValueError:
        return False
    return str(source_id) not in {str(pk) for pk in system_ids}


def archive_media_host(*, alias=False):
    """Only a bare DNS name can serve as the archive's HTTPS origin."""
    key = "HINGHWA_ARCHIVE_MEDIA_ALIAS" if alias else "HINGHWA_ARCHIVE_MEDIA_HOST"
    default = "archive-cos.example.invalid" if alias else "cos.example.invalid"
    host = os.getenv(key, "").strip().lower() or default
    labels = host.split(".")
    if (
        len(host) > 253
        or len(labels) < 2
        or any(
            not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
            for label in labels
        )
    ):
        raise ValueError(f"{key} 必须是无协议、端口和路径的主机名")
    return host
