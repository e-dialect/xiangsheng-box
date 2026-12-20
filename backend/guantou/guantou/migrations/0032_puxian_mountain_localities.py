from importlib import import_module

from django.db import migrations


def normalize_mountain_localities(apps, schema_editor):
    # Keep this step idempotent for older installations.
    import_module("guantou.migrations.0031_puxian_locality_tree").normalize_puxian_tree(
        apps, schema_editor
    )


class Migration(migrations.Migration):
    dependencies = [("guantou", "0031_puxian_locality_tree")]
    operations = [
        migrations.RunPython(normalize_mountain_localities, migrations.RunPython.noop)
    ]
