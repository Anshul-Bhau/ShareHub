from datetime import timedelta
from functools import wraps

from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import OperationalError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import (
    BorrowerRatingForm,
    BorrowRequestForm,
    IssueForm,
    ItemForm,
    ItemWantedForm,
    LoanExtensionForm,
    ProfileForm,
    SignupForm,
    WantedOfferForm,
)
from .models import BorrowRequest, Issue, Item, ItemWanted, LoanExtension, WantedOffer
from .notifications import (
    notify_extension_approved,
    notify_extension_declined,
    notify_extension_requested,
    notify_issue_resolved,
    notify_new_request,
    notify_request_approved,
    notify_request_declined,
    notify_request_returned,
    notify_wanted_offer,
)


def manager_required(view_func):
    """Require login and Community Manager role, otherwise raise 403."""

    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not hasattr(request.user, 'profile') or not request.user.profile.is_manager:
            raise PermissionDenied('Only Community Managers can access this page.')
        return view_func(request, *args, **kwargs)

    return _wrapped


def landing(request):
    """Landing page with short pitch, live community counts, and Browse CTA."""
    return render(
        request,
        'items/landing.html',
        {
            'items_count': Item.objects.count(),
            'members_count': User.objects.count(),
            'returns_count': BorrowRequest.objects.filter(
                status=BorrowRequest.Status.RETURNED
            ).count(),
        },
    )


def item_list(request):
    """Browse items with search by title/description and filters by category and area."""
    query = request.GET.get('q', '').strip()
    category = request.GET.get('category', '').strip()
    area = request.GET.get('area', '').strip()

    items = Item.objects.select_related('owner', 'owner__profile').order_by('-created_at', '-id')
    if query:
        items = items.filter(Q(title__icontains=query) | Q(description__icontains=query))
    if category:
        items = items.filter(category=category)
    if area:
        items = items.filter(area__iexact=area)

    paginator = Paginator(items, 12)
    page_obj = paginator.get_page(request.GET.get('page'))

    areas = (
        Item.objects.exclude(area='')
        .values_list('area', flat=True)
        .distinct()
        .order_by('area')
    )

    return render(
        request,
        'items/item_list.html',
        {
            'items': page_obj,
            'page_obj': page_obj,
            'query': query,
            'selected_category': category,
            'selected_area': area,
            'categories': Item.Category.choices,
            'areas': areas,
        },
    )


def item_detail(request, pk):
    """View item details, submit a borrow request, and reveal owner contact if approved."""
    item = get_object_or_404(Item.objects.select_related('owner', 'owner__profile'), pk=pk)

    approved_request = None
    user_pending_request = None
    if request.user.is_authenticated:
        approved_request = item.borrow_requests.filter(
            borrower=request.user,
            status=BorrowRequest.Status.APPROVED,
        ).first()
        user_pending_request = item.borrow_requests.filter(
            borrower=request.user,
            status=BorrowRequest.Status.PENDING,
        ).first()

    if request.method == 'POST':
        if not request.user.is_authenticated:
            return redirect('login')
        if item.owner == request.user:
            messages.error(request, 'You cannot borrow your own item.')
            return redirect('item_detail', pk=item.pk)

        if request.user.profile.trust_rank < item.required_trust_rank:
            messages.error(
                request,
                f'This item requires {item.min_trust_level} trust level or higher (your current level is {request.user.profile.trust_level}).',
            )
            return redirect('item_detail', pk=item.pk)

        form = BorrowRequestForm(request.POST)
        if form.is_valid():
            start = form.cleaned_data['requested_from']
            due = form.cleaned_data['due_date']
            if item.has_overlapping_approved_request(start, due):
                messages.error(
                    request,
                    'This item is already lent out during those dates. Please pick different dates.',
                )
            elif item.borrow_requests.filter(
                borrower=request.user,
                status=BorrowRequest.Status.PENDING,
                requested_from__lte=due,
                due_date__gte=start,
            ).exists():
                messages.warning(
                    request,
                    'You already have a pending request for this item covering those dates.',
                )
            else:
                borrow_req = form.save(commit=False)
                borrow_req.item = item
                borrow_req.borrower = request.user
                borrow_req.save()
                notify_new_request(borrow_req)
                messages.success(
                    request,
                    f'Borrow request sent to {item.owner.username}! Check your Dashboard for updates.',
                )
                return redirect('item_detail', pk=item.pk)
    else:
        form = BorrowRequestForm()

    booked_ranges = item.borrow_requests.filter(
        status=BorrowRequest.Status.APPROVED,
    ).order_by('requested_from')

    return render(
        request,
        'items/item_detail.html',
        {
            'item': item,
            'form': form,
            'approved_request': approved_request,
            'user_pending_request': user_pending_request,
            'booked_ranges': booked_ranges,
        },
    )


@login_required
def item_create(request):
    """List a new item for sharing."""
    if request.method == 'POST':
        form = ItemForm(request.POST, request.FILES)
        if form.is_valid():
            item = form.save(commit=False)
            item.owner = request.user
            item.save()
            messages.success(request, f'"{item.title}" is now listed for sharing!')
            return redirect('item_detail', pk=item.pk)
    else:
        initial = {}
        if hasattr(request.user, 'profile') and request.user.profile.area:
            initial['area'] = request.user.profile.area
        form = ItemForm(initial=initial)

    return render(request, 'items/item_form.html', {'form': form, 'is_edit': False})


@login_required
def item_edit(request, pk):
    """Edit an existing item (owner only)."""
    item = get_object_or_404(Item, pk=pk)
    if item.owner != request.user:
        raise PermissionDenied('Only the item owner can edit this listing.')

    if request.method == 'POST':
        form = ItemForm(request.POST, request.FILES, instance=item)
        if form.is_valid():
            form.save()
            messages.success(request, f'Updated "{item.title}".')
            return redirect('item_detail', pk=item.pk)
    else:
        form = ItemForm(instance=item)

    return render(request, 'items/item_form.html', {'form': form, 'item': item, 'is_edit': True})


@login_required
def my_items(request):
    """List items owned by the logged-in user."""
    items = Item.objects.filter(owner=request.user).order_by('-created_at', '-id')
    return render(request, 'items/my_items.html', {'items': items})


@login_required
@require_POST
def item_delete(request, pk):
    """Delete an item (owner only, blocked while lent out)."""
    item = get_object_or_404(Item, pk=pk)
    if item.owner != request.user:
        raise PermissionDenied('Only the item owner can delete this listing.')

    if not item.is_available or item.borrow_requests.filter(status=BorrowRequest.Status.APPROVED).exists():
        messages.error(request, f'Cannot delete "{item.title}" while it is lent out.')
        return redirect('my_items')

    title = item.title
    item.delete()
    messages.success(request, f'Deleted "{title}".')
    return redirect('my_items')


@login_required
@require_POST
def request_cancel(request, pk):
    """Cancel a pending borrow request (borrower only)."""
    borrow_req = get_object_or_404(BorrowRequest.objects.select_related('item'), pk=pk)
    if borrow_req.borrower != request.user:
        raise PermissionDenied('Only the borrower can cancel this request.')

    if borrow_req.status != BorrowRequest.Status.PENDING:
        messages.error(request, 'Only pending requests can be cancelled.')
    else:
        item_title = borrow_req.item.title
        borrow_req.delete()
        messages.info(request, f'Cancelled your request for "{item_title}".')

    return redirect('/dashboard/?tab=outgoing')


@login_required
@require_POST
def request_extension(request, pk):
    """Allow the borrower of an Approved request to ask for a due_date extension."""
    borrow_req = get_object_or_404(
        BorrowRequest.objects.select_related('item', 'item__owner', 'borrower'),
        pk=pk,
    )
    if borrow_req.borrower != request.user:
        raise PermissionDenied('Only the borrower can request an extension.')

    if borrow_req.status != BorrowRequest.Status.APPROVED:
        messages.error(request, 'Extensions can only be requested for approved loans.')
        return redirect('/dashboard/?tab=outgoing')

    if borrow_req.extensions.filter(status=LoanExtension.Status.PENDING).exists():
        messages.warning(request, 'There is already a pending extension for this request.')
        return redirect('/dashboard/?tab=outgoing')

    form = LoanExtensionForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'Please provide a valid extension due date.')
        return redirect('/dashboard/?tab=outgoing')

    new_due = form.cleaned_data['requested_due_date']
    today = timezone.localdate()

    if new_due <= borrow_req.due_date:
        messages.error(request, 'Requested due date must be after the current due date.')
        return redirect('/dashboard/?tab=outgoing')
    if new_due < today:
        messages.error(request, 'Requested due date cannot be in the past.')
        return redirect('/dashboard/?tab=outgoing')
    if new_due > borrow_req.due_date + timedelta(days=14):
        messages.error(request, 'Extensions can be at most 14 days beyond the current due date.')
        return redirect('/dashboard/?tab=outgoing')

    overlap_start = borrow_req.due_date + timedelta(days=1)
    if borrow_req.item.has_overlapping_approved_request(
        overlap_start, new_due, exclude_pk=borrow_req.pk
    ):
        messages.error(
            request,
            "This item is booked right after your current due date, so it can't be extended.",
        )
        return redirect('/dashboard/?tab=outgoing')

    ext = form.save(commit=False)
    ext.borrow_request = borrow_req
    ext.save()
    notify_extension_requested(ext)
    messages.success(request, f'Extension requested until {new_due.strftime("%b %d, %Y")}.')
    return redirect('/dashboard/?tab=outgoing')


@login_required
@require_POST
def cancel_extension(request, pk):
    """Allow the borrower to cancel their own Pending extension."""
    ext = get_object_or_404(
        LoanExtension.objects.select_related('borrow_request', 'borrow_request__borrower'),
        pk=pk,
    )
    if ext.borrow_request.borrower != request.user:
        raise PermissionDenied('Only the borrower can cancel this extension.')

    if ext.status != LoanExtension.Status.PENDING:
        messages.error(request, 'Only pending extensions can be cancelled.')
    else:
        ext.status = LoanExtension.Status.CANCELLED
        ext.decided_at = timezone.now()
        ext.save()
        messages.info(request, 'Extension request cancelled.')

    return redirect('/dashboard/?tab=outgoing')


@login_required
@require_POST
def extension_action(request, pk, action):
    """Owner-only Approve or Decline for a Pending LoanExtension."""
    ext_lookup = get_object_or_404(
        LoanExtension.objects.select_related('borrow_request', 'borrow_request__item'),
        pk=pk,
    )
    if ext_lookup.borrow_request.item.owner != request.user:
        raise PermissionDenied('Only the item owner can manage extension requests.')

    if action not in ('approve', 'decline'):
        messages.error(request, 'Unknown extension action.')
        return redirect('dashboard')

    try:
        with transaction.atomic():
            # Lock Item first, then LoanExtension and BorrowRequest
            item = Item.objects.select_for_update().get(pk=ext_lookup.borrow_request.item_id)
            ext = LoanExtension.objects.select_for_update().get(pk=ext_lookup.pk)
            borrow_req = BorrowRequest.objects.select_for_update().get(pk=ext.borrow_request_id)

            if ext.status != LoanExtension.Status.PENDING:
                messages.info(request, 'This extension request has already been processed.')
                return redirect('dashboard')

            if action == 'decline':
                ext.status = LoanExtension.Status.DECLINED
                ext.decided_at = timezone.now()
                ext.save()
                notify_extension_declined(ext)
                messages.info(request, 'Extension request declined.')
                return redirect('dashboard')

            if borrow_req.status != BorrowRequest.Status.APPROVED:
                messages.error(request, 'Cannot approve: the borrow request is no longer active.')
                return redirect('dashboard')

            overlap_start = borrow_req.due_date + timedelta(days=1)
            if item.has_overlapping_approved_request(
                overlap_start, ext.requested_due_date, exclude_pk=borrow_req.pk
            ):
                messages.error(request, 'Cannot approve: the item is booked on those dates.')
                return redirect('dashboard')

            old_due_date = borrow_req.due_date
            borrow_req.due_date = ext.requested_due_date
            borrow_req.save()
            ext.status = LoanExtension.Status.APPROVED
            ext.decided_at = timezone.now()
            ext.save()
            notify_extension_approved(ext, old_due_date)
            messages.success(
                request,
                f'Extension approved! New due date is {borrow_req.due_date.strftime("%b %d, %Y")}.',
            )
    except OperationalError:
        messages.error(request, 'The database is temporarily busy. Please try again in a moment.')

    return redirect('dashboard')


@login_required
def dashboard(request):
    """Two-tab dashboard: incoming requests for my items, and my outgoing borrow requests."""
    active_tab = request.GET.get('tab', 'incoming')
    if active_tab not in ('incoming', 'outgoing'):
        active_tab = 'incoming'

    incoming_requests = (
        BorrowRequest.objects.filter(item__owner=request.user)
        .select_related('item', 'borrower', 'borrower__profile')
        .prefetch_related('extensions')
    )
    outgoing_requests = (
        BorrowRequest.objects.filter(borrower=request.user)
        .select_related('item', 'item__owner', 'item__owner__profile')
        .prefetch_related('extensions')
    )

    overdue_incoming_count = sum(1 for r in incoming_requests if r.is_overdue)
    overdue_outgoing_count = sum(1 for r in outgoing_requests if r.is_overdue)

    return render(
        request,
        'items/dashboard.html',
        {
            'active_tab': active_tab,
            'incoming_requests': incoming_requests,
            'outgoing_requests': outgoing_requests,
            'overdue_incoming_count': overdue_incoming_count,
            'overdue_outgoing_count': overdue_outgoing_count,
        },
    )


@login_required
@require_POST
@transaction.atomic
def request_action(request, pk, action):
    """Approve, decline, or mark returned for a borrow request (owner only)."""
    borrow_req = get_object_or_404(
        BorrowRequest.objects.select_related('item', 'borrower'),
        pk=pk,
    )
    item = Item.objects.select_for_update().get(pk=borrow_req.item_id)

    if item.owner != request.user:
        raise PermissionDenied('Only the item owner can manage this request.')

    if action == 'approve':
        if borrow_req.status != BorrowRequest.Status.PENDING:
            messages.error(request, 'Only pending requests can be approved.')
        elif item.has_overlapping_approved_request(
            borrow_req.requested_from,
            borrow_req.due_date,
            exclude_pk=borrow_req.pk,
        ):
            messages.error(
                request,
                f'Cannot approve: "{item.title}" already has an approved request overlapping those dates.',
            )
        else:
            borrow_req.status = BorrowRequest.Status.APPROVED
            borrow_req.save()
            item.is_available = False
            item.save()
            notify_request_approved(borrow_req)
            messages.success(
                request,
                f'Approved request from {borrow_req.borrower.username}. Your contact info is now visible to them.',
            )
    elif action == 'decline':
        if borrow_req.status != BorrowRequest.Status.PENDING:
            messages.error(request, 'Only pending requests can be declined.')
        else:
            borrow_req.status = BorrowRequest.Status.DECLINED
            borrow_req.save()
            notify_request_declined(borrow_req)
            messages.info(request, f'Declined request from {borrow_req.borrower.username}.')
    elif action == 'return':
        if borrow_req.status != BorrowRequest.Status.APPROVED:
            messages.error(request, 'Only approved requests can be marked as returned.')
        else:
            today = timezone.localdate()
            borrow_req.status = BorrowRequest.Status.RETURNED
            borrow_req.returned_at = today
            borrow_req.save()

            has_other_active = item.borrow_requests.filter(
                status=BorrowRequest.Status.APPROVED,
            ).exists()
            item.is_available = not has_other_active
            item.save()
            borrow_req.extensions.filter(status=LoanExtension.Status.PENDING).update(
                status=LoanExtension.Status.CANCELLED,
                decided_at=timezone.now(),
            )
            notify_request_returned(borrow_req)

            if today <= borrow_req.due_date:
                messages.success(request, f'"{item.title}" marked returned on time!')
            else:
                messages.warning(request, f'"{item.title}" marked returned (past due date).')
    else:
        messages.error(request, 'Unknown action.')

    return redirect('dashboard')


@login_required
@require_POST
def rate_borrower(request, pk):
    """Allow item owner to rate the borrower 1-5 stars after return."""
    borrow_req = get_object_or_404(BorrowRequest.objects.select_related('item', 'borrower'), pk=pk)
    if borrow_req.item.owner != request.user:
        raise PermissionDenied('Only the item owner can rate this borrower.')

    if borrow_req.status != BorrowRequest.Status.RETURNED:
        messages.error(request, 'You can only rate a borrower after the item is returned.')
        return redirect('dashboard')

    form = BorrowerRatingForm(request.POST, instance=borrow_req)
    if form.is_valid():
        form.save()
        messages.success(request, f'Saved your rating for {borrow_req.borrower.username}.')
    else:
        messages.error(request, 'Please select a valid rating between 1 and 5.')

    return redirect('dashboard')


def signup_view(request):
    """Register a new user with neighbourhood area and phone."""
    if request.user.is_authenticated:
        return redirect('item_list')

    if request.method == 'POST':
        form = SignupForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f'Welcome to ShareHub, {user.username}!')
            return redirect('item_list')
    else:
        form = SignupForm()

    return render(request, 'registration/signup.html', {'form': form})


@login_required
def profile_view(request):
    """View reliability stats and update neighbourhood area and phone."""
    profile = request.user.profile
    if request.method == 'POST':
        form = ProfileForm(request.POST, instance=profile)
        if form.is_valid():
            form.save()
            messages.success(request, 'Profile updated.')
            return redirect('profile')
    else:
        form = ProfileForm(instance=profile)

    return render(
        request,
        'items/profile.html',
        {
            'form': form,
            'profile': profile,
            'owned_count': request.user.owned_items.count(),
        },
    )


@login_required
def report_issue(request):
    """Allow a logged-in member to report an issue linked to an item and/or borrow request."""
    item = None
    borrow_req = None

    item_id = request.POST.get('item_id') or request.GET.get('item')
    req_id = request.POST.get('request_id') or request.GET.get('request')

    if req_id:
        borrow_req = get_object_or_404(BorrowRequest.objects.select_related('item'), pk=req_id)
        item = borrow_req.item
    elif item_id:
        item = get_object_or_404(Item, pk=item_id)

    if request.method == 'POST':
        form = IssueForm(request.POST)
        if form.is_valid():
            issue = form.save(commit=False)
            issue.reporter = request.user
            issue.item = item
            issue.borrow_request = borrow_req
            issue.save()
            messages.success(request, 'Your issue has been reported to your Community Manager.')
            return redirect('my_reports')
    else:
        form = IssueForm()

    return render(
        request,
        'items/report_issue.html',
        {
            'form': form,
            'item': item,
            'borrow_req': borrow_req,
        },
    )


@login_required
def my_reports(request):
    """Show issues reported by the logged-in user, their status, and manager notes."""
    issues = (
        Issue.objects.filter(reporter=request.user)
        .select_related('item', 'borrow_request', 'resolved_by')
    )
    return render(request, 'items/my_reports.html', {'issues': issues})


@manager_required
def manager_dashboard(request):
    """Community Manager dashboard scoped to the manager's managed_area."""
    managed_area = request.user.profile.managed_area.strip()
    today = timezone.localdate()

    if managed_area:
        area_issues = Issue.objects.filter(area__iexact=managed_area)
        area_loans = BorrowRequest.objects.filter(
            item__area__iexact=managed_area,
            status=BorrowRequest.Status.APPROVED,
        )
    else:
        area_issues = Issue.objects.none()
        area_loans = BorrowRequest.objects.none()

    open_count = area_issues.filter(status=Issue.Status.OPEN).count()
    in_progress_count = area_issues.filter(status=Issue.Status.IN_PROGRESS).count()
    resolved_count = area_issues.filter(status=Issue.Status.RESOLVED).count()
    active_loans_count = area_loans.count()
    overdue_loans = area_loans.filter(due_date__lt=today).select_related(
        'item', 'item__owner', 'borrower', 'borrower__profile'
    )
    overdue_loans_count = overdue_loans.count()

    status_filter = request.GET.get('status', '').strip()
    category_filter = request.GET.get('category', '').strip()
    filtered_issues = area_issues.select_related('reporter', 'item', 'resolved_by')
    if status_filter:
        filtered_issues = filtered_issues.filter(status=status_filter)
    if category_filter:
        filtered_issues = filtered_issues.filter(category=category_filter)

    return render(
        request,
        'items/manager_dashboard.html',
        {
            'managed_area': managed_area,
            'open_count': open_count,
            'in_progress_count': in_progress_count,
            'resolved_count': resolved_count,
            'active_loans_count': active_loans_count,
            'overdue_loans_count': overdue_loans_count,
            'overdue_loans': overdue_loans,
            'issues': filtered_issues,
            'status_filter': status_filter,
            'category_filter': category_filter,
            'statuses': Issue.Status.choices,
            'categories': Issue.Category.choices,
        },
    )


def _check_manager_issue_area(request, issue):
    managed_area = request.user.profile.managed_area.strip().lower()
    if not managed_area or issue.area.strip().lower() != managed_area:
        raise PermissionDenied('This issue is outside your managed area.')


@manager_required
def manager_issue_detail(request, pk):
    """View an issue in the manager's area."""
    issue = get_object_or_404(
        Issue.objects.select_related('reporter', 'item', 'borrow_request', 'resolved_by'),
        pk=pk,
    )
    _check_manager_issue_area(request, issue)
    return render(
        request,
        'items/manager_issue_detail.html',
        {
            'issue': issue,
            'statuses': Issue.Status.choices,
        },
    )


@manager_required
@require_POST
def manager_issue_update(request, pk):
    """Update issue status and manager note (POST-only, scoped to managed_area)."""
    issue = get_object_or_404(Issue.objects.select_related('reporter'), pk=pk)
    _check_manager_issue_area(request, issue)

    new_status = request.POST.get('status', '').strip()
    manager_note = request.POST.get('manager_note', '').strip()

    valid_statuses = {choice[0] for choice in Issue.Status.choices}
    if new_status not in valid_statuses:
        messages.error(request, 'Invalid status selected.')
        return redirect('manager_issue_detail', pk=issue.pk)

    issue.status = new_status
    issue.manager_note = manager_note
    if new_status == Issue.Status.RESOLVED:
        issue.resolved_by = request.user
        issue.resolved_at = timezone.now()
        issue.save()
        notify_issue_resolved(issue)
    else:
        issue.resolved_by = None
        issue.resolved_at = None
        issue.save()

    messages.success(request, f'Issue #{issue.pk} updated to {issue.status}.')
    return redirect('manager_issue_detail', pk=issue.pk)


def board_list(request):
    """List Open ItemWanted posts with search, category/area filters, pagination, and My requests."""
    query = request.GET.get('q', '').strip()
    category = request.GET.get('category', '').strip()
    area = request.GET.get('area', '').strip()

    posts = (
        ItemWanted.objects.filter(status=ItemWanted.Status.OPEN)
        .select_related('requester', 'requester__profile')
        .order_by('-created_at', '-id')
    )
    if query:
        posts = posts.filter(title__icontains=query)
    if category:
        posts = posts.filter(category=category)
    if area:
        posts = posts.filter(area__iexact=area)

    paginator = Paginator(posts, 12)
    page_obj = paginator.get_page(request.GET.get('page'))

    areas = (
        ItemWanted.objects.filter(status=ItemWanted.Status.OPEN)
        .exclude(area='')
        .values_list('area', flat=True)
        .distinct()
        .order_by('area')
    )

    my_posts = (
        ItemWanted.objects.filter(requester=request.user).order_by('-created_at', '-id')
        if request.user.is_authenticated
        else ItemWanted.objects.none()
    )

    return render(
        request,
        'items/board_list.html',
        {
            'posts': page_obj,
            'page_obj': page_obj,
            'my_posts': my_posts,
            'query': query,
            'selected_category': category,
            'selected_area': area,
            'categories': Item.Category.choices,
            'areas': areas,
        },
    )


@login_required
def board_create(request):
    """Create a new ItemWanted post."""
    if request.method == 'POST':
        form = ItemWantedForm(request.POST)
        if form.is_valid():
            post = form.save(commit=False)
            post.requester = request.user
            post.save()
            messages.success(request, f'Posted "{post.title}" to the Request Board.')
            return redirect('board_detail', pk=post.pk)
    else:
        initial = {}
        if hasattr(request.user, 'profile') and request.user.profile.area:
            initial['area'] = request.user.profile.area
        form = ItemWantedForm(initial=initial)

    return render(request, 'items/board_form.html', {'form': form})


def board_detail(request, pk):
    """Show an ItemWanted post, its offers, and allow neighbours to make one offer."""
    post = get_object_or_404(
        ItemWanted.objects.select_related('requester', 'requester__profile'),
        pk=pk,
    )
    offers = post.offers.select_related('offered_by', 'offered_by__profile', 'item')

    user_offer = None
    if request.user.is_authenticated:
        user_offer = post.offers.filter(offered_by=request.user).first()

    form = None
    if request.method == 'POST':
        if not request.user.is_authenticated:
            return redirect('login')
        if post.requester == request.user:
            raise PermissionDenied('You cannot make an offer on your own request.')
        if post.status != ItemWanted.Status.OPEN:
            messages.error(request, 'This request is no longer open for offers.')
            return redirect('board_detail', pk=post.pk)
        if user_offer is not None:
            messages.warning(request, 'You have already made an offer on this request.')
            return redirect('board_detail', pk=post.pk)

        form = WantedOfferForm(request.POST, user=request.user)
        if form.is_valid():
            offer = form.save(commit=False)
            offer.wanted = post
            offer.offered_by = request.user
            offer.save()
            notify_wanted_offer(offer)
            messages.success(request, 'Your offer has been sent!')
            return redirect('board_detail', pk=post.pk)
    elif request.user.is_authenticated and post.requester != request.user and user_offer is None:
        form = WantedOfferForm(user=request.user)

    return render(
        request,
        'items/board_detail.html',
        {
            'post': post,
            'offers': offers,
            'user_offer': user_offer,
            'form': form,
        },
    )


@login_required
@require_POST
def board_status_action(request, pk, action):
    """Allow requester to mark an ItemWanted post Fulfilled or Closed (POST-only)."""
    post = get_object_or_404(ItemWanted, pk=pk)
    if post.requester != request.user:
        raise PermissionDenied('Only the requester can update this post.')

    if action == 'fulfill':
        post.status = ItemWanted.Status.FULFILLED
        post.save()
        messages.success(request, f'Marked "{post.title}" as fulfilled.')
    elif action == 'close':
        post.status = ItemWanted.Status.CLOSED
        post.save()
        messages.info(request, f'Closed "{post.title}".')
    else:
        messages.error(request, 'Unknown action.')

    return redirect('board_detail', pk=post.pk)
