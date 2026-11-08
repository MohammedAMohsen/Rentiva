from django.db import migrations


def initialize(apps, schema_editor):
    user_model = apps.get_model("accounts", "User")
    access_model = apps.get_model("accounts", "StaffAccess")
    state_model = apps.get_model("accounts", "OperatingState")
    alias = schema_editor.connection.alias
    for user_id in user_model.objects.using(alias).values_list("pk", flat=True).iterator():
        access_model.objects.using(alias).get_or_create(user_id=user_id)
    state_model.objects.using(alias).get_or_create(pk=1)


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0008_profile_avatar_file_operatingversion_staffaccess_and_more"),
    ]
    operations = [migrations.RunPython(initialize, migrations.RunPython.noop)]
