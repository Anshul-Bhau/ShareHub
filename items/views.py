from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render

from .forms import ItemForm, ProfileForm, SignupForm
from .models import Item


def item_list(request):
    """Browse items with search by title/description and filters by category and area."""
    query = request.GET.get('q', '').strip()
    category = request.GET.get('category', '').strip()
    area = request.GET.get('area', '').strip()

    items = Item.objects.select_related('owner', 'owner__profile')
    if query:
        items = items.filter(Q(title__icontains=query) | Q(description__icontains=query))
    if category:
        items = items.filter(category=category)
    if area:
        items = items.filter(area__iexact=area)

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
            'items': items,
            'query': query,
            'selected_category': category,
            'selected_area': area,
            'categories': Item.Category.choices,
            'areas': areas,
        },
    )


def item_detail(request, pk):
    """View item details."""
    item = get_object_or_404(Item.objects.select_related('owner', 'owner__profile'), pk=pk)
    return render(request, 'items/item_detail.html', {'item': item})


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
        return HttpResponseForbidden('Only the item owner can edit this listing.')

    if request.method == 'POST':
        form = ItemForm(request.POST, request.FILES, instance=item)
        if form.is_valid():
            form.save()
            messages.success(request, f'Updated "{item.title}".')
            return redirect('item_detail', pk=item.pk)
    else:
        form = ItemForm(instance=item)

    return render(request, 'items/item_form.html', {'form': form, 'item': item, 'is_edit': True})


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
