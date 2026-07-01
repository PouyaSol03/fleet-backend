from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import AccessGroup, CustomUser, Driver


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin):
    list_display = ('username', 'access_group', 'parent', 'is_active', 'is_staff')
    list_filter = ('access_group', 'is_active', 'is_staff')
    search_fields = ('username', 'first_name', 'last_name', 'phone', 'national_code')
    fieldsets = (
        (None, {'fields': ('username', 'password')}),
        ('Personal info', {'fields': ('first_name', 'last_name', 'phone', 'national_code')}),
        ('Fleet access', {'fields': ('access_group', 'parent')}),
        ('Permissions', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')}),
        ('Important dates', {'fields': ('last_login', 'date_joined')}),
    )
    add_fieldsets = (
        (
            None,
            {
                'classes': ('wide',),
                'fields': (
                    'username',
                    'password1',
                    'password2',
                    'access_group',
                    'parent',
                    'phone',
                    'national_code',
                ),
            },
        ),
    )


@admin.register(Driver)
class DriverAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'status', 'phone', 'user', 'created_by', 'start_date', 'score')
    list_filter = ('status',)
    search_fields = ('name', 'phone', 'user__username')


@admin.register(AccessGroup)
class AccessGroupAdmin(admin.ModelAdmin):
    list_display = ('id', 'name', 'code', 'parent', 'is_default', 'is_active', 'created_by')
    list_filter = ('is_default', 'is_active')
    search_fields = ('name', 'code')
