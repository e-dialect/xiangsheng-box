"""Explicit source configuration for optional archival migrations."""

import os


def archive_source_ids():
    book = int(os.environ.get("HINGHWA_ARCHIVE_BOOK_SOURCE_ID", "0"))
    anonymous = int(os.environ.get("HINGHWA_ARCHIVE_ANONYMOUS_SOURCE_ID", "0"))
    if not (book > 0 and anonymous > 0 and book != anonymous):
        raise ValueError("请配置不同的机构与匿名档案源编号")
    return book, anonymous
