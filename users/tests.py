from unittest.mock import patch

from django.contrib.auth import get_user_model
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from users.constants import ALL_PERMISSION_CODES
from users.models import AccessGroup, Driver
from users.serializers import DriverSerializer
from missions.models import Mission, MissionStatus, MissionType, MissionVehicleType
from vehicle.models import TraccarConfig, Vehicle, VehicleGroup, VehicleInspection, VehicleTracking, VehicleType

User = get_user_model()


class DriverUserSyncTests(APITestCase):
    def test_linked_driver_uses_user_full_name_and_phone(self):
        driver_group = AccessGroup.objects.create(
            code='driver-access',
            name='Driver access',
            permission_codes=[],
        )
        driver_user = User.objects.create_user(
            username='driver-link',
            password='123Qwe',
            first_name='Ali',
            last_name='Rezaei',
            phone='09120000001',
        )

        serializer = DriverSerializer(
            data={
                'userId': driver_user.pk,
                'name': 'Wrong Name',
                'phone': '09999999999',
                'status': 'active',
                'startDate': '2026-01-01',
                'score': 4.5,
                'accessGroupId': driver_group.pk,
            }
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)
        driver = serializer.save()
        driver_user.refresh_from_db()
        self.assertEqual(driver.name, 'Ali Rezaei')
        self.assertEqual(driver.phone, '09120000001')
        self.assertEqual(driver_user.access_group, driver_group)

    def test_manual_driver_syncs_when_later_linked_to_user(self):
        driver_group = AccessGroup.objects.create(
            code='driver-later-access',
            name='Driver later access',
            permission_codes=[],
        )
        driver = Driver.objects.create(
            name='Manual Driver',
            phone='09121111111',
            status='active',
        )
        driver_user = User.objects.create_user(
            username='driver-later',
            password='123Qwe',
            first_name='Sara',
            last_name='Ahmadi',
            phone='09122222222',
        )

        serializer = DriverSerializer(
            instance=driver,
            data={
                'userId': driver_user.pk,
                'name': 'Manual Driver',
                'phone': '09121111111',
                'status': 'active',
                'startDate': str(driver.start_date),
                'score': 5,
                'accessGroupId': driver_group.pk,
            },
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)
        updated = serializer.save()
        driver_user.refresh_from_db()
        self.assertEqual(updated.user, driver_user)
        self.assertEqual(updated.name, 'Sara Ahmadi')
        self.assertEqual(updated.phone, '09122222222')
        self.assertEqual(driver_user.access_group, driver_group)

    def test_linking_driver_replaces_previous_user_access_group(self):
        old_group = AccessGroup.objects.create(
            code='old-driver-access',
            name='Old driver access',
            permission_codes=[],
        )
        new_group = AccessGroup.objects.create(
            code='new-driver-access',
            name='New driver access',
            permission_codes=[],
        )
        driver_user = User.objects.create_user(
            username='driver-replace-group',
            password='123Qwe',
            first_name='Reza',
            last_name='Karimi',
            phone='09125555555',
            access_group=old_group,
        )

        serializer = DriverSerializer(
            data={
                'userId': driver_user.pk,
                'name': '',
                'phone': '',
                'status': 'active',
                'startDate': '2026-01-01',
                'score': 6,
                'accessGroupId': new_group.pk,
            }
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)
        serializer.save()
        driver_user.refresh_from_db()
        self.assertEqual(driver_user.access_group, new_group)

    def test_driver_profile_syncs_when_linked_user_profile_changes(self):
        driver_user = User.objects.create_user(
            username='driver-update',
            password='123Qwe',
            first_name='Old',
            last_name='Name',
            phone='09123333333',
        )
        driver = Driver.objects.create(
            user=driver_user,
            name='Old Name',
            phone='09123333333',
            status='active',
        )

        driver_user.first_name = 'New'
        driver_user.last_name = 'Person'
        driver_user.phone = '09124444444'
        driver_user.save()

        driver.refresh_from_db()
        self.assertEqual(driver.name, 'New Person')
        self.assertEqual(driver.phone, '09124444444')

    def test_linked_driver_can_be_partially_updated_without_access_group(self):
        driver_group = AccessGroup.objects.create(
            code='driver-partial-access',
            name='Driver partial access',
            permission_codes=[],
        )
        driver_user = User.objects.create_user(
            username='driver-partial',
            password='123Qwe',
            access_group=driver_group,
        )
        driver = Driver.objects.create(
            user=driver_user,
            name='Partial Driver',
            status='active',
            score=4,
        )

        serializer = DriverSerializer(
            instance=driver,
            data={'status': 'inactive'},
            partial=True,
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)
        updated = serializer.save()
        driver_user.refresh_from_db()
        self.assertEqual(updated.status, 'inactive')
        self.assertEqual(driver_user.access_group, driver_group)


class BootstrapSignupTests(APITestCase):
    def test_first_owner_signup_creates_superuser_with_profile(self):
        response = self.client.post(
            '/api/users/sign-up/',
            {
                'userName': 'owner',
                'password': 'OwnerPass123!',
                'firstName': 'پویا',
                'lastName': 'سلطانی',
                'phone': '09105631660',
                'nationalCode': '0926522868',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('access', response.data)
        owner = User.objects.get(username='owner')
        self.assertTrue(owner.is_superuser)
        self.assertTrue(owner.is_staff)
        self.assertEqual(owner.first_name, 'پویا')
        self.assertEqual(owner.last_name, 'سلطانی')
        self.assertEqual(owner.phone, '09105631660')
        self.assertEqual(owner.national_code, '0926522868')

        bootstrap_response = self.client.get('/api/users/bootstrap-status/')
        self.assertFalse(bootstrap_response.data['requiresSetup'])


class RolePermissionTests(APITestCase):
    def setUp(self):
        self.client = APIClient()

        self.staff_group = AccessGroup.objects.create(
            code='staff-group',
            name='Staff Group',
            permission_codes=[
                'missions.view',
                'mission_requests.view',
                'mission_requests.create',
            ],
        )
        self.specialist_group = AccessGroup.objects.create(
            code='specialist-group',
            name='Specialist Group',
            parent=self.staff_group,
            permission_codes=[
                'missions.create',
                'missions.update',
                'mission_requests.update',
            ],
        )
        self.manager_group = AccessGroup.objects.create(
            code='manager-group',
            name='Manager Group',
            parent=self.specialist_group,
            permission_codes=[
                'users.view',
                'users.create',
                'vehicles.view',
                'vehicles.update',
                'drivers.view',
                'drivers.create',
                'drivers.update',
                'map.view',
                'system.configure',
            ],
        )
        self.contractor_group = AccessGroup.objects.create(
            code='contractor-group',
            name='Contractor Group',
            permission_codes=[],
        )
        self.inspector_group = AccessGroup.objects.create(
            code='inspector-group',
            name='Inspector Group',
            permission_codes=['inspections.view'],
        )

        self.admin = User.objects.create_user(
            username='admin-test',
            password='123Qwe',
            is_staff=True,
            is_superuser=True,
            access_group=None,
        )
        self.manager = User.objects.create_user(
            username='manager-test',
            password='123Qwe',
            parent=self.admin,
            access_group=self.manager_group,
        )
        self.specialist = User.objects.create_user(
            username='specialist-test',
            password='123Qwe',
            parent=self.manager,
            access_group=self.specialist_group,
        )
        self.staff = User.objects.create_user(
            username='staff-test',
            password='123Qwe',
            parent=self.specialist,
            access_group=self.staff_group,
        )
        self.contractor = User.objects.create_user(
            username='contractor-test',
            password='123Qwe',
            parent=self.manager,
            access_group=self.contractor_group,
        )
        self.driver_user = User.objects.create_user(
            username='driver-test',
            password='123Qwe',
            parent=self.manager,
        )
        self.contractor_driver_user = User.objects.create_user(
            username='contract-driver-test',
            password='123Qwe',
            parent=self.contractor,
        )
        self.inspector = User.objects.create_user(
            username='inspector-test',
            password='123Qwe',
            parent=self.manager,
            access_group=self.inspector_group,
        )

        self.vehicle_type = VehicleType.objects.create(
            name='سواری تست',
            description='تست',
            created_by=self.manager,
        )
        self.vehicle_group = VehicleGroup.objects.create(
            name='گروه تست',
            description='تست',
            created_by=self.manager,
        )

        self.driver_profile = Driver.objects.create(
            name='راننده تست',
            status='active',
            score=7.5,
            created_by=self.manager,
            user=self.driver_user,
        )
        self.contractor_driver_profile = Driver.objects.create(
            name='راننده پیمانکار',
            status='active',
            created_by=self.contractor,
            user=self.contractor_driver_user,
        )
        self.specialist_driver_profile = Driver.objects.create(
            name='راننده کارشناس',
            status='active',
            created_by=self.specialist,
        )

        self.manager_vehicle = Vehicle.objects.create(
            model='سمند',
            status='active',
            plate_number='11-ب-111',
            imei='123456789012345',
            vehicle_type=self.vehicle_type,
            group=self.vehicle_group,
            assigned_driver=self.driver_profile,
            current_kilometer=1000,
            latitude='35.721900',
            longitude='51.334700',
            created_by=self.manager,
        )
        self.contractor_vehicle = Vehicle.objects.create(
            model='پژو',
            status='active',
            plate_number='22-ج-222',
            vehicle_type=self.vehicle_type,
            group=self.vehicle_group,
            assigned_driver=self.contractor_driver_profile,
            current_kilometer=2000,
            latitude='35.689200',
            longitude='51.389000',
            created_by=self.contractor,
        )

        VehicleInspection.objects.create(
            vehicle=self.manager_vehicle,
            inspector_name='بازرس تست',
            status='passed',
            inspection_report='تست',
            created_by=self.inspector,
        )

        self.driver_mission = Mission.objects.create(
            title='ماموریت تست راننده',
            driver=self.driver_profile,
            vehicle_type=MissionVehicleType.IN_CITY,
            mission_type=MissionType.SINGLE,
            origin='تهران',
            destination='کرج',
            people_count=2,
            status=MissionStatus.PLANNED,
        )

    def authenticate(self, user):
        access = str(RefreshToken.for_user(user).access_token)
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')

    def test_sign_in_returns_access_refresh_and_permissions(self):
        response = self.client.post(
            '/api/users/sign-in/',
            {'userName': 'manager-test', 'password': '123Qwe'},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('access', response.data)
        self.assertIn('refresh', response.data)
        self.assertEqual(response.data['token'], response.data['access'])
        self.assertNotIn('role', response.data['user'])
        self.assertEqual(response.data['user']['authority'], [self.manager_group.code])
        self.assertIn('users.create', response.data['user']['permissions'])
        self.assertIn('vehicles.update', response.data['user']['permissions'])
        self.assertTrue(Token.objects.filter(user=self.manager).exists())

    def test_refresh_token_returns_new_access_token(self):
        sign_in_response = self.client.post(
            '/api/users/sign-in/',
            {'userName': 'manager-test', 'password': '123Qwe'},
            format='json',
        )

        response = self.client.post(
            '/api/users/token/refresh/',
            {'refresh': sign_in_response.data['refresh']},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('access', response.data)
        self.assertEqual(response.data['token'], response.data['access'])

    def test_manager_only_sees_self_and_subordinates(self):
        self.authenticate(self.manager)

        response = self.client.get('/api/users/')

        self.assertEqual(response.status_code, 200)
        usernames = {item['userName'] for item in response.data}
        self.assertIn('manager-test', usernames)
        self.assertIn('specialist-test', usernames)
        self.assertIn('staff-test', usernames)
        self.assertIn('contractor-test', usernames)
        self.assertNotIn('admin-test', usernames)

    def test_access_group_permissions_inherit_from_parent_group(self):
        self.assertIn('mission_requests.create', self.specialist.get_permission_codes())
        self.assertIn('missions.update', self.manager.get_permission_codes())
        self.assertIn('mission_requests.create', self.manager.get_permission_codes())

    def test_driver_only_sees_assigned_vehicle_on_map(self):
        self.authenticate(self.driver_user)

        response = self.client.get('/api/vehicle/map/vehicles/')

        self.assertEqual(response.status_code, 200)
        vehicle_ids = [item['id'] for item in response.data]
        self.assertEqual(vehicle_ids, [self.manager_vehicle.id])

    def test_driver_can_use_access_token_for_profile_and_missions(self):
        sign_in_response = self.client.post(
            '/api/users/sign-in/',
            {'userName': 'driver-test', 'password': '123Qwe'},
            format='json',
        )
        access = sign_in_response.data['access']
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')

        profile_response = self.client.get('/api/users/me/')
        mission_response = self.client.get('/api/missions/')

        self.assertEqual(profile_response.status_code, 200)
        self.assertEqual(mission_response.status_code, 200)
        self.assertNotIn('role', profile_response.data)
        self.assertTrue(profile_response.data['isDriver'])
        self.assertEqual(profile_response.data['driverScore'], 7.5)
        mission_ids = [item['id'] for item in mission_response.data]
        self.assertEqual(mission_ids, [self.driver_mission.id])

    def test_sign_out_blacklists_refresh_token(self):
        sign_in_response = self.client.post(
            '/api/users/sign-in/',
            {'userName': 'driver-test', 'password': '123Qwe'},
            format='json',
        )
        access = sign_in_response.data['access']
        refresh = sign_in_response.data['refresh']
        self.client.credentials(HTTP_AUTHORIZATION=f'Bearer {access}')

        sign_out_response = self.client.post(
            '/api/users/sign-out/',
            {'refresh': refresh},
            format='json',
        )
        refresh_response = self.client.post(
            '/api/users/token/refresh/',
            {'refresh': refresh},
            format='json',
        )

        self.assertEqual(sign_out_response.status_code, 204)
        self.assertEqual(refresh_response.status_code, 401)

    def test_staff_cannot_create_driver(self):
        self.authenticate(self.staff)

        response = self.client.post(
            '/api/users/drivers/',
            {
                'name': 'راننده جدید',
                'status': 'active',
                'phone': '09120000000',
                'startDate': '2026-01-01',
                'score': 4.5,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 403)

    def test_manager_can_store_traccar_config(self):
        self.authenticate(self.manager)

        response = self.client.patch(
            '/api/vehicle/traccar/config/',
            {
                'api_url': 'https://traccar.example.com',
                'username': 'demo',
                'password': 'secret',
                'is_active': True,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        config = TraccarConfig.objects.get()
        self.assertEqual(config.api_url, 'https://traccar.example.com')
        self.assertEqual(config.username, 'demo')
        self.assertTrue(config.is_active)

    @patch('vehicle.traccar.TraccarClient.list_positions')
    @patch('vehicle.traccar.TraccarClient.list_devices')
    def test_traccar_sync_updates_vehicle_from_imei(self, mock_list_devices, mock_list_positions):
        TraccarConfig.objects.create(
            api_url='https://traccar.example.com',
            username='demo',
            password='secret',
            is_active=True,
            updated_by=self.manager,
        )
        mock_list_devices.return_value = [
            {
                'id': 9001,
                'uniqueId': '123456789012345',
                'name': 'Samand GPS',
                'status': 'online',
                'lastUpdate': '2026-04-30T08:00:00Z',
            }
        ]
        mock_list_positions.return_value = [
            {
                'deviceId': 9001,
                'latitude': 35.7001,
                'longitude': 51.4002,
                'speed': 24,
                'fixTime': '2026-04-30T08:00:00Z',
                'attributes': {
                    'motion': True,
                    'ignition': True,
                    'odometer': 15000,
                },
            }
        ]

        self.authenticate(self.manager)
        response = self.client.post('/api/vehicle/traccar/sync/', {}, format='json')

        self.assertEqual(response.status_code, 200)
        self.manager_vehicle.refresh_from_db()
        tracking = VehicleTracking.objects.filter(vehicle=self.manager_vehicle).latest('id')
        self.assertEqual(response.data['syncedCount'], 1)
        self.assertEqual(self.manager_vehicle.traccar_device_id, 9001)
        self.assertEqual(float(self.manager_vehicle.latitude), 35.7001)
        self.assertEqual(float(self.manager_vehicle.longitude), 51.4002)
        self.assertEqual(self.manager_vehicle.current_kilometer, 1000)
        self.assertEqual(tracking.source, VehicleTracking.TrackingSource.TRACCAR)
        self.assertTrue(tracking.motion)
        self.assertTrue(tracking.ignition)

    def test_bootstrap_status_false_when_users_exist(self):
        response = self.client.get('/api/users/bootstrap-status/')

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data['requiresSetup'])

    def test_superadmin_has_all_permissions(self):
        response = self.client.post(
            '/api/users/sign-in/',
            {'userName': 'admin-test', 'password': '123Qwe'},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['user']['isSuperuser'])
        self.assertEqual(response.data['user']['authority'], ['superadmin'])
        self.assertEqual(response.data['user']['permissions'], ALL_PERMISSION_CODES)
