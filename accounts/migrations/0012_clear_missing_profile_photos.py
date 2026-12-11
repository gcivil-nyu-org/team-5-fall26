from django.db import migrations

from accounts.storage import clear_missing_profile_photos


def clear_missing(apps, schema_editor):
    clear_missing_profile_photos(apps.get_model("accounts", "User"))


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0011_profile_photo_storage"),
    ]

    operations = [
        migrations.RunPython(clear_missing, migrations.RunPython.noop),
    ]
