from django.core.management.base import BaseCommand
from django.utils import timezone

from items.models import BorrowRequest
from items.notifications import notify_request_overdue


class Command(BaseCommand):
    help = 'Send overdue reminder emails for approved borrow requests past their due date.'

    def handle(self, *args, **options):
        today = timezone.localdate()
        overdue_requests = BorrowRequest.objects.filter(
            status=BorrowRequest.Status.APPROVED,
            due_date__lt=today,
        ).select_related('item', 'item__owner', 'borrower')

        count = 0
        for req in overdue_requests:
            notify_request_overdue(req)
            count += 1

        self.stdout.write(self.style.SUCCESS(f'Sent {count} overdue reminder(s).'))
