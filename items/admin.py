from django.contrib import admin
from .models import BorrowRequest, Item, Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'area', 'phone')
    search_fields = ('user__username', 'area', 'phone')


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
