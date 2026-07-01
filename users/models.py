# /users/models.py 
from collections import deque
from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone
from django.core.validators import MinValueValidator, MaxValueValidator

from .access import get_user_type, is_driver_user
from .constants import (
    ALL_PERMISSION_CODES,
    DRIVER_AUTHORITY,
    DRIVER_PERMISSION_CODES,
    SUPERADMIN_AUTHORITY,
    USER_AUTHORITY,
)


class DriverStatus(models.TextChoices):
    ACTIVE = 'active', 'Active'
    INACTIVE = 'inactive', 'Inactive'


USER_TYPE_LABELS = {
    SUPERADMIN_AUTHORITY: 'ابرمدیر',
    USER_AUTHORITY: 'کاربر',
    DRIVER_AUTHORITY: 'راننده',
}


def get_driver_profile_values(user):
    return {
        'name': (user.get_full_name() or user.username or '').strip(),
        'phone': user.phone or '',
    }


class CustomUser(AbstractUser):
    phone = models.CharField(max_length=15, unique=True, null=True, blank=True)
    national_code = models.CharField(max_length=10, unique=True, null=True, blank=True)
    access_group = models.ForeignKey(
        'users.AccessGroup',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='users',
    )
    parent = models.ForeignKey(
        'self',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='children',
    )

    class Meta:
        ordering = ['id']

    def __str__(self):
        return self.get_full_name() or self.username

    @property
    def user_type(self):
        return get_user_type(self)

    @property
    def user_type_label(self):
        return USER_TYPE_LABELS.get(self.user_type, USER_TYPE_LABELS[USER_AUTHORITY])

    @property
    def is_driver(self):
        return is_driver_user(self)

    @property
    def authority(self):
        if self.is_superuser:
            return [SUPERADMIN_AUTHORITY]
        if self.access_group_id:
            return [self.access_group.code]
        if self.is_driver:
            return [DRIVER_AUTHORITY]
        return [USER_AUTHORITY]

    def get_permission_codes(self):
        if self.is_superuser:
            return ALL_PERMISSION_CODES
        if self.access_group_id and self.access_group.is_active:
            return self.access_group.get_permission_codes()
        if self.is_driver:
            return DRIVER_PERMISSION_CODES
        return []

    def has_permission_code(self, permission_code: str) -> bool:
        return permission_code in self.get_permission_codes()

    def get_manageable_access_group_ids(self, include_self: bool = True):
        if self.is_superuser:
            return None
        actor_codes = set(self.get_permission_codes())
        if not actor_codes:
            return []
        manageable_ids = []
        for access_group in AccessGroup.objects.all():
            if set(access_group.get_permission_codes()).issubset(actor_codes):
                manageable_ids.append(access_group.id)
        return sorted(manageable_ids)

    def can_manage_access_group(self, access_group) -> bool:
        if not access_group:
            return False
        if self.is_superuser:
            return True
        actor_codes = set(self.get_permission_codes())
        if not actor_codes:
            return False
        return set(access_group.get_permission_codes()).issubset(actor_codes)

    def get_subordinate_ids(self, include_self: bool = False):
        ids = set()
        queue = deque([self.pk])

        while queue:
            parent_id = queue.popleft()
            child_ids = list(
                self.__class__.objects.filter(parent_id=parent_id).values_list(
                    'id', flat=True
                )
            )
            for child_id in child_ids:
                if child_id not in ids:
                    ids.add(child_id)
                    queue.append(child_id)

        if include_self and self.pk:
            ids.add(self.pk)

        return sorted(ids)

    def can_access_user(self, other_user) -> bool:
        if not other_user:
            return False
        if self.is_superuser:
            return True
        if self.pk == other_user.pk:
            return True
        return other_user.pk in self.get_subordinate_ids(include_self=False)


class Driver(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='driver_profile',
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='fleet_management_driver_created',
    )
    name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20, blank=True)
    status = models.CharField(
        max_length=12,
        choices=DriverStatus.choices,
        default=DriverStatus.ACTIVE,
    )
    start_date = models.DateField(default=timezone.localdate)
    score = models.DecimalField(
        max_digits=3,
        decimal_places=1,
        default=0,
        validators=[MinValueValidator(0), MaxValueValidator(10)]
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['id']
        db_table = 'fleet_management_driver'

    def __str__(self):
        return self.name

    def sync_from_user(self):
        if not self.user_id:
            return
        values = get_driver_profile_values(self.user)
        self.name = values['name']
        self.phone = values['phone']

    def save(self, *args, **kwargs):
        self.sync_from_user()
        super().save(*args, **kwargs)


@receiver(post_save, sender=CustomUser)
def sync_driver_profile_from_user(sender, instance, **kwargs):
    try:
        driver = instance.driver_profile
    except Driver.DoesNotExist:
        return

    values = get_driver_profile_values(instance)
    if driver.name == values['name'] and driver.phone == values['phone']:
        return

    Driver.objects.filter(pk=driver.pk).update(
        name=values['name'],
        phone=values['phone'],
        updated_at=timezone.now(),
    )


class AccessGroup(models.Model):
    code = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=120, unique=True)
    parent = models.ForeignKey(
        'self',
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='children_groups',
    )
    permission_codes = models.JSONField(default=list, blank=True)
    is_default = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name='users_accessgroup_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return self.name

    def get_permission_codes(self):
        permissions = set(self.permission_codes or [])
        seen_ids = {self.pk}
        parent = self.parent

        while parent and parent.pk not in seen_ids:
            seen_ids.add(parent.pk)
            if parent.is_active:
                permissions.update(parent.permission_codes or [])
            parent = parent.parent

        return sorted(permissions)

    def get_descendant_ids(self, include_self: bool = False):
        ids = set()
        queue = deque([self.pk])

        while queue:
            parent_id = queue.popleft()
            child_ids = list(
                self.__class__.objects.filter(parent_id=parent_id).values_list('id', flat=True)
            )
            for child_id in child_ids:
                if child_id not in ids:
                    ids.add(child_id)
                    queue.append(child_id)

        if include_self and self.pk:
            ids.add(self.pk)

        return sorted(ids)
