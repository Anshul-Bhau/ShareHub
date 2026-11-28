from datetime import timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from items.models import BorrowRequest, Item


DEMO_USERS = [
    {
        'username': 'ananya',
        'email': 'ananya@example.com',
        'area': 'Block A',
        'phone': '+91 98765 11111',
    },
    {
        'username': 'rohan',
        'email': 'rohan@example.com',
        'area': 'Block B',
        'phone': '+91 98765 22222',
    },
    {
        'username': 'maya',
        'email': 'maya@example.com',
        'area': 'Green Park',
        'phone': '+91 98765 33333',
    },
]

DEMO_ITEMS = [
    ('Cordless Power Drill', 'Tool', 'Like New', 'ananya', 'Block A', '18V drill with charger and basic bit set.'),
    ('Aluminum Step Ladder (6 ft)', 'Equipment', 'Good', 'ananya', 'Block A', 'Sturdy folding ladder for ceiling bulbs and shelves.'),
    ('Designing Data-Intensive Applications', 'Book', 'Like New', 'ananya', 'Block A', 'Clean paperback copy, no highlights.'),
    ('Camping Tent (2-Person)', 'Equipment', 'Good', 'ananya', 'Block A', 'Waterproof dome tent with stakes and carry bag.'),
    ('Bicycle Floor Pump', 'Tool', 'Good', 'rohan', 'Block B', 'Works with Presta and Schrader valves, built-in gauge.'),
    ('Atomic Habits', 'Book', 'Good', 'rohan', 'Block B', 'Hardcover edition available for 2-week borrows.'),
    ('Soldering Iron Kit', 'Tool', 'Fair', 'rohan', 'Block B', 'Includes stand, solder wire, and desoldering pump.'),
    ('Board Game: Catan', 'Other', 'Like New', 'rohan', 'Block B', 'Complete base game with all tiles and cards.'),
    ('Projector (1080p Mini)', 'Equipment', 'Like New', 'maya', 'Green Park', 'Great for backyard movie nights; HDMI cable included.'),
    ('Pressure Washer', 'Equipment', 'Good', 'maya', 'Green Park', 'Compact electric washer for balconies and bikes.'),
    ('Clean Code', 'Book', 'Fair', 'maya', 'Green Park', 'Classic software engineering book.'),
    ('Folding Picnic Table', 'Other', 'Good', 'maya', 'Green Park', 'Lightweight 4-foot folding table for events.'),
]


class Command(BaseCommand):
    help = 'Seed 3 demo users, 12 demo items, and sample borrow requests.'

    def handle(self, *args, **options):
        users = {}
        for spec in DEMO_USERS:
            user, created = User.objects.get_or_create(
                username=spec['username'],
                defaults={'email': spec['email']},
            )
            if created:
                user.set_password('sharehub123')
                user.save()
            user.profile.area = spec['area']
            user.profile.phone = spec['phone']
            user.profile.save()
            users[spec['username']] = user

        items_by_title = {}
        for title, category, condition, owner_name, area, description in DEMO_ITEMS:
            item, _ = Item.objects.get_or_create(
                title=title,
                owner=users[owner_name],
                defaults={
                    'category': category,
                    'condition': condition,
                    'area': area,
                    'description': description,
                    'is_available': True,
                },
            )
            items_by_title[title] = item

        today = timezone.localdate()

        # Sample returned-on-time request (gives rohan a reliability count of 1)
        BorrowRequest.objects.get_or_create(
            item=items_by_title['Designing Data-Intensive Applications'],
            borrower=users['rohan'],
            requested_from=today - timedelta(days=10),
            due_date=today - timedelta(days=3),
            defaults={
                'status': BorrowRequest.Status.RETURNED,
                'returned_at': today - timedelta(days=4),
                'message': 'Reading for weekend prep.',
            },
        )

        # Sample overdue approved request (shows Overdue flag and Lent out badge)
        overdue_item = items_by_title['Bicycle Floor Pump']
        BorrowRequest.objects.get_or_create(
            item=overdue_item,
            borrower=users['maya'],
            requested_from=today - timedelta(days=5),
            due_date=today - timedelta(days=1),
            defaults={
                'status': BorrowRequest.Status.APPROVED,
                'message': 'Need to inflate road bike tires.',
            },
        )
        overdue_item.is_available = False
        overdue_item.save()

        # Sample pending request
        BorrowRequest.objects.get_or_create(
            item=items_by_title['Cordless Power Drill'],
            borrower=users['rohan'],
            requested_from=today + timedelta(days=1),
            due_date=today + timedelta(days=3),
            defaults={
                'status': BorrowRequest.Status.PENDING,
                'message': 'Hanging two bookshelves this weekend.',
            },
        )

        self.stdout.write(
            self.style.SUCCESS(
                'Seeded 3 demo users (password: sharehub123), 12 items, and sample borrow requests.'
            )
        )
