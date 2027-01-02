from django.db import connection


def revision():
    # If a future SQLite table rebuild drops any trigger, fail closed:
    # use a request-only index until the invalidation hooks are restored.
    if connection.vendor == "sqlite":
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='box_search_token'"
            )
            if not cursor.fetchone():
                return None
            cursor.execute(
                "SELECT token FROM box_search_token WHERE id=1 AND expected="
                "(SELECT COUNT(*) FROM sqlite_master WHERE type='trigger' AND name GLOB 'box_search_*')"
            )
            row = cursor.fetchone()
            return row[0] if row else None
