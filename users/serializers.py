from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers

from .constants import ALL_PERMISSION_CODES
from .models import AccessGroup, Driver

User = get_user_model()


class AccessGroupSerializer(serializers.ModelSerializer):
    parentId = serializers.PrimaryKeyRelatedField(
        source='parent',
        queryset=AccessGroup.objects.all(),
        required=False,
        allow_null=True,
    )
    parentName = serializers.CharField(source='parent.name', read_only=True)
    permissionCodes = serializers.ListField(
        source='permission_codes',
        child=serializers.CharField(),
        required=False,
    )
    createdById = serializers.IntegerField(source='created_by_id', read_only=True)
    isDefault = serializers.BooleanField(source='is_default', read_only=True)
    isActive = serializers.BooleanField(source='is_active', required=False)
    userCount = serializers.SerializerMethodField(read_only=True)

    class Meta:
        model = AccessGroup
        fields = [
            'id',
            'code',
            'name',
            'parentId',
            'parentName',
            'permissionCodes',
            'isDefault',
            'isActive',
            'createdById',
            'userCount',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['created_at', 'updated_at']

    def get_userCount(self, obj):
        return obj.users.count()

    def validate_permission_codes(self, value):
        cleaned = sorted(set(value or []))
        invalid = [permission for permission in cleaned if permission not in ALL_PERMISSION_CODES]
        if invalid:
            raise serializers.ValidationError(
                f'Invalid permission codes: {", ".join(invalid)}'
            )
        return cleaned

    def validate_parent(self, value):
        if not value:
            return value
        if self.instance and value.pk == self.instance.pk:
            raise serializers.ValidationError('Parent group cannot be the same group.')
        if self.instance and value.pk in self.instance.get_descendant_ids(include_self=False):
            raise serializers.ValidationError('Parent group cannot be one of this group children.')
        return value

    def _get_effective_permission_codes(self, parent, permission_codes):
        permissions = set(permission_codes or [])
        seen_ids = set()

        while parent and parent.pk not in seen_ids:
            seen_ids.add(parent.pk)
            if parent.is_active:
                permissions.update(parent.permission_codes or [])
            parent = parent.parent

        return permissions

    def validate(self, attrs):
        request = self.context.get('request')
        if not request or request.user.is_anonymous:
            return attrs

        parent = attrs.get('parent', getattr(self.instance, 'parent', None))
        permission_codes = attrs.get(
            'permission_codes',
            getattr(self.instance, 'permission_codes', []),
        )
        effective_permission_codes = self._get_effective_permission_codes(
            parent,
            permission_codes,
        )

        if not request.user.is_superuser:
            actor_codes = set(request.user.get_permission_codes())
            if not effective_permission_codes.issubset(actor_codes):
                raise serializers.ValidationError(
                    {
                        'permissionCodes': (
                            'You cannot create an access group with effective permissions outside your own permission scope.'
                        )
                    }
                )
            if self.instance and not request.user.can_manage_access_group(self.instance):
                raise serializers.ValidationError('You cannot edit this access group.')

        return attrs


class AuthUserSerializer(serializers.ModelSerializer):
    userName = serializers.CharField(source='username')
    firstName = serializers.CharField(source='first_name', allow_blank=True)
    lastName = serializers.CharField(source='last_name', allow_blank=True)
    fullName = serializers.SerializerMethodField()
    nationalCode = serializers.CharField(source='national_code', allow_blank=True)
    userType = serializers.CharField(source='user_type', read_only=True)
    userTypeLabel = serializers.CharField(source='user_type_label', read_only=True)
    authority = serializers.SerializerMethodField()
    permissions = serializers.SerializerMethodField()
    avatar = serializers.SerializerMethodField()
    parentId = serializers.PrimaryKeyRelatedField(source='parent', read_only=True)
    accessGroupId = serializers.PrimaryKeyRelatedField(source='access_group', read_only=True)
    accessGroupName = serializers.CharField(source='access_group.name', read_only=True)
    isSuperuser = serializers.BooleanField(source='is_superuser', read_only=True)
    isDriver = serializers.BooleanField(source='is_driver', read_only=True)
    driverScore = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            'id',
            'userName',
            'phone',
            'nationalCode',
            'firstName',
            'lastName',
            'fullName',
            'userType',
            'userTypeLabel',
            'authority',
            'permissions',
            'avatar',
            'parentId',
            'accessGroupId',
            'accessGroupName',
            'isSuperuser',
            'isDriver',
            'driverScore',
            'is_active',
        ]

    def get_fullName(self, obj):
        return obj.get_full_name() or obj.username

    def get_authority(self, obj):
        return obj.authority

    def get_permissions(self, obj):
        return obj.get_permission_codes()

    def get_avatar(self, obj):
        return ''

    def get_driverScore(self, obj):
        try:
            return float(obj.driver_profile.score)
        except Driver.DoesNotExist:
            return None


class SignInSerializer(serializers.Serializer):
    userName = serializers.CharField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class TokenRefreshRequestSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class SignOutSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class AuthSessionSerializer(serializers.Serializer):
    access = serializers.CharField(read_only=True)
    token = serializers.CharField(read_only=True)
    refresh = serializers.CharField(read_only=True)
    user = AuthUserSerializer(read_only=True)


class TokenRefreshResponseSerializer(serializers.Serializer):
    access = serializers.CharField(read_only=True)
    token = serializers.CharField(read_only=True)
    refresh = serializers.CharField(read_only=True, required=False)


class UserSerializer(AuthUserSerializer):
    password = serializers.CharField(write_only=True, required=False, allow_blank=False)
    parentId = serializers.PrimaryKeyRelatedField(
        source='parent',
        queryset=User.objects.all(),
        required=False,
        allow_null=True,
    )
    accessGroupId = serializers.PrimaryKeyRelatedField(
        source='access_group',
        queryset=AccessGroup.objects.filter(is_active=True),
        required=False,
        allow_null=True,
    )
    isSuperuser = serializers.BooleanField(source='is_superuser', required=False)
    parentName = serializers.SerializerMethodField()
    subordinateCount = serializers.SerializerMethodField()
    isActive = serializers.BooleanField(source='is_active', required=False)

    class Meta(AuthUserSerializer.Meta):
        fields = AuthUserSerializer.Meta.fields + [
            'password',
            'parentName',
            'subordinateCount',
            'isActive',
        ]

    def get_parentName(self, obj):
        if obj.parent_id:
            return obj.parent.get_full_name() or obj.parent.username
        return ''

    def get_subordinateCount(self, obj):
        return obj.children.count()

    def validate_parent(self, value):
        request = self.context.get('request')
        if not request or request.user.is_anonymous or value is None:
            return value
        if not request.user.can_access_user(value):
            raise serializers.ValidationError('Selected parent user is outside your access scope.')
        return value

    def validate_access_group(self, value):
        request = self.context.get('request')
        if not request or request.user.is_anonymous or value is None:
            return value
        if self.instance and self.instance.pk == request.user.pk and value != self.instance.access_group:
            raise serializers.ValidationError('You cannot change your own access group.')
        if request.user.is_superuser:
            return value
        if not request.user.can_manage_access_group(value):
            raise serializers.ValidationError('Selected access group is outside your access scope.')
        return value

    def validate_password(self, value):
        validate_password(value)
        return value

    def validate(self, attrs):
        request = self.context.get('request')
        if not request or request.user.is_anonymous:
            return attrs

        parent = attrs.get('parent')
        is_superuser = attrs.get(
            'is_superuser',
            getattr(self.instance, 'is_superuser', False),
        )

        if self.instance and self.instance.pk == request.user.pk and not is_superuser:
            raise serializers.ValidationError(
                {'isSuperuser': 'You cannot remove your own superadmin access.'}
            )

        if is_superuser and not request.user.is_superuser:
            raise serializers.ValidationError(
                {'isSuperuser': 'Only superadmins can assign superadmin access.'}
            )

        if not self.instance and parent is None and not request.user.is_superuser:
            attrs['parent'] = request.user
            parent = request.user

        if is_superuser:
            attrs['access_group'] = None

        return attrs

    def create(self, validated_data):
        password = validated_data.pop('password', None)
        if validated_data.get('is_superuser'):
            validated_data['is_staff'] = True
        user = User(**validated_data)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        if 'is_superuser' in validated_data:
            validated_data['is_staff'] = validated_data['is_superuser']
        for attr, value in validated_data.items():
            setattr(instance, attr, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance


class DriverSerializer(serializers.ModelSerializer):
    startDate = serializers.DateField(source='start_date')
    score = serializers.FloatField()
    name = serializers.CharField(required=False, allow_blank=True)
    phone = serializers.CharField(required=False, allow_blank=True)
    userId = serializers.PrimaryKeyRelatedField(
        source='user',
        queryset=User.objects.all(),
        required=False,
        allow_null=True,
    )
    userName = serializers.CharField(source='user.username', read_only=True)
    accessGroupId = serializers.PrimaryKeyRelatedField(
        queryset=AccessGroup.objects.filter(is_active=True),
        required=False,
        allow_null=True,
        write_only=True,
    )

    class Meta:
        model = Driver
        fields = [
            'id',
            'userId',
            'accessGroupId',
            'userName',
            'name',
            'status',
            'phone',
            'startDate',
            'score',
        ]

    def validate_userId(self, value):
        if value is None:
            return value
        if value.is_superuser:
            raise serializers.ValidationError('Superadmin accounts cannot be linked as drivers.')
        linked_driver = getattr(value, 'driver_profile', None)
        if linked_driver and (self.instance is None or linked_driver.pk != self.instance.pk):
            raise serializers.ValidationError('Selected user is already linked to another driver.')
        return value

    def validate_accessGroupId(self, value):
        if value is None:
            return value
        request = self.context.get('request')
        if request and not request.user.is_superuser and not request.user.can_manage_access_group(value):
            raise serializers.ValidationError('Selected access group is outside your access scope.')
        return value

    def validate(self, attrs):
        user = attrs.get('user', getattr(self.instance, 'user', None))
        name = attrs.get('name', getattr(self.instance, 'name', ''))
        access_group_provided = 'accessGroupId' in attrs
        current_user = getattr(self.instance, 'user', None)
        user_changed = 'user' in attrs and user != current_user
        if user is None and not str(name or '').strip():
            raise serializers.ValidationError(
                {'name': 'Driver name is required when no user account is linked.'}
            )
        if user is not None and access_group_provided and attrs.get('accessGroupId') is None:
            raise serializers.ValidationError(
                {'accessGroupId': 'Access group is required for linked driver users.'}
            )
        if user is not None and (self.instance is None or user_changed) and not attrs.get('accessGroupId'):
            raise serializers.ValidationError(
                {'accessGroupId': 'Access group is required for linked driver users.'}
            )
        return attrs

    def _apply_user_access_group(self, user, access_group):
        if user is None:
            return
        user.access_group = access_group
        user.save(update_fields=['access_group'])

    def create(self, validated_data):
        access_group = validated_data.pop('accessGroupId', None)
        driver = super().create(validated_data)
        self._apply_user_access_group(driver.user, access_group)
        return driver

    def update(self, instance, validated_data):
        access_group_provided = 'accessGroupId' in validated_data
        access_group = validated_data.pop('accessGroupId', None)
        driver = super().update(instance, validated_data)
        if access_group_provided:
            self._apply_user_access_group(driver.user, access_group)
        return driver


class BootstrapStatusResponseSerializer(serializers.Serializer):
    requiresSetup = serializers.BooleanField()


class MessageResponseSerializer(serializers.Serializer):
    message = serializers.CharField()


class RefreshFieldErrorResponseSerializer(serializers.Serializer):
    refresh = serializers.ListField(child=serializers.CharField())


class PermissionCodesResponseSerializer(serializers.Serializer):
    permissionCodes = serializers.ListField(child=serializers.CharField())


class DashboardCardSerializer(serializers.Serializer):
    key = serializers.CharField()
    value = serializers.IntegerField()


class DashboardDriverCardSerializer(serializers.Serializer):
    key = serializers.CharField()
    value = serializers.IntegerField()
    percent = serializers.FloatField()


class DashboardFuelCardSerializer(serializers.Serializer):
    key = serializers.CharField(required=False)
    title = serializers.CharField()
    desc = serializers.CharField()
    price = serializers.IntegerField()
    percent = serializers.FloatField()
    defaultValue = serializers.CharField()


class DashboardChartDetailSerializer(serializers.Serializer):
    key = serializers.CharField()
    value = serializers.IntegerField()
    unit = serializers.CharField()


class DashboardChartSerializer(serializers.Serializer):
    categories = serializers.ListField(child=serializers.CharField())
    income = serializers.ListField(child=serializers.IntegerField())
    cost = serializers.ListField(child=serializers.IntegerField())
    details = DashboardChartDetailSerializer(many=True)
    title = serializers.CharField(required=False)
    subtitle = serializers.CharField(required=False)
    incomeLabel = serializers.CharField(required=False)
    costLabel = serializers.CharField(required=False)
    activeKey = serializers.CharField(required=False)
    period = serializers.CharField(required=False)


class DashboardSummaryResponseSerializer(serializers.Serializer):
    cards = DashboardCardSerializer(many=True)
    driverCards = DashboardDriverCardSerializer(many=True)
    fuelCards = DashboardFuelCardSerializer(many=True)
    chart = DashboardChartSerializer()
    announcements = serializers.ListField(child=serializers.CharField())
