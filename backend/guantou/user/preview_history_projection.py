"""Owner history for a PXM rehearsal. Standard library only on the source host.

Run project() inside a read-only snapshot, pipe the resulting bytes to the
management command. Do not include login secrets, media paths or delivery data.
"""

from collections import Counter
from datetime import date, datetime
from html.parser import HTMLParser
import hashlib
import json
import re

from user.archive_settings import archive_media_host, archive_source_ids

FORMAT = "hinghwa-preview-history-v1"
MAX_BYTES = 8 * 1024 * 1024
_ID = "id"
_NUMBER = "number"
_TIME = "time"
_FLAG = "flag"
FIELDS = {
    "profiles": dict(
        id=_ID,
        joined=_TIME,
        birthday="birthday",
        county=64,
        town=64,
        now=_NUMBER,
        total=_NUMBER,
        mail="mail",
        phone="phone",
        archive_avatar="archive_avatar",
    ),
    "points": dict(id="receipt", owner=_ID, date=_TIME, amount=_NUMBER, reason=500),
    "likes": dict(id=_ID, owner=_ID, article=_ID, visible=_FLAG),
    "comments": dict(
        id=_ID,
        owner=_ID,
        article=_ID,
        visible=_FLAG,
        date=_TIME,
        text=10000,
        checksum="hash",
    ),
    "comment_likes": dict(id=_ID, owner=_ID, comment=_ID, visible=_FLAG),
    "corrections": dict(
        id=_ID, owner=_ID, word="optional", writing=160, body=20000, reason=4000
    ),
    "messages": dict(
        id=_ID, owner=_ID, sender=_ID, date=_TIME, unread=_FLAG, title=200, text=5000
    ),
    "private": dict(
        id=_ID,
        owner=_ID,
        kind="kind",
        date="when",
        title=300,
        text=100000,
        views=_NUMBER,
    ),
}
HELD = ("recording", "word", "article", "file")
AVATAR_ALIAS = f"https://{archive_media_host(alias=True)}/"
AVATAR_HOST = f"https://{archive_media_host()}/"
AVATAR_PATH = re.compile(
    r"files/(?:image/[0-9]+|download)/[0-9]{4}/[0-9]{2}/[0-9]{2}/"
    r"[a-zA-Z0-9_-][a-zA-Z0-9_.-]*\.(?:jpg|jpeg|png|gif|webp)",
    re.I,
)


def archive_avatar(value):
    """Canonical URL for matching a verified asset, never an access grant."""
    if not isinstance(value, str):
        return ""
    if value.startswith(AVATAR_ALIAS + "files/image/"):
        value = AVATAR_HOST + value[len(AVATAR_ALIAS) :]
    elif not value.startswith(AVATAR_HOST):
        return ""
    return value if valid_avatar(value) else ""


def valid_avatar(value):
    return (
        len(value) <= 200
        and value.startswith(AVATAR_HOST)
        and AVATAR_PATH.fullmatch(value[len(AVATAR_HOST) :])
    )


def supplemental_avatar(value, approved):
    # Canonical /files/image/<id>/ paths already travel with the identity.
    # A repeated digest (such as a shared default avatar) must not add them
    # a second time and change the fingerprint of a previously imported row.
    if isinstance(value, str) and value.startswith(AVATAR_HOST + "files/image/"):
        return ""
    url = archive_avatar(value)
    return url if url and hashlib.sha256(url.encode()).hexdigest() in approved else ""


class _Paragraphs(HTMLParser):
    """Copy text only. HTML attributes can contain private attachment URLs."""

    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.hidden = True
        elif tag == "br":
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = False
        elif tag in ("p", "div", "li", "h1", "h2", "h3"):
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def readable(value):
    parser = _Paragraphs()
    parser.feed(value)
    parser.close()
    text = "".join(parser.parts).strip()
    return re.sub(r"(?i)(?:(?:https?:)?//|/files/|data:)[^\s<>]+", "〔链接〕", text)


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("重复字段")
    return result


def _valid(rule, value):
    if isinstance(rule, int):
        return isinstance(value, str) and len(value) <= rule and "\0" not in value
    if rule in ("optional", "when", "birthday") and value is None:
        return True
    if rule in (_ID, "optional"):
        return type(value) is int and 0 < value < 2**63
    if rule == _NUMBER:
        return type(value) is int and abs(value) < 2**31
    if rule == _FLAG:
        return type(value) is int and value in (0, 1)
    if not isinstance(value, str):
        return False
    if rule == "kind":
        return value in HELD
    if rule == "hash":
        return re.fullmatch(r"[0-9a-f]{64}", value)
    if rule == "receipt":
        return re.fullmatch(r"[A-Za-z]{2}[0-9]{6}", value)
    if rule == "mail":
        return not value or re.fullmatch(r"[\w.]\*\*\*@\*\*\*", value)
    if rule == "phone":
        return not value or re.fullmatch(r"\*\*\*\*[0-9]{4}", value)
    if rule == "archive_avatar":
        return not value or valid_avatar(value)
    if rule == "birthday":
        return date.fromisoformat(value).isoformat() == value
    if rule in (_TIME, "when"):
        return 18 < len(value) <= 40 and datetime.fromisoformat(value) is not None
    return False


def parse(raw):
    book, _ = archive_source_ids()
    if len(raw) > MAX_BYTES:
        raise ValueError("历史投影超出限制")
    try:
        data = json.loads(raw, object_pairs_hook=_unique)
        if (
            not isinstance(data, dict)
            or data.keys() != set(FIELDS) | {"format", "app"}
            or data["format"] != FORMAT
            or not re.fullmatch(r"wx[0-9a-f]{16}", data["app"])
        ):
            raise ValueError
        owners = {book}
        for name, fields in FIELDS.items():
            if not isinstance(data[name], list):
                raise ValueError
            keys = set()
            for row in data[name]:
                if not isinstance(row, dict) or row.keys() != fields.keys():
                    raise ValueError
                if not all(_valid(r, row[k]) for k, r in fields.items()):
                    raise ValueError
                identity = (row.get("kind"), row["id"])
                if identity in keys:
                    raise ValueError
                keys.add(identity)
                if name == "profiles":
                    if row["id"] == book:
                        raise ValueError
                    owners.add(row["id"])
                if any(row.get(k, book) not in owners for k in ("owner", "sender")):
                    raise ValueError
                if name == "comments" and row["visible"] and row["text"]:
                    raise ValueError
                if name in ("points", "private") and row["owner"] == book:
                    raise ValueError
        if len(owners) == 1:
            raise ValueError
        for name, key in (("likes", "article"), ("comment_likes", "comment")):
            if len({(r[key], r["owner"]) for r in data[name]}) != len(data[name]):
                raise ValueError
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise ValueError("个人历史投影格式或关联无效") from None
    balances, earned = Counter(), Counter()
    for event in data["points"]:
        balances[event["owner"]] += event["amount"]
        earned[event["owner"]] += max(0, event["amount"])
    if any(
        r["now"] != balances[r["id"]] or r["total"] != earned[r["id"]]
        for r in data["profiles"]
    ):
        raise ValueError("个人积分与流水不符，未执行迁移")
    return data


def project(db, app, approved_avatar_sha256=()):
    if not db.in_transaction or db.execute("PRAGMA query_only").fetchone() != (1,):
        raise ValueError("必须在只读一致性事务中运行")
    book, _ = archive_source_ids()
    data = {"format": FORMAT, "app": app, **{k: [] for k in FIELDS}}

    def collect(name, sql, arguments=()):
        fields = FIELDS[name]
        for values in db.execute(sql + " ORDER BY 1", arguments):
            if len(values) != len(fields):
                raise ValueError("投影字段数不匹配")
            data[name].append(dict(zip(fields, values)))

    collect(
        "profiles",
        """
        SELECT u.id, u.date_joined, NULLIF(i.birthday, '1970-01-01'),
               trim(i.county), trim(i.town), i.points_now, i.points_sum,
               CASE WHEN u.email LIKE '_%@_%' AND substr(u.email,1,1) GLOB '[a-zA-Z0-9]'
                    THEN substr(u.email,1,1) || '***@***' ELSE '' END,
               CASE WHEN length(i.telephone)=11 AND i.telephone NOT GLOB '*[^0-9]*'
                    THEN '****' || substr(i.telephone,-4) ELSE '' END, i.avatar
        FROM auth_user u JOIN user_userinfo i ON u.id=i.user_id
        WHERE u.id<>? AND u.is_active=1""",
        (book,),
    )
    for row in data["profiles"]:
        row["archive_avatar"] = supplemental_avatar(
            row["archive_avatar"], approved_avatar_sha256
        )
    collect(
        "points",
        """
        SELECT id,user_id,timestamp,CASE WHEN action='earn' THEN points
               WHEN action IN ('spend','consume','exchange','cost','redeem') THEN -abs(points) END,
               reason FROM rewards_transaction WHERE user_id<>?""",
        (book,),
    )
    collect(
        "likes",
        """
        SELECT l.id,l.user_id,l.article_id,a.visibility FROM article_article_like_users l
        JOIN article_article a ON l.article_id=a.id""",
    )
    collect(
        "comments",
        """
        SELECT c.id,c.user_id,c.article_id,a.visibility,c.time,c.content,''
        FROM article_comment c JOIN article_article a ON c.article_id=a.id""",
    )
    for row in data["comments"]:
        row["checksum"] = hashlib.sha256(row["text"].encode()).hexdigest()
        row["text"] = "" if row["visible"] else readable(row["text"])
    collect(
        "comment_likes",
        """
        SELECT l.id,l.user_id,l.comment_id,a.visibility FROM article_comment_like_users l
        JOIN article_comment c ON c.id=l.comment_id JOIN article_article a ON c.article_id=a.id""",
    )
    for item in db.execute(
        """
        SELECT id,contributor_id,word_id,content_word,reason,definition,annotation,
               mandarin,standard_ipa,standard_pinyin,tags FROM word_application ORDER BY id"""
    ):
        key, owner, word, writing, reason, *fields = item
        body = "\n".join(value for value in fields if value)
        data["corrections"].append(
            dict(
                id=key,
                owner=owner,
                word=word,
                writing=writing or "",
                reason=readable(reason or ""),
                body=readable(body),
            )
        )
    collect(
        "messages",
        """
        SELECT n.id,n.recipient_id,CAST(n.actor_object_id AS INTEGER),n.timestamp,n.unread,
               n.verb,coalesce(n.description,'') FROM notifications_notification n
        JOIN django_content_type t ON n.actor_content_type_id=t.id
        WHERE n.deleted=0 AND t.app_label='auth' AND t.model='user'
              AND NOT (n.recipient_id=? AND n.actor_object_id=?)""",
        (book, str(book)),
    )
    for row in data["messages"]:
        row["title"] = readable(row["title"])
        row["text"] = readable(row["text"])
    # Only an owner's own material or a generic receipt for a held upload.
    # Never export paths, media URLs, third-party hidden titles or review links.
    collect(
        "private",
        """
        SELECT p.id,p.contributor_id,'recording',p.upload_time,
               CASE WHEN w.visibility=1 THEN w.word ELSE '录音' END,
               trim(coalesce(p.pinyin,'') || ' ' || coalesce(p.ipa,'')),0
        FROM word_pronunciation p JOIN word_word w ON p.word_id=w.id
        WHERE (p.visibility<>1 OR w.visibility<>1) AND p.contributor_id<>?""",
        (book,),
    )
    collect(
        "private",
        """
        SELECT id,contributor_id,'word',NULL,word,coalesce(definition,''),0
        FROM word_word WHERE visibility<>1 AND contributor_id<>?""",
        (book,),
    )
    collect(
        "private",
        """
        SELECT id,author_id,'article',update_time,title,content,max(views,0)
        FROM article_article WHERE visibility<>1 AND author_id<>?""",
        (book,),
    )
    collect(
        "private",
        """
        SELECT id,owner_id,'file',NULL,'上传图片','',0
        FROM website_file WHERE owner_id IS NOT NULL AND owner_id<>?""",
        (book,),
    )
    # Some early audio records stored midnight as 0:0:0. The old upload
    # table only recorded a time of day, so never invent a calendar date.
    for row in data["private"]:
        row["title"] = readable(row["title"])
        row["text"] = readable(row["text"])
        if row["date"]:
            row["date"] = row["date"].replace(" 0:0:0.", " 00:00:00.")
    raw = json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    parse(raw)
    return raw
