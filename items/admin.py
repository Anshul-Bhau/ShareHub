from django.contrib import admin
from .models import BorrowRequest, Issue, Item, ItemWanted, LoanExtension, Profile, WantedOffer


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'area', 'phone', 'role', 'managed_area')
    list_filter = ('role', 'area', 'managed_area')
    search_fields = ('user__username', 'area', 'phone', 'managed_area')


@admin.register(Item)
class ItemAdmin(admin.ModelAdmin):
    list_display = ('title', 'owner', 'category', 'condition', 'area', 'is_available', 'created_at')
    list_filter = ('category', 'condition', 'is_available', 'area')
    search_fields = ('title', 'description', 'owner__username', 'area')


@admin.register(BorrowRequest)
class BorrowRequestAdmin(admin.ModelAdmin):
    list_display = ('item', 'borrower', 'status', 'requested_from', 'due_date', 'returned_at', 'created_at')
    list_filter = ('status', 'requested_from', 'due_date')
    search_fields = ('item__title', 'borrower__username', 'message')


@admin.register(Issue)
class IssueAdmin(admin.ModelAdmin):
    list_display = ('category', 'reporter', 'item', 'area', 'status', 'resolved_by', 'created_at')
    list_filter = ('status', 'category', 'area')
    search_fields = ('description', 'manager_note', 'reporter__username', 'item__title', 'area')


@admin.register(ItemWanted)
class ItemWantedAdmin(admin.ModelAdmin):
    list_display = ('title', 'requester', 'category', 'area', 'needed_from', 'needed_until', 'status', 'created_at')
    list_filter = ('status', 'category', 'area')
    search_fields = ('title', 'description', 'requester__username', 'area')


@admin.register(WantedOffer)
class WantedOfferAdmin(admin.ModelAdmin):
    list_display = ('wanted', 'offered_by', 'item', 'created_at')
    search_fields = ('wanted__title', 'offered_by__username', 'message')


@admin.register(LoanExtension)
class LoanExtensionAdmin(admin.ModelAdmin):
    list_display = ('borrow_request', 'requested_due_date', 'status', 'created_at', 'decided_at')
    list_filter = ('status', 'requested_due_date')
    search_fields = ('borrow_request__item__title', 'borrow_request__borrower__username', 'reason')
