from django.db import migrations


def normalize_puxian_tree(apps, schema_editor):
    Dialect = apps.get_model("guantou", "Dialect")
    Circle = apps.get_model("guantou", "DialectCircle")
    puxian = Dialect.objects.filter(
        code="莆仙", parent__code="闽", parent__parent=None
    ).first()
    if puxian is None:
        return
    old_name = "莆仙片（兴化方言）"
    if puxian.name == old_name:
        puxian.name = "莆仙话"
        puxian.save(update_fields=["name"])
        # Preserve any independently edited community name or description.
        Circle.objects.filter(dialect=puxian, name=f"{old_name}圈").update(
            name="莆仙话圈"
        )
        Circle.objects.filter(
            dialect=puxian, description=f"一起听、录和校验{old_name}乡音。"
        ).update(description="一起听、录和校验莆仙话乡音。")
    mountain, _ = Dialect.objects.get_or_create(
        parent=puxian,
        code="山里",
        defaults={
            "name": "山里",
            "sort_order": 30,
            "description": "莆仙话的地区分支；不等同于行政区划。",
            "aliases": [],
            "external_refs": {},
        },
    )
    Circle.objects.get_or_create(
        dialect=mountain,
        defaults={
            "name": f"{mountain.name}圈",
            "description": f"一起听、录和校验{mountain.name}乡音。",
        },
    )


class Migration(migrations.Migration):
    dependencies = [("guantou", "0030_recording_speaker_declaration")]
    operations = [
        migrations.RunPython(normalize_puxian_tree, migrations.RunPython.noop)
    ]
