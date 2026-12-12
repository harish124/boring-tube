from django.db import migrations

MISCELLANEOUS = "Miscellaneous"


def create_miscellaneous(apps, schema_editor):
    apps.get_model("catalog", "Category").objects.get_or_create(name=MISCELLANEOUS)


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0002_video_unavailable"),
    ]

    operations = [
        migrations.RunPython(create_miscellaneous, migrations.RunPython.noop),
    ]
