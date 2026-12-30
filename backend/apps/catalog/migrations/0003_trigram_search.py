from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("catalog", "0002_equipmentmodel_requires_pickup_id"),
    ]

    operations = [
        # A schema rollback must not drop an extension other tables may use by then.
        migrations.RunSQL(
            "CREATE EXTENSION IF NOT EXISTS pg_trgm",
            reverse_sql=migrations.RunSQL.noop,
        ),
    ]
