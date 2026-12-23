"""Compare fixed SQLite backups and project public material for an isolated beta.

Never point this at a live DB or at the application DB. Take the source backup
with the SQLite online backup API. This tool opens inputs in read-only mode.
"""

import argparse
import hashlib
import json
import os
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from pathlib import Path
from urllib.parse import urlsplit

# The counters below are usage data rather than vocabulary changes. Keep their
# exact differences visible, and report all other changed columns by name.
LEXICAL_TABLES = (
    "word_word",
    "word_character",
    "word_word_related_words",
    "word_word_related_articles",
    "website_dailyexpression",
    "word_list",
    "word_listship",
    "word_application",
    "word_application_related_articles",
    "word_application_related_words",
)
RECORDINGS = "word_pronunciation"


@contextmanager
def readonly(path, *, frozen=False):
    path = Path(path).resolve(strict=True)
    suffixes = ("-wal", "-journal", "-shm") if frozen else ("-wal", "-journal")
    if any(os.path.lexists(str(path) + suffix) for suffix in suffixes):
        raise ValueError("请用 SQLite Backup API 生成独立的一致性备份")
    # SQLite may create WAL sidecars even with mode=ro. Only a closed, frozen
    # standalone copy can be inspected without locking or looking for journals.
    query = "?mode=ro&immutable=1" if frozen else "?mode=ro"
    with closing(sqlite3.connect(path.as_uri() + query, uri=True)) as conn:
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA trusted_schema=OFF")
        conn.execute("BEGIN")
        if conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("SQLite 完整性校验失败")
        if conn.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("SQLite 存在悬空外键")
        yield conn


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def rows(db, table):
    cur = db.execute(f'SELECT * FROM "{table}" ORDER BY id')
    keys = tuple(item[0] for item in cur.description)
    result = {}
    for item in cur:
        pk = item[keys.index("id")]
        if pk in result or pk is None:
            raise ValueError(f"{table} 的旧编号为空或重复")
        result[pk] = dict(zip(keys, item))
    return keys, result


def compare(old_path, new_path):
    tables = {}
    with readonly(old_path) as old, readonly(new_path) as new:
        for table in (*LEXICAL_TABLES, RECORDINGS):
            left, a = rows(old, table)
            right, b = rows(new, table)
            if set(left) != set(right):
                raise ValueError(f"{table} 字段发生变化，请核对字段映射")
            added, removed = b.keys() - a.keys(), a.keys() - b.keys()
            changed = Counter()
            content_updates = 0
            for pk in a.keys() & b.keys():
                diff = {key for key in left if a[pk][key] != b[pk][key]}
                changed.update(diff)
                content_updates += int(bool(diff - {"views"}))
            report = {
                "before": len(a),
                "after": len(b),
                "added": len(added),
                "removed": len(removed),
                "changed_fields": dict(sorted(changed.items())),
                "updated_excluding_views": content_updates,
            }
            if "visibility" in left:
                report.update(
                    public_before=sum(r["visibility"] == 1 for r in a.values()),
                    public_after=sum(r["visibility"] == 1 for r in b.values()),
                    added_public=sum(b[k]["visibility"] == 1 for k in added),
                    removed_public=sum(a[k]["visibility"] == 1 for k in removed),
                )
            tables[table] = report
    return {
        "baseline_sha256": digest(old_path),
        "snapshot_sha256": digest(new_path),
        "lexical_content_stable": not any(
            tables[t][metric]
            for t in LEXICAL_TABLES
            for metric in ("added", "removed", "updated_excluding_views")
        ),
        "tables": tables,
    }


# Select into a fresh file. This is intentionally NOT a copy with rows deleted.
# No user rows, profiles, credentials, moderation notes or file inventories from
# production ever enter the projection, including SQLite free pages.
PUBLIC_TABLES = {
    "word_word": """
        SELECT id, word, definition, annotation, mandarin, standard_ipa,
               standard_pinyin, views, visibility,
               CASE WHEN contributor_id=source_institution_id() AND EXISTS (
                    SELECT 1 FROM src.auth_user WHERE id=source_institution_id() AND username=source_institution_name()
               ) THEN source_institution_id() ELSE anonymous_id() END AS contributor_id, tags
          FROM src.word_word WHERE visibility = 1""",
    # Only the site's own legacy collection. The target importer keeps it
    # unpublished until reviewed, even though all linked entries are public.
    "word_list": """
        SELECT id,name,description,createTime,updateTime,source_institution_id() AS author_id
          FROM src.word_list WHERE author_id=source_institution_id() AND EXISTS (
                  SELECT 1 FROM src.auth_user WHERE id=source_institution_id() AND username=source_institution_name()
          )""",
    "word_listship": """
        SELECT id,li_id,word_id FROM src.word_listship
        WHERE li_id IN (SELECT id FROM main.word_list)
          AND word_id IN (SELECT id FROM main.word_word)""",
    "word_pronunciation": """
        SELECT id, source, ipa, pinyin, county, town, visibility, views,
               anonymous_id() AS contributor_id, word_id, NULL AS verifier_id, upload_time
        FROM src.word_pronunciation
        WHERE visibility = 1 AND word_id IN (SELECT id FROM main.word_word)
              AND approved_audio(source) = 1""",
    "word_word_related_words": """
        SELECT id, from_word_id, to_word_id FROM src.word_word_related_words
        WHERE from_word_id IN (SELECT id FROM main.word_word)
          AND to_word_id IN (SELECT id FROM main.word_word)""",
    "word_character": """
        SELECT id, shengmu, ipa, pinyin, yunmu, shengdiao, character, county,
               town, traditional, type FROM src.word_character""",
    "website_dailyexpression": """
        SELECT id, english, mandarin, character, pinyin FROM src.website_dailyexpression""",
    "article_article": """
        SELECT id, views, publish_time, update_time, title, content, cover,
               anonymous_id() AS author_id, visibility, description
        FROM src.article_article WHERE visibility=1""",
    "article_comment": """
        SELECT id,content,time,article_id,anonymous_id() AS user_id,parent_id
        FROM src.article_comment WHERE article_id IN (SELECT id FROM main.article_article)""",
    "word_word_related_articles": """
        SELECT id,word_id,article_id FROM src.word_word_related_articles
        WHERE word_id IN (SELECT id FROM main.word_word)
          AND article_id IN (SELECT id FROM main.article_article)""",
    "quiz_quiz": """
        SELECT id,question,options,answer,explanation,visibility,anonymous_id() AS author_id,
               voice_source,type FROM src.quiz_quiz WHERE visibility=1""",
}


def approved_audio(raw):
    try:
        url = urlsplit(raw)
        return int(
            url.scheme == "https"
            and url.netloc == os.getenv("BOX_AUDIO_HOST", "") and bool(url.netloc)
            and bool(url.path.strip("/"))
            and not (url.query or url.fragment)
        )
    except (ValueError, AttributeError, TypeError):
        return 0


def project_public(source, output):
    institution_id = int(os.environ["HINGHWA_ARCHIVE_BOOK_SOURCE_ID"])
    anonymous_id = int(os.environ["HINGHWA_ARCHIVE_ANONYMOUS_SOURCE_ID"])
    institution_name = os.environ["BOX_SOURCE_INSTITUTION_NAME"]
    if min(institution_id, anonymous_id) <= 0 or institution_id == anonymous_id or not institution_name or not os.getenv("BOX_AUDIO_HOST"):
        raise ValueError("Provide the authorized institution ID, name and audio hostname")
    source, output = Path(source).resolve(strict=True), Path(output).absolute()
    with readonly(source):
        pass
    fd = os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    try:
        with closing(sqlite3.connect(output.as_uri(), uri=True)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("ATTACH DATABASE ? AS src", (source.as_uri() + "?mode=ro",))
            db.create_function("approved_audio", 1, approved_audio)
            db.create_function("source_institution_id", 0, lambda: institution_id)
            db.create_function("anonymous_id", 0, lambda: anonymous_id)
            db.create_function("source_institution_name", 0, lambda: institution_name)
            db.execute("BEGIN")
            db.execute("""CREATE TABLE auth_user AS
                SELECT anonymous_id() id, '' password, NULL last_login,0 is_superuser,'archive-placeholder' username,
                       '' email,0 is_staff,0 is_active,'2000-01-01 00:00:00' date_joined
                UNION ALL SELECT source_institution_id(),'',NULL,0,'source-institution','',0,0,'2000-01-01 00:00:00'""")
            db.execute("""CREATE TABLE user_userinfo AS
                SELECT id user_id, '' wechat, '' qq,
                       CASE id WHEN anonymous_id() THEN 'Archive placeholder' ELSE 'Source institution' END nickname,
                       NULL birthday, '' telephone, '' avatar, '' county, '' town,
                       0 points_now,0 points_sum FROM auth_user""")
            counts = {}
            for table, query in PUBLIC_TABLES.items():
                db.execute(f'CREATE TABLE main."{table}" AS {query} ORDER BY id')
                db.execute(f'CREATE UNIQUE INDEX "by_id_{table}" ON "{table}"(id)')
                counts[table] = db.execute(
                    f'SELECT COUNT(*) FROM main."{table}"'
                ).fetchone()[0]
            db.commit()
        with readonly(output):
            pass
        return {"public_records": counts, "projection_sha256": digest(output)}
    except BaseException:
        output.unlink(missing_ok=True)
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--snapshot", type=Path, required=True)
    parser.add_argument("--public-output", type=Path)
    args = parser.parse_args()
    result = compare(args.baseline, args.snapshot)
    if args.public_output:
        result.update(project_public(args.snapshot, args.public_output))
    print(json.dumps(result, ensure_ascii=False, indent=2))
