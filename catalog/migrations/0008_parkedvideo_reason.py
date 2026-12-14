from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0007_rename_label_skipped_error_code'),
    ]

    operations = [
        migrations.RenameField(model_name='parkedvideo', old_name='error_code', new_name='reason'),
    ]
