from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("notifications", "0006_delivery_booking_receipt")]

    operations = [migrations.RenameField("delivery", "booking_receipt", "switched_on")]
