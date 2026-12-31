from secrets import randbelow

from django.db import migrations, models

import apps.rentals.models


def number_bookings(apps, schema_editor):
    Booking = apps.get_model("rentals", "Booking")
    used = set()
    for pk in Booking.objects.order_by("pk").values_list("pk", flat=True):
        number = f"RN-{100_000 + randbelow(900_000)}"
        while number in used:
            number = f"RN-{100_000 + randbelow(900_000)}"
        used.add(number)
        Booking.objects.filter(pk=pk).update(number=number)


class Migration(migrations.Migration):
    dependencies = [("rentals", "0008_closure_cancel_and_unit_repair")]

    operations = [
        migrations.AddField(
            model_name="booking",
            name="number",
            field=models.CharField(editable=False, max_length=9, null=True),
        ),
        migrations.RunPython(number_bookings, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="booking",
            name="number",
            field=models.CharField(
                default=apps.rentals.models.new_booking_number,
                editable=False,
                max_length=9,
                unique=True,
            ),
        ),
    ]
