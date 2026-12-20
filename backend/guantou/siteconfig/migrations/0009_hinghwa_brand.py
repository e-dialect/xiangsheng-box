"""Publish the short brand without editing a previously published revision."""

from django.db import migrations
from django.utils import timezone


def publish_short_brand(apps, schema_editor):
    profiles = apps.get_model("siteconfig", "ProductProfile").objects.using(
        schema_editor.connection.alias
    )
    profile = profiles.filter(pk="pxm").select_related("active_revision").first()
    old = profile and profile.active_revision
    if not old or old.name != "兴化语记 2.0 内测版":
        return
    # Preserve the selected tools, home layout, sources and any custom credit.
    old.pk = None
    old.name = "兴化语记"
    if old.credit == "powered by 乡声集盒":
        old.credit = "由乡声集盒提供技术支持"
    old.first_published_at = timezone.now()
    old.save(using=schema_editor.connection.alias, force_insert=True)
    profiles.filter(pk="pxm").update(active_revision=old)


class Migration(migrations.Migration):
    dependencies = [("siteconfig", "0008_community_read_and_publish")]
    operations = [migrations.RunPython(publish_short_brand, migrations.RunPython.noop)]
