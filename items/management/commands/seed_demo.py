from datetime import timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from items.models import BorrowRequest, Issue, Item, ItemWanted, LoanExtension, Profile, WantedOffer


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
        overdue_req, _ = BorrowRequest.objects.get_or_create(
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

        # Declined extension on the overdue loan
        LoanExtension.objects.get_or_create(
            borrow_request=overdue_req,
            requested_due_date=today + timedelta(days=2),
            defaults={
                'reason': 'Could I keep it a couple more days?',
                'status': LoanExtension.Status.DECLINED,
                'decided_at': timezone.now(),
            },
        )

        # Approved loan with a Pending extension
        solder_item = items_by_title['Soldering Iron Kit']
        solder_req, _ = BorrowRequest.objects.get_or_create(
            item=solder_item,
            borrower=users['ananya'],
            requested_from=today - timedelta(days=2),
            due_date=today + timedelta(days=2),
            defaults={
                'status': BorrowRequest.Status.APPROVED,
                'message': 'Fixing a lamp switch.',
            },
        )
        solder_item.is_available = False
        solder_item.save()
        LoanExtension.objects.get_or_create(
            borrow_request=solder_req,
            requested_due_date=today + timedelta(days=5),
            defaults={
                'reason': 'Waiting on a replacement resistor.',
                'status': LoanExtension.Status.PENDING,
            },
        )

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

        # Community Manager user for Block A
        manager, created = User.objects.get_or_create(
            username='manager1',
            defaults={'email': 'manager1@example.com'},
        )
        if created:
            manager.set_password('sharehub123')
            manager.save()
        manager.profile.area = 'Block A'
        manager.profile.phone = '+91 98765 44444'
        manager.profile.role = Profile.Role.MANAGER
        manager.profile.managed_area = 'Block A'
        manager.profile.save()

        # 4 sample issues in different statuses
        Issue.objects.get_or_create(
            reporter=users['rohan'],
            item=items_by_title['Cordless Power Drill'],
            category=Issue.Category.DAMAGED_ITEM,
            defaults={
                'description': 'Drill bit case latch is cracked.',
                'status': Issue.Status.OPEN,
            },
        )
        Issue.objects.get_or_create(
            reporter=users['maya'],
            item=items_by_title['Aluminum Step Ladder (6 ft)'],
            category=Issue.Category.SAFETY,
            defaults={
                'description': 'One rubber foot pad is loose and needs checking.',
                'status': Issue.Status.IN_PROGRESS,
                'manager_note': 'Checking with Ananya to replace the rubber foot.',
            },
        )
        Issue.objects.get_or_create(
            reporter=users['rohan'],
            item=items_by_title['Designing Data-Intensive Applications'],
            category=Issue.Category.DISPUTE,
            defaults={
                'description': 'Clarified pickup timing with owner.',
                'status': Issue.Status.RESOLVED,
                'manager_note': 'Confirmed pickup window with both neighbours.',
                'resolved_by': manager,
                'resolved_at': timezone.now(),
            },
        )
        Issue.objects.get_or_create(
            reporter=users['ananya'],
            item=items_by_title['Camping Tent (2-Person)'],
            category=Issue.Category.OTHER,
            defaults={
                'description': 'Missing one tent stake after last trip.',
                'status': Issue.Status.OPEN,
            },
        )

        # Set one demo item to Reliable only
        projector = items_by_title['Projector (1080p Mini)']
        projector.min_trust_level = Item.MinTrustLevel.RELIABLE
        projector.save()

        # Make demo users cover all three trust levels:
        # - rohan: Reliable (2 on-time returns)
        # - ananya: Trusted (5 on-time returns with 5-star ratings)
        # - maya: New (0 completed returns)
        BorrowRequest.objects.get_or_create(
            item=items_by_title['Camping Tent (2-Person)'],
            borrower=users['rohan'],
            requested_from=today - timedelta(days=20),
            due_date=today - timedelta(days=15),
            defaults={
                'status': BorrowRequest.Status.RETURNED,
                'returned_at': today - timedelta(days=15),
                'borrower_rating': 5,
                'message': 'Weekend trek.',
            },
        )
        for idx in range(5):
            BorrowRequest.objects.get_or_create(
                item=items_by_title['Atomic Habits'],
                borrower=users['ananya'],
                requested_from=today - timedelta(days=30 + idx * 5),
                due_date=today - timedelta(days=28 + idx * 5),
                defaults={
                    'status': BorrowRequest.Status.RETURNED,
                    'returned_at': today - timedelta(days=28 + idx * 5),
                    'borrower_rating': 5,
                    'message': f'Demo return #{idx + 1}',
                },
            )

        # 4 Request Board posts (different areas and statuses, one with an offer)
        wanted_1, _ = ItemWanted.objects.get_or_create(
            requester=users['maya'],
            title='Need a Stud Finder for Saturday',
            defaults={
                'description': 'Hanging a heavy mirror in the living room.',
                'category': Item.Category.TOOL,
                'area': 'Green Park',
                'needed_from': today + timedelta(days=1),
                'needed_until': today + timedelta(days=2),
                'status': ItemWanted.Status.OPEN,
            },
        )
        WantedOffer.objects.get_or_create(
            wanted=wanted_1,
            offered_by=users['ananya'],
            defaults={
                'item': items_by_title['Cordless Power Drill'],
                'message': 'I have a drill and can check if I have a stud finder too.',
            },
        )
        ItemWanted.objects.get_or_create(
            requester=users['rohan'],
            title='Looking for a Folding Camp Chair',
            defaults={
                'description': 'Need one extra chair for Sunday evening.',
                'category': Item.Category.OTHER,
                'area': 'Block B',
                'needed_from': today + timedelta(days=2),
                'needed_until': today + timedelta(days=4),
                'status': ItemWanted.Status.OPEN,
            },
        )
        ItemWanted.objects.get_or_create(
            requester=users['ananya'],
            title='Need Python Crash Course Book',
            defaults={
                'description': 'Helping a cousin prepare for interviews.',
                'category': Item.Category.BOOK,
                'area': 'Block A',
                'needed_from': today + timedelta(days=1),
                'needed_until': today + timedelta(days=7),
                'status': ItemWanted.Status.FULFILLED,
            },
        )
        ItemWanted.objects.get_or_create(
            requester=users['maya'],
            title='Projector Screen (6 ft)',
            defaults={
                'description': 'No longer needed, found a blank wall!',
                'category': Item.Category.EQUIPMENT,
                'area': 'Green Park',
                'needed_from': today + timedelta(days=3),
                'needed_until': today + timedelta(days=5),
                'status': ItemWanted.Status.CLOSED,
            },
        )

        self.stdout.write(
            self.style.SUCCESS(
                'Seeded 3 demo users (New/Reliable/Trusted), manager1, 12 items, sample requests, 4 issues, and 4 board posts.'
            )
        )
