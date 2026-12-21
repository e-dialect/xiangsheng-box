from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("siteconfig", "0010_recording_places")]

    operations = [
        migrations.AddField(
            model_name="productprofile",
            name="publication_version",
            field=models.PositiveBigIntegerField(default=0, editable=False),
        ),
        migrations.AddField(
            model_name="productprofilerevision",
            name="base_version",
            field=models.PositiveBigIntegerField(editable=False, null=True),
        ),
    ]
