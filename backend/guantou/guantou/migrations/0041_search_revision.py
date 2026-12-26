"""SQLite-only derived cache token. No lexical row or search input is stored.

COUNT/MAX(updated_at) misses bulk updates, withdrawals and changes on joins
without timestamps. Database-file mtime also changes on every visitor audit.
The token rolls back atomically with the edit and is shared by all workers.
"""

from django.db import migrations

TABLES = {
    "guantou": """dialect administrativeplace entry entrysense writingform entrywriting
        concept entrysenseconcept pronunciationvariant recording recordingentrylink
        recordingmedia evidencerecord evidencelink usageattestation""",
    "lexicon": """dictionaryedition sourcerecord sourceexample exampletext sourcesenseanchor
        expressionsource conceptprofile conceptalias topic semanticneighbor senserelation
        graphbatch bookdisplay legacybookcredit registersuggestion readingexample literaryrevision""",
    "heritage": "reading",
}


def watched(apps):
    for app, names in TABLES.items():
        for name in names.split():
            model = apps.get_model(app, name)
            yield model._meta.db_table
            for m2m in model._meta.local_many_to_many:
                yield m2m.remote_field.through._meta.db_table


def install(apps, editor):
    if editor.connection.vendor != "sqlite":
        return
    editor.execute(
        "CREATE TABLE box_search_token (id INTEGER PRIMARY KEY, token BLOB, expected INTEGER)"
    )
    count = 0
    for table in sorted(set(watched(apps))):
        for op in ("INSERT", "UPDATE", "DELETE"):
            editor.execute(
                f'CREATE TRIGGER "box_search_{table}_{op}" AFTER {op} ON "{table}" '
                "BEGIN UPDATE box_search_token SET token=randomblob(16) WHERE id=1; END"
            )
            count += 1
    editor.execute(f"INSERT INTO box_search_token VALUES (1,randomblob(16),{count})")


def uninstall(apps, editor):
    if editor.connection.vendor == "sqlite":
        for table in sorted(set(watched(apps))):
            for op in ("INSERT", "UPDATE", "DELETE"):
                editor.execute(f'DROP TRIGGER IF EXISTS "box_search_{table}_{op}"')
        editor.execute("DROP TABLE box_search_token")


class Migration(migrations.Migration):
    dependencies = [
        ("guantou", "0040_orthography_review"),
        ("lexicon", "0015_source_examples"),
        ("heritage", "0002_contribution_credit"),
    ]
    operations = [migrations.RunPython(install, uninstall)]
