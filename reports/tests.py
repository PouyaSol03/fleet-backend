from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient, APITestCase

from missions.models import Mission, MissionStatus, MissionType, MissionVehicleType
from users.models import AccessGroup, Driver
from vehicle.models import Vehicle

from .models import Offense, OffenseSource, OffenseType

User = get_user_model()


class MissionViolationReportFlowTests(APITestCase):
    def setUp(self):
        self.client = APIClient()
        self.passenger = User.objects.create_user(
            username='violation-passenger',
            password='123Qwe',
        )
        self.unrelated_user = User.objects.create_user(
            username='violation-unrelated',
            password='123Qwe',
        )
        self.driver_user = User.objects.create_user(
            username='violation-driver',
            password='123Qwe',
        )
        self.manager_group = AccessGroup.objects.create(
            code='violation-manager-group',
            name='Violation Manager Group',
            permission_codes=['missions.view', 'reports.operational.view'],
        )
        self.manager = User.objects.create_user(
            username='violation-manager',
            password='123Qwe',
            access_group=self.manager_group,
        )
        self.driver_user.parent = self.manager
        self.driver_user.save(update_fields=['parent'])
        self.driver = Driver.objects.create(
            name='Violation Driver',
            user=self.driver_user,
            status='active',
        )
        self.vehicle = Vehicle.objects.create(
            model='Violation Vehicle',
            assigned_driver=self.driver,
        )
        self.mission = Mission.objects.create(
            title='Violation Mission',
            driver=self.driver,
            vehicle=self.vehicle,
            vehicle_type=MissionVehicleType.IN_CITY,
            mission_type=MissionType.SINGLE,
            origin='Tehran',
            destination='Karaj',
            people_count=2,
            status=MissionStatus.DONE,
        )
        self.mission.passengers.add(self.passenger)

    def authenticate(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def test_mission_passenger_can_submit_pending_violation_report(self):
        self.authenticate(self.passenger)

        response = self.client.post(
            '/api/reports/mission-violations/',
            {
                'missionId': self.mission.id,
                'violationType': OffenseType.SPEEDING,
                'severity': 'high',
                'description': 'Driver was speeding after pickup.',
                'occurredAt': timezone.now().isoformat(),
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data['status'], 'pending')
        self.assertEqual(response.data['driverId'], self.driver.id)
        self.assertEqual(response.data['vehicleId'], self.vehicle.id)
        self.assertEqual(response.data['reportedById'], self.passenger.id)
        self.assertFalse(Offense.objects.exists())

    def test_non_participant_cannot_submit_violation_report(self):
        self.authenticate(self.unrelated_user)

        response = self.client.post(
            '/api/reports/mission-violations/',
            {
                'missionId': self.mission.id,
                'violationType': OffenseType.SPEEDING,
                'description': 'I should not be able to report this.',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('missionId', response.data)

    def test_manager_approval_converts_violation_report_to_offense(self):
        self.authenticate(self.passenger)
        create_response = self.client.post(
            '/api/reports/mission-violations/',
            {
                'missionId': self.mission.id,
                'violationType': OffenseType.ROUTE_DEVIATION,
                'severity': 'medium',
                'description': 'Driver changed the route without notice.',
            },
            format='json',
        )
        violation_id = create_response.data['id']

        self.authenticate(self.manager)
        approve_response = self.client.post(
            f'/api/reports/mission-violations/{violation_id}/approve/',
            {'reviewNote': 'Confirmed by operations.'},
            format='json',
        )

        self.assertEqual(approve_response.status_code, 200)
        self.assertEqual(approve_response.data['status'], 'accepted')
        offense = Offense.objects.get()
        self.assertEqual(offense.mission, self.mission)
        self.assertEqual(offense.driver, self.driver)
        self.assertEqual(offense.vehicle, self.vehicle)
        self.assertEqual(offense.registered_by, self.manager)
        self.assertEqual(offense.offense_type, OffenseType.ROUTE_DEVIATION)
        self.assertEqual(offense.source, OffenseSource.STAFF)
        self.assertEqual(approve_response.data['acceptedOffenseId'], offense.id)
