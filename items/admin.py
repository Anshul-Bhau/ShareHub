from django.contrib import admin
from .models import Profile


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'area', 'phone')
    search_fields = ('user__username', 'area', 'phone')
