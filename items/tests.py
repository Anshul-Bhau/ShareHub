from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import BorrowRequest, Item


class ShareHubFlowTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='owner1', password='password123')
        self.owner.profile.area = 'Block A'
        self.owner.profile.phone = '+91 90000 11111'
        self.owner.profile.save()

        self.borrower = User.objects.create_user(username='borrower1', password='password123')
        self.borrower.profile.area = 'Block B'
        self.borrower.profile.phone = '+91 90000 22222'
        self.borrower.profile.save()

        self.other_borrower = User.objects.create_user(username='borrower2', password='password123')

    def test_full_list_request_approve_return_flow(self):
        today = timezone.localdate()

        # 1. Owner lists an item
        self.client.login(username='owner1', password='password123')
        resp = self.client.post(
            reverse('item_create'),
            {
                'title': 'Torque Wrench',
                'description': 'Half-inch drive torque wrench.',
                'category': Item.Category.TOOL,
                'condition': Item.Condition.GOOD,
                'area': 'Block A',
            },
        )
        self.assertEqual(resp.status_code, 302)
        item = Item.objects.get(title='Torque Wrench')
        self.assertTrue(item.is_available)

        # Borrower cannot edit owner's item
        self.client.login(username='borrower1', password='password123')
        edit_resp = self.client.get(reverse('item_edit', args=[item.pk]))
        self.assertEqual(edit_resp.status_code, 403)

        # Browse & search finds the item
        browse_resp = self.client.get(reverse('item_list'), {'q': 'Torque', 'category': 'Tool', 'area': 'Block A'})
        self.assertContains(browse_resp, 'Torque Wrench')
        self.assertContains(browse_resp, 'Available')

        # Contact is NOT shown before approval
        detail_resp = self.client.get(reverse('item_detail', args=[item.pk]))
        self.assertNotContains(detail_resp, '+91 90000 11111')

        # 2. Borrower requests to borrow
        req_resp = self.client.post(
            reverse('item_detail', args=[item.pk]),
            {
                'requested_from': today.isoformat(),
                'due_date': (today + timedelta(days=3)).isoformat(),
                'message': 'Need it for bike maintenance.',
            },
        )
        self.assertEqual(req_resp.status_code, 302)
        borrow_req = BorrowRequest.objects.get(item=item, borrower=self.borrower)
        self.assertEqual(borrow_req.status, BorrowRequest.Status.PENDING)

        # Another borrower also submits an overlapping pending request
        self.client.login(username='borrower2', password='password123')
        self.client.post(
            reverse('item_detail', args=[item.pk]),
            {
                'requested_from': (today + timedelta(days=1)).isoformat(),
                'due_date': (today + timedelta(days=4)).isoformat(),
                'message': 'Can I borrow it too?',
            },
        )
        other_req = BorrowRequest.objects.get(item=item, borrower=self.other_borrower)

        # 3. Owner approves first request -> item becomes Lent out, overlapping approval is blocked
        self.client.login(username='owner1', password='password123')
        approve_resp = self.client.post(reverse('request_action', args=[borrow_req.pk, 'approve']))
        self.assertEqual(approve_resp.status_code, 302)

        borrow_req.refresh_from_db()
        item.refresh_from_db()
        self.assertEqual(borrow_req.status, BorrowRequest.Status.APPROVED)
        self.assertFalse(item.is_available)

        # Overlapping approval must be blocked
        self.client.post(reverse('request_action', args=[other_req.pk, 'approve']))
        other_req.refresh_from_db()
        self.assertEqual(other_req.status, BorrowRequest.Status.PENDING)

        # 4. Borrower now sees owner's contact on item detail and dashboard
        self.client.login(username='borrower1', password='password123')
        detail_after = self.client.get(reverse('item_detail', args=[item.pk]))
        self.assertContains(detail_after, '+91 90000 11111')
        self.assertContains(detail_after, 'Lent out')

        dash_out = self.client.get(reverse('dashboard'), {'tab': 'outgoing'})
        self.assertContains(dash_out, '+91 90000 11111')

        # 5. Owner marks returned -> item becomes Available and returned_on_time_count increments
        self.client.login(username='owner1', password='password123')
        return_resp = self.client.post(reverse('request_action', args=[borrow_req.pk, 'return']))
        self.assertEqual(return_resp.status_code, 302)

        borrow_req.refresh_from_db()
        item.refresh_from_db()
        self.assertEqual(borrow_req.status, BorrowRequest.Status.RETURNED)
        self.assertTrue(item.is_available)
        self.assertEqual(self.borrower.profile.returned_on_time_count, 1)

    def test_overdue_flag_on_dashboard(self):
        today = timezone.localdate()
        item = Item.objects.create(
            owner=self.owner,
            title='Extension Cord',
            category=Item.Category.EQUIPMENT,
            condition=Item.Condition.GOOD,
            area='Block A',
            is_available=False,
        )
        BorrowRequest.objects.create(
            item=item,
            borrower=self.borrower,
            status=BorrowRequest.Status.APPROVED,
            requested_from=today - timedelta(days=5),
            due_date=today - timedelta(days=1),
        )

        self.client.login(username='owner1', password='password123')
        resp = self.client.get(reverse('dashboard'))
        self.assertContains(resp, 'Overdue')
