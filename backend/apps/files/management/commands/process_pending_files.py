from django.core.management.base import BaseCommand

from apps.files.models import FileObject
from apps.files.services import process_file


class Command(BaseCommand):
    help = "Process pending private files locally without a broker."

    def handle(self, *args, **options):
        count = 0
        for file_id in (
            FileObject.objects.filter(state=FileObject.State.PENDING)
            .values_list(
                "pk",
                flat=True,
            )
            .iterator()
        ):
            process_file(file_id)
            count += 1
        self.stdout.write(f"Processed {count} pending private files.")
