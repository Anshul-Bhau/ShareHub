from datetime import timedelta

from django.contrib.auth.models import User
from django.core import mail
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import BorrowRequest, Issue, Item, ItemWanted, LoanExtension, Profile, WantedOffer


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


class SecurityAndValidationTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='sec_owner', password='password123')
        self.other = User.objects.create_user(username='sec_other', password='password123')
        self.item = Item.objects.create(
            owner=self.owner,
            title='Level Tool',
            category=Item.Category.TOOL,
            condition=Item.Condition.GOOD,
            area='Block A',
        )
        today = timezone.localdate()
        self.req = BorrowRequest.objects.create(
            item=self.item,
            borrower=self.other,
            requested_from=today + timedelta(days=1),
            due_date=today + timedelta(days=3),
        )

    def test_action_views_require_post_login_and_owner(self):
        for action in ('approve', 'decline', 'return'):
            url = reverse('request_action', args=[self.req.pk, action])

            # Anonymous -> redirect to login
            anon_resp = self.client.post(url)
            self.assertEqual(anon_resp.status_code, 302)
            self.assertIn('/accounts/login/', anon_resp.url)

            # Authenticated non-owner -> GET gives 405, POST gives 403
            self.client.login(username='sec_other', password='password123')
            self.assertEqual(self.client.get(url).status_code, 405)
            self.assertEqual(self.client.post(url).status_code, 403)
            self.client.logout()

            # Owner GET -> 405
            self.client.login(username='sec_owner', password='password123')
            self.assertEqual(self.client.get(url).status_code, 405)
            self.client.logout()

    def test_edit_requires_login_and_owner(self):
        url = reverse('item_edit', args=[self.item.pk])
        anon_resp = self.client.get(url)
        self.assertEqual(anon_resp.status_code, 302)
        self.assertIn('/accounts/login/', anon_resp.url)

        self.client.login(username='sec_other', password='password123')
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {'title': 'Hacked'}).status_code, 403)

    def test_borrow_validation_self_past_and_invalid_dates(self):
        today = timezone.localdate()
        url = reverse('item_detail', args=[self.item.pk])

        # Owner cannot borrow own item
        self.client.login(username='sec_owner', password='password123')
        resp = self.client.post(
            url,
            {
                'requested_from': today.isoformat(),
                'due_date': (today + timedelta(days=1)).isoformat(),
                'message': 'Self borrow',
            },
            follow=True,
        )
        self.assertContains(resp, 'cannot borrow your own item')
        self.assertEqual(BorrowRequest.objects.filter(borrower=self.owner).count(), 0)

        # Past start date rejected
        self.client.login(username='sec_other', password='password123')
        resp_past = self.client.post(
            url,
            {
                'requested_from': (today - timedelta(days=1)).isoformat(),
                'due_date': (today + timedelta(days=1)).isoformat(),
            },
        )
        self.assertContains(resp_past, 'Start date cannot be in the past.')

        # Due date before start date rejected
        resp_order = self.client.post(
            url,
            {
                'requested_from': (today + timedelta(days=5)).isoformat(),
                'due_date': (today + timedelta(days=2)).isoformat(),
            },
        )
        self.assertContains(resp_order, 'Return due date must be on or after the start date.')

    def test_overlapping_approved_request_rejected_on_submit(self):
        today = timezone.localdate()
        self.req.status = BorrowRequest.Status.APPROVED
        self.req.save()
        self.item.is_available = False
        self.item.save()

        third = User.objects.create_user(username='sec_third', password='password123')
        self.client.login(username='sec_third', password='password123')
        resp = self.client.post(
            reverse('item_detail', args=[self.item.pk]),
            {
                'requested_from': (today + timedelta(days=2)).isoformat(),
                'due_date': (today + timedelta(days=4)).isoformat(),
                'message': 'Overlap attempt',
            },
        )
        self.assertContains(resp, 'already lent out during those dates')
        self.assertEqual(BorrowRequest.objects.filter(borrower=third).count(), 0)

    @override_settings(DEBUG=False, ALLOWED_HOSTS=['testserver', 'localhost', '127.0.0.1'])
    def test_friendly_404_and_403_pages(self):
        resp_404 = self.client.get('/items/999999/')
        self.assertEqual(resp_404.status_code, 404)
        self.assertContains(resp_404, "We couldn't find that page", status_code=404)

        self.client.login(username='sec_other', password='password123')
        resp_403 = self.client.get(reverse('item_edit', args=[self.item.pk]))
        self.assertEqual(resp_403.status_code, 403)
        self.assertContains(resp_403, "You don't have permission to do that", status_code=403)


class UsabilityTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='u_owner', password='password123')
        self.borrower = User.objects.create_user(username='u_borrower', password='password123')

    def test_my_items_and_delete_blocked_when_lent_out(self):
        item = Item.objects.create(
            owner=self.owner,
            title='Hand Saw',
            category=Item.Category.TOOL,
            condition=Item.Condition.GOOD,
            area='Block A',
            is_available=False,
        )
        today = timezone.localdate()
        BorrowRequest.objects.create(
            item=item,
            borrower=self.borrower,
            status=BorrowRequest.Status.APPROVED,
            requested_from=today,
            due_date=today + timedelta(days=2),
        )

        # Non-owner cannot delete
        self.client.login(username='u_borrower', password='password123')
        self.assertEqual(self.client.post(reverse('item_delete', args=[item.pk])).status_code, 403)

        # Owner sees item on My Items, cannot delete while lent out
        self.client.login(username='u_owner', password='password123')
        my_resp = self.client.get(reverse('my_items'))
        self.assertContains(my_resp, 'Hand Saw')

        del_blocked = self.client.post(reverse('item_delete', args=[item.pk]), follow=True)
        self.assertContains(del_blocked, 'Cannot delete')
        self.assertTrue(Item.objects.filter(pk=item.pk).exists())

        # Once available, owner can delete
        item.borrow_requests.update(status=BorrowRequest.Status.RETURNED, returned_at=today)
        item.is_available = True
        item.save()
        del_ok = self.client.post(reverse('item_delete', args=[item.pk]), follow=True)
        self.assertContains(del_ok, 'Deleted')
        self.assertFalse(Item.objects.filter(pk=item.pk).exists())

    def test_cancel_pending_request_borrower_only(self):
        item = Item.objects.create(
            owner=self.owner,
            title='Glue Gun',
            category=Item.Category.TOOL,
            condition=Item.Condition.GOOD,
            area='Block A',
        )
        today = timezone.localdate()
        req = BorrowRequest.objects.create(
            item=item,
            borrower=self.borrower,
            requested_from=today + timedelta(days=1),
            due_date=today + timedelta(days=2),
        )

        # Owner cannot cancel borrower's request
        self.client.login(username='u_owner', password='password123')
        self.assertEqual(self.client.post(reverse('request_cancel', args=[req.pk])).status_code, 403)

        # Borrower can cancel pending request
        self.client.login(username='u_borrower', password='password123')
        resp = self.client.post(reverse('request_cancel', args=[req.pk]), follow=True)
        self.assertContains(resp, 'Cancelled your request')
        self.assertFalse(BorrowRequest.objects.filter(pk=req.pk).exists())

    def test_booked_dates_and_pagination_newest_first(self):
        today = timezone.localdate()
        for i in range(14):
            Item.objects.create(
                owner=self.owner,
                title=f'Item {i:02d}',
                category=Item.Category.OTHER,
                condition=Item.Condition.GOOD,
                area='Block A',
            )
        newest = Item.objects.get(title='Item 13')
        oldest = Item.objects.get(title='Item 00')
        BorrowRequest.objects.create(
            item=newest,
            borrower=self.borrower,
            status=BorrowRequest.Status.APPROVED,
            requested_from=today + timedelta(days=1),
            due_date=today + timedelta(days=3),
        )

        page1 = self.client.get(reverse('item_list'))
        self.assertContains(page1, 'Item 13')
        self.assertNotContains(page1, 'Item 00')
        self.assertContains(page1, 'Page 1 of 2')

        page2 = self.client.get(reverse('item_list'), {'page': 2})
        self.assertContains(page2, 'Item 00')

        detail = self.client.get(reverse('item_detail', args=[newest.pk]))
        self.assertContains(detail, 'Booked dates')


class TrustAndReliabilityTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username='t_owner', email='owner@example.com', password='password123'
        )
        self.borrower = User.objects.create_user(
            username='t_borrower', email='borrower@example.com', password='password123'
        )
        self.item = Item.objects.create(
            owner=self.owner,
            title='Digital Multimeter',
            category=Item.Category.EQUIPMENT,
            condition=Item.Condition.GOOD,
            area='Block A',
        )

    def test_rate_borrower_and_profile_average(self):
        today = timezone.localdate()
        req = BorrowRequest.objects.create(
            item=self.item,
            borrower=self.borrower,
            status=BorrowRequest.Status.RETURNED,
            requested_from=today - timedelta(days=3),
            due_date=today - timedelta(days=1),
            returned_at=today - timedelta(days=1),
        )

        # Non-owner cannot rate
        self.client.login(username='t_borrower', password='password123')
        self.assertEqual(
            self.client.post(reverse('rate_borrower', args=[req.pk]), {'borrower_rating': 5}).status_code,
            403,
        )

        # Owner rates 4 stars
        self.client.login(username='t_owner', password='password123')
        resp = self.client.post(
            reverse('rate_borrower', args=[req.pk]),
            {'borrower_rating': 4, 'rating_comment': 'Returned clean!'},
            follow=True,
        )
        self.assertContains(resp, 'Saved your rating')
        req.refresh_from_db()
        self.assertEqual(req.borrower_rating, 4)
        self.assertEqual(self.borrower.profile.average_rating, 4.0)

        self.client.login(username='t_borrower', password='password123')
        profile_resp = self.client.get(reverse('profile'))
        self.assertContains(profile_resp, '4.0 / 5')

    @override_settings(
        MAILERS={'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}}
    )
    def test_notification_emails_and_overdue_command(self):
        today = timezone.localdate()

        # 1. New request email
        self.client.login(username='t_borrower', password='password123')
        self.client.post(
            reverse('item_detail', args=[self.item.pk]),
            {
                'requested_from': today.isoformat(),
                'due_date': (today + timedelta(days=2)).isoformat(),
                'message': 'Testing notifications',
            },
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('New borrow request', mail.outbox[0].subject)

        req = BorrowRequest.objects.get(item=self.item, borrower=self.borrower)

        # 2. Approved email
        self.client.login(username='t_owner', password='password123')
        self.client.post(reverse('request_action', args=[req.pk, 'approve']))
        self.assertEqual(len(mail.outbox), 2)
        self.assertIn('Request approved', mail.outbox[1].subject)

        # 3. Overdue days badge & overdue reminder command
        req.refresh_from_db()
        req.due_date = today - timedelta(days=3)
        req.save()
        dash = self.client.get(reverse('dashboard'))
        self.assertContains(dash, 'Overdue (3 days)')

        call_command('send_overdue_reminders')
        self.assertEqual(len(mail.outbox), 3)
        self.assertIn('Overdue reminder', mail.outbox[2].subject)

        # 4. Returned email
        self.client.post(reverse('request_action', args=[req.pk, 'return']))
        self.assertEqual(len(mail.outbox), 4)
        self.assertIn('Return confirmed', mail.outbox[3].subject)


class LandingPageTests(TestCase):
    def test_landing_page_shows_pitch_live_counts_and_browse_button(self):
        owner = User.objects.create_user(username='l_owner', password='password123')
        borrower = User.objects.create_user(username='l_borrower', password='password123')
        item = Item.objects.create(
            owner=owner,
            title='Garden Hose',
            category=Item.Category.EQUIPMENT,
            condition=Item.Condition.GOOD,
            area='Block A',
        )
        today = timezone.localdate()
        BorrowRequest.objects.create(
            item=item,
            borrower=borrower,
            status=BorrowRequest.Status.RETURNED,
            requested_from=today - timedelta(days=2),
            due_date=today - timedelta(days=1),
            returned_at=today - timedelta(days=1),
        )

        resp = self.client.get(reverse('landing'))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Browse Items')
        self.assertContains(resp, 'Items shared')
        self.assertContains(resp, 'Community members')
        self.assertContains(resp, 'Successful returns')


class CommunityManagerTests(TestCase):
    def setUp(self):
        self.member = User.objects.create_user(
            username='cm_member', email='member@example.com', password='password123'
        )
        self.member.profile.area = 'Block A'
        self.member.profile.save()

        self.manager_a = User.objects.create_user(
            username='cm_manager_a', email='mgr_a@example.com', password='password123'
        )
        self.manager_a.profile.role = Profile.Role.MANAGER
        self.manager_a.profile.managed_area = 'Block A'
        self.manager_a.profile.save()

        self.item_a = Item.objects.create(
            owner=self.member,
            title='Hammer Drill',
            category=Item.Category.TOOL,
            condition=Item.Condition.GOOD,
            area='Block A',
        )
        self.item_b = Item.objects.create(
            owner=self.member,
            title='Lawn Mower',
            category=Item.Category.EQUIPMENT,
            condition=Item.Condition.GOOD,
            area='Block B',
        )

    def test_member_cannot_access_manager_dashboard(self):
        self.client.login(username='cm_member', password='password123')
        resp = self.client.get(reverse('manager_dashboard'))
        self.assertEqual(resp.status_code, 403)

    def test_report_creation_sets_area_from_item_automatically(self):
        self.client.login(username='cm_member', password='password123')
        resp = self.client.post(
            reverse('report_issue'),
            {
                'item_id': self.item_b.pk,
                'category': Issue.Category.DAMAGED_ITEM,
                'description': 'Handle is loose.',
            },
            follow=True,
        )
        self.assertContains(resp, 'Handle is loose.')
        issue = Issue.objects.get(description='Handle is loose.')
        self.assertEqual(issue.area, 'Block B')

    def test_manager_cannot_see_or_change_other_area_issues(self):
        issue_a = Issue.objects.create(
            reporter=self.member,
            item=self.item_a,
            category=Issue.Category.SAFETY,
            description='Issue in Block A',
        )
        issue_b = Issue.objects.create(
            reporter=self.member,
            item=self.item_b,
            category=Issue.Category.DISPUTE,
            description='Issue in Block B',
        )

        self.client.login(username='cm_manager_a', password='password123')
        dash = self.client.get(reverse('manager_dashboard'))
        self.assertContains(dash, 'Issue in Block A')
        self.assertNotContains(dash, 'Issue in Block B')

        self.assertEqual(
            self.client.get(reverse('manager_issue_detail', args=[issue_b.pk])).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse('manager_issue_update', args=[issue_b.pk]),
                {'status': Issue.Status.RESOLVED, 'manager_note': 'Unauthorized'},
            ).status_code,
            403,
        )
        issue_b.refresh_from_db()
        self.assertEqual(issue_b.status, Issue.Status.OPEN)
        self.assertEqual(
            self.client.get(reverse('manager_issue_detail', args=[issue_a.pk])).status_code,
            200,
        )

    @override_settings(
        MAILERS={'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}}
    )
    def test_resolving_issue_sets_resolved_by_timestamp_and_notifies(self):
        issue = Issue.objects.create(
            reporter=self.member,
            item=self.item_a,
            category=Issue.Category.NOT_RETURNED,
            description='Item not returned yet.',
        )

        self.client.login(username='cm_manager_a', password='password123')
        resp = self.client.post(
            reverse('manager_issue_update', args=[issue.pk]),
            {
                'status': Issue.Status.RESOLVED,
                'manager_note': 'Contacted borrower and confirmed return.',
            },
            follow=True,
        )
        self.assertContains(resp, 'Resolved')
        issue.refresh_from_db()
        self.assertEqual(issue.status, Issue.Status.RESOLVED)
        self.assertEqual(issue.resolved_by, self.manager_a)
        self.assertIsNotNone(issue.resolved_at)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Issue resolved', mail.outbox[0].subject)


class RequestBoardTests(TestCase):
    def setUp(self):
        self.requester = User.objects.create_user(
            username='rb_req', email='req@example.com', password='password123'
        )
        self.requester.profile.area = 'Block A'
        self.requester.profile.save()

        self.helper = User.objects.create_user(
            username='rb_helper', email='helper@example.com', password='password123'
        )
        self.helper_item = Item.objects.create(
            owner=self.helper,
            title='Step Stool',
            category=Item.Category.TOOL,
            condition=Item.Condition.GOOD,
            area='Block A',
        )

    def test_board_date_validation_and_area_prefill(self):
        today = timezone.localdate()
        self.client.login(username='rb_req', password='password123')

        get_resp = self.client.get(reverse('board_create'))
        self.assertContains(get_resp, 'Block A')

        past_resp = self.client.post(
            reverse('board_create'),
            {
                'title': 'Need Ladder',
                'category': Item.Category.TOOL,
                'area': 'Block A',
                'needed_from': (today - timedelta(days=1)).isoformat(),
                'needed_until': (today + timedelta(days=1)).isoformat(),
            },
        )
        self.assertContains(past_resp, 'Needed from date cannot be in the past.')

        bad_range_resp = self.client.post(
            reverse('board_create'),
            {
                'title': 'Need Ladder',
                'category': Item.Category.TOOL,
                'area': 'Block A',
                'needed_from': (today + timedelta(days=3)).isoformat(),
                'needed_until': (today + timedelta(days=1)).isoformat(),
            },
        )
        self.assertContains(bad_range_resp, 'Needed until date must be on or after needed from date.')

    @override_settings(
        MAILERS={'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}}
    )
    def test_offer_rules_email_and_requester_only_status_actions(self):
        today = timezone.localdate()
        post = ItemWanted.objects.create(
            requester=self.requester,
            title='Need Soldering Iron',
            category=Item.Category.TOOL,
            area='Block A',
            needed_from=today + timedelta(days=1),
            needed_until=today + timedelta(days=3),
        )

        # Requester cannot offer on own post
        self.client.login(username='rb_req', password='password123')
        self.assertEqual(
            self.client.post(
                reverse('board_detail', args=[post.pk]),
                {'message': 'Self offer'},
            ).status_code,
            403,
        )

        # Non-requester cannot fulfill or close post
        self.client.login(username='rb_helper', password='password123')
        self.assertEqual(
            self.client.post(reverse('board_status_action', args=[post.pk, 'fulfill'])).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(reverse('board_status_action', args=[post.pk, 'close'])).status_code,
            403,
        )

        # Helper makes an offer with an item -> emails requester
        offer_resp = self.client.post(
            reverse('board_detail', args=[post.pk]),
            {'item': self.helper_item.pk, 'message': 'You can borrow mine!'},
            follow=True,
        )
        self.assertContains(offer_resp, 'Step Stool')
        self.assertEqual(WantedOffer.objects.filter(wanted=post, offered_by=self.helper).count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('New offer', mail.outbox[0].subject)

        # Second offer by same user is blocked
        dup_resp = self.client.post(
            reverse('board_detail', args=[post.pk]),
            {'message': 'Second offer'},
            follow=True,
        )
        self.assertContains(dup_resp, 'already made an offer')
        self.assertEqual(WantedOffer.objects.filter(wanted=post, offered_by=self.helper).count(), 1)

        # Requester can mark fulfilled
        self.client.login(username='rb_req', password='password123')
        fulfill_resp = self.client.post(
            reverse('board_status_action', args=[post.pk, 'fulfill']),
            follow=True,
        )
        self.assertContains(fulfill_resp, 'Fulfilled')
        post.refresh_from_db()
        self.assertEqual(post.status, ItemWanted.Status.FULFILLED)


class TrustLevelTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='tl_owner', password='password123')
        self.borrower = User.objects.create_user(username='tl_borrower', password='password123')
        self.item = Item.objects.create(
            owner=self.owner,
            title='Cordless Sander',
            category=Item.Category.TOOL,
            condition=Item.Condition.GOOD,
            area='Block A',
        )

    def _add_return(self, on_time=True, rating=None):
        today = timezone.localdate()
        due = today - timedelta(days=2)
        returned = due if on_time else today - timedelta(days=1)
        BorrowRequest.objects.create(
            item=self.item,
            borrower=self.borrower,
            status=BorrowRequest.Status.RETURNED,
            requested_from=today - timedelta(days=5),
            due_date=due,
            returned_at=returned,
            borrower_rating=rating,
        )

    def test_new_user_starts_at_new(self):
        self.assertEqual(self.borrower.profile.trust_level, 'New')
        self.assertEqual(self.borrower.profile.trust_rank, 0)

    def test_two_on_time_returns_gives_reliable(self):
        self._add_return(on_time=True)
        self._add_return(on_time=True)
        self.assertEqual(self.borrower.profile.trust_level, 'Reliable')
        self.assertEqual(self.borrower.profile.trust_rank, 1)

    def test_five_on_time_returns_with_good_rating_gives_trusted(self):
        for _ in range(5):
            self._add_return(on_time=True, rating=5)
        self.assertEqual(self.borrower.profile.trust_level, 'Trusted')
        self.assertEqual(self.borrower.profile.trust_rank, 2)

    def test_overdue_loan_blocks_trusted(self):
        for _ in range(5):
            self._add_return(on_time=True, rating=5)
        today = timezone.localdate()
        BorrowRequest.objects.create(
            item=self.item,
            borrower=self.borrower,
            status=BorrowRequest.Status.APPROVED,
            requested_from=today - timedelta(days=4),
            due_date=today - timedelta(days=1),
        )
        self.assertEqual(self.borrower.profile.trust_level, 'Reliable')
        self.assertEqual(self.borrower.profile.trust_rank, 1)

    def test_late_returns_keep_user_at_new(self):
        self._add_return(on_time=False)
        self._add_return(on_time=False)
        self.assertEqual(self.borrower.profile.trust_level, 'New')
        self.assertEqual(self.borrower.profile.trust_rank, 0)


class TrustEnforcementTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='te_owner', password='password123')
        self.new_user = User.objects.create_user(username='te_new', password='password123')
        self.reliable_user = User.objects.create_user(username='te_reliable', password='password123')

        self.normal_item = Item.objects.create(
            owner=self.owner,
            title='Basic Hammer',
            category=Item.Category.TOOL,
            condition=Item.Condition.GOOD,
            area='Block A',
        )
        self.reliable_item = Item.objects.create(
            owner=self.owner,
            title='DSLR Camera',
            category=Item.Category.EQUIPMENT,
            condition=Item.Condition.LIKE_NEW,
            area='Block A',
            min_trust_level=Item.MinTrustLevel.RELIABLE,
        )

        today = timezone.localdate()
        for _ in range(2):
            BorrowRequest.objects.create(
                item=self.normal_item,
                borrower=self.reliable_user,
                status=BorrowRequest.Status.RETURNED,
                requested_from=today - timedelta(days=5),
                due_date=today - timedelta(days=2),
                returned_at=today - timedelta(days=2),
            )

    def test_existing_items_default_to_anyone_and_owner_setting_saves(self):
        self.assertEqual(self.normal_item.min_trust_level, Item.MinTrustLevel.ANYONE)

        self.client.login(username='te_owner', password='password123')
        resp = self.client.post(
            reverse('item_create'),
            {
                'title': 'Drone Kit',
                'description': 'Careful use only.',
                'category': Item.Category.EQUIPMENT,
                'condition': Item.Condition.LIKE_NEW,
                'area': 'Block A',
                'min_trust_level': Item.MinTrustLevel.TRUSTED,
            },
        )
        self.assertEqual(resp.status_code, 302)
        drone = Item.objects.get(title='Drone Kit')
        self.assertEqual(drone.min_trust_level, Item.MinTrustLevel.TRUSTED)

    def test_new_user_blocked_and_reliable_user_allowed(self):
        today = timezone.localdate()
        url = reverse('item_detail', args=[self.reliable_item.pk])

        # New user is blocked
        self.client.login(username='te_new', password='password123')
        blocked_resp = self.client.post(
            url,
            {
                'requested_from': today.isoformat(),
                'due_date': (today + timedelta(days=2)).isoformat(),
                'message': 'Can I borrow this?',
            },
            follow=True,
        )
        self.assertContains(blocked_resp, 'requires Reliable trust level or higher')
        self.assertEqual(BorrowRequest.objects.filter(item=self.reliable_item, borrower=self.new_user).count(), 0)

        # Reliable user is allowed
        self.client.login(username='te_reliable', password='password123')
        ok_resp = self.client.post(
            url,
            {
                'requested_from': today.isoformat(),
                'due_date': (today + timedelta(days=2)).isoformat(),
                'message': 'I have 2 on-time returns.',
            },
            follow=True,
        )
        self.assertContains(ok_resp, 'Borrow request sent')
        self.assertEqual(BorrowRequest.objects.filter(item=self.reliable_item, borrower=self.reliable_user).count(), 1)


class LoanExtensionBorrowerTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username='le_owner', password='password123')
        self.borrower = User.objects.create_user(username='le_borrower', password='password123')
        self.other = User.objects.create_user(username='le_other', password='password123')
        self.item = Item.objects.create(
            owner=self.owner,
            title='Tile Cutter',
            category=Item.Category.TOOL,
            condition=Item.Condition.GOOD,
            area='Block A',
            is_available=False,
        )
        today = timezone.localdate()
        self.approved_req = BorrowRequest.objects.create(
            item=self.item,
            borrower=self.borrower,
            status=BorrowRequest.Status.APPROVED,
            requested_from=today,
            due_date=today + timedelta(days=3),
        )

    def test_only_borrower_can_request_and_only_on_approved(self):
        url = reverse('request_extension', args=[self.approved_req.pk])
        new_due = (self.approved_req.due_date + timedelta(days=3)).isoformat()

        # Non-borrower (owner or other) -> 403
        self.client.login(username='le_owner', password='password123')
        self.assertEqual(self.client.post(url, {'requested_due_date': new_due}).status_code, 403)

        # Pending request cannot be extended
        pending_req = BorrowRequest.objects.create(
            item=self.item,
            borrower=self.other,
            status=BorrowRequest.Status.PENDING,
            requested_from=self.approved_req.due_date + timedelta(days=10),
            due_date=self.approved_req.due_date + timedelta(days=12),
        )
        self.client.login(username='le_other', password='password123')
        resp = self.client.post(
            reverse('request_extension', args=[pending_req.pk]),
            {'requested_due_date': (pending_req.due_date + timedelta(days=2)).isoformat()},
            follow=True,
        )
        self.assertContains(resp, 'only be requested for approved loans')
        self.assertEqual(pending_req.extensions.count(), 0)

    def test_extension_validation_and_cancel(self):
        url = reverse('request_extension', args=[self.approved_req.pk])
        self.client.login(username='le_borrower', password='password123')

        # Not after current due_date
        r1 = self.client.post(
            url, {'requested_due_date': self.approved_req.due_date.isoformat()}, follow=True
        )
        self.assertContains(r1, 'must be after the current due date')

        # More than 14 days beyond current due_date
        r2 = self.client.post(
            url,
            {'requested_due_date': (self.approved_req.due_date + timedelta(days=15)).isoformat()},
            follow=True,
        )
        self.assertContains(r2, 'at most 14 days')

        # Overlapping another approved booking
        BorrowRequest.objects.create(
            item=self.item,
            borrower=self.other,
            status=BorrowRequest.Status.APPROVED,
            requested_from=self.approved_req.due_date + timedelta(days=2),
            due_date=self.approved_req.due_date + timedelta(days=5),
        )
        r_overlap = self.client.post(
            url,
            {'requested_due_date': (self.approved_req.due_date + timedelta(days=3)).isoformat()},
            follow=True,
        )
        self.assertContains(r_overlap, "booked right after your current due date")

        # Valid extension (1 day before the next booking)
        r_ok = self.client.post(
            url,
            {
                'requested_due_date': (self.approved_req.due_date + timedelta(days=1)).isoformat(),
                'reason': 'Finishing tile work',
            },
            follow=True,
        )
        self.assertContains(r_ok, 'Extension requested')
        self.assertEqual(self.approved_req.extensions.filter(status=LoanExtension.Status.PENDING).count(), 1)

        # Second pending extension blocked
        r_dup = self.client.post(
            url,
            {'requested_due_date': (self.approved_req.due_date + timedelta(days=1)).isoformat()},
            follow=True,
        )
        self.assertContains(r_dup, 'already a pending extension')

        # Cancel pending extension
        ext = self.approved_req.extensions.first()
        r_cancel = self.client.post(reverse('cancel_extension', args=[ext.pk]), follow=True)
        self.assertContains(r_cancel, 'Extension request cancelled')
        ext.refresh_from_db()
        self.assertEqual(ext.status, LoanExtension.Status.CANCELLED)


class LoanExtensionOwnerTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username='leo_owner', email='owner@example.com', password='password123'
        )
        self.borrower = User.objects.create_user(
            username='leo_borrower', email='borrower@example.com', password='password123'
        )
        self.other = User.objects.create_user(username='leo_other', password='password123')
        self.item = Item.objects.create(
            owner=self.owner,
            title='Carpet Cleaner',
            category=Item.Category.EQUIPMENT,
            condition=Item.Condition.GOOD,
            area='Block A',
            is_available=False,
        )
        today = timezone.localdate()
        self.req = BorrowRequest.objects.create(
            item=self.item,
            borrower=self.borrower,
            status=BorrowRequest.Status.APPROVED,
            requested_from=today - timedelta(days=3),
            due_date=today - timedelta(days=1),
        )
        self.ext = LoanExtension.objects.create(
            borrow_request=self.req,
            requested_due_date=today + timedelta(days=2),
            reason='Deep cleaning',
        )

    def test_only_owner_can_approve_or_decline(self):
        for action in ('approve', 'decline'):
            url = reverse('extension_action', args=[self.ext.pk, action])
            self.client.login(username='leo_borrower', password='password123')
            self.assertEqual(self.client.post(url).status_code, 403)
            self.client.login(username='leo_other', password='password123')
            self.assertEqual(self.client.post(url).status_code, 403)

    @override_settings(
        MAILERS={'default': {'BACKEND': 'django.core.mail.backends.locmem.EmailBackend'}}
    )
    def test_approve_updates_due_date_overdue_and_idempotent_second_approve(self):
        self.assertTrue(self.req.is_overdue)

        self.client.login(username='leo_owner', password='password123')
        resp = self.client.post(
            reverse('extension_action', args=[self.ext.pk, 'approve']),
            follow=True,
        )
        self.assertContains(resp, 'Extension approved')

        self.req.refresh_from_db()
        self.ext.refresh_from_db()
        self.assertEqual(self.req.due_date, self.ext.requested_due_date)
        self.assertFalse(self.req.is_overdue)
        self.assertEqual(self.ext.status, LoanExtension.Status.APPROVED)
        self.assertIsNotNone(self.ext.decided_at)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('Extension approved', mail.outbox[0].subject)

        # Second approve changes nothing and sends no extra email
        old_decided = self.ext.decided_at
        resp2 = self.client.post(
            reverse('extension_action', args=[self.ext.pk, 'approve']),
            follow=True,
        )
        self.assertContains(resp2, 'already been processed')
        self.ext.refresh_from_db()
        self.assertEqual(self.ext.decided_at, old_decided)
        self.assertEqual(len(mail.outbox), 1)

    def test_returning_request_cancels_pending_extension_and_extended_return_counts_on_time(self):
        # Approve first, then return on today (which is <= extended due_date)
        self.client.login(username='leo_owner', password='password123')
        self.client.post(reverse('extension_action', args=[self.ext.pk, 'approve']))
        self.client.post(reverse('request_action', args=[self.req.pk, 'return']))
        self.assertEqual(self.borrower.profile.returned_on_time_count, 1)

        # New loan with pending extension -> marking returned cancels pending extension
        today = timezone.localdate()
        req2 = BorrowRequest.objects.create(
            item=self.item,
            borrower=self.borrower,
            status=BorrowRequest.Status.APPROVED,
            requested_from=today,
            due_date=today + timedelta(days=2),
        )
        ext2 = LoanExtension.objects.create(
            borrow_request=req2,
            requested_due_date=today + timedelta(days=5),
        )
        self.client.post(reverse('request_action', args=[req2.pk, 'return']))
        ext2.refresh_from_db()
        self.assertEqual(ext2.status, LoanExtension.Status.CANCELLED)
