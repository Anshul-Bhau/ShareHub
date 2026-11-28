from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import BorrowerRatingForm, BorrowRequestForm, IssueForm, ItemForm, ProfileForm, SignupForm
from .models import BorrowRequest, Issue, Item
from .notifications import (
    notify_new_request,
    notify_request_approved,
    notify_request_declined,
    notify_request_returned,
)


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
def dashboard(request):
    """Two-tab dashboard: incoming requests for my items, and my outgoing borrow requests."""
    active_tab = request.GET.get('tab', 'incoming')
    if active_tab not in ('incoming', 'outgoing'):
        active_tab = 'incoming'

    incoming_requests = (
        BorrowRequest.objects.filter(item__owner=request.user)
        .select_related('item', 'borrower', 'borrower__profile')
    )
    outgoing_requests = (
        BorrowRequest.objects.filter(borrower=request.user)
        .select_related('item', 'item__owner', 'item__owner__profile')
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
