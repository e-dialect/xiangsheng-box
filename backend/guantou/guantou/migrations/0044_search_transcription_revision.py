"""Invalidate search snapshots when the transcription archive ledger changes."""

from django.db import migrations

OPERATIONS = ("INSERT", "UPDATE", "DELETE")


def install(apps, editor):
    if editor.connection.vendor != "sqlite":
        return
    table = apps.get_model("guantou", "LegacyImportRecord")._meta.db_table
    for op in OPERATIONS:
        editor.execute(
            f'CREATE TRIGGER "box_search_{table}_{op}" AFTER {op} ON "{table}" '
            "BEGIN UPDATE box_search_token SET token=randomblob(16) WHERE id=1; END"
        )
    # Increment the budget rather than deriving it from surviving triggers:
    # an unrelated missing trigger must still disable shared cache reuse.
    editor.execute(
        f"UPDATE box_search_token SET token=randomblob(16), "
        f"expected=expected+{len(OPERATIONS)} WHERE id=1"
    )


def uninstall(apps, editor):
    if editor.connection.vendor != "sqlite":
        return
    table = apps.get_model("guantou", "LegacyImportRecord")._meta.db_table
    for op in OPERATIONS:
        editor.execute(f'DROP TRIGGER IF EXISTS "box_search_{table}_{op}"')
    editor.execute(
        f"UPDATE box_search_token SET token=randomblob(16), "
        f"expected=expected-{len(OPERATIONS)} WHERE id=1"
    )


class Migration(migrations.Migration):
    dependencies = [("guantou", "0043_merge_search_and_suggestion_review")]
    operations = [migrations.RunPython(install, uninstall)]
