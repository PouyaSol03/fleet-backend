from datetime import timedelta

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient, APITestCase

from users.models import AccessGroup, Driver
from vehicle.models import Vehicle

from .models import (
    Mission,
    MissionCompletionReport,
    MissionCompletionReportAction,
    MissionCompletionReportType,
    MissionRequest,
    MissionRequestStatus,
    MissionStatus,
    MissionType,
    MissionVehicleType,
)

User = get_user_model()


class DriverMissionFlowTests(APITestCase):
    def setUp(self):
        self.client = APIClient()

        self.driver_user = User.objects.create_user(
            username='driver-flow',
            password='123Qwe',
        )
        self.other_driver_user = User.objects.create_user(
            username='driver-other',
            password='123Qwe',
        )
        self.manager_group = AccessGroup.objects.create(
            code='mission-manager-group',
            name='Mission Manager Group',
            permission_codes=['missions.view', 'missions.update'],
        )
        self.manager_user = User.objects.create_user(
            username='mission-manager',
            password='123Qwe',
            access_group=self.manager_group,
        )
        self.driver_user.parent = self.manager_user
        self.driver_user.save(update_fields=['parent'])

        self.driver_profile = Driver.objects.create(
            name='Driver Flow',
            status='active',
            user=self.driver_user,
        )
        self.other_driver_profile = Driver.objects.create(
            name='Driver Other',
            status='active',
            user=self.other_driver_user,
        )
        self.vehicle = Vehicle.objects.create(
            model='Driver Vehicle',
            assigned_driver=self.driver_profile,
            current_kilometer=1000,
        )

        self.pending_mission = self._create_mission(
            title='Morning Route',
            driver=self.driver_profile,
            vehicle=self.vehicle,
            status=MissionStatus.PLANNED,
            origin='Tehran',
            destination='Karaj',
            people_count=3,
        )
        self.active_mission = self._create_mission(
            title='Accepted Route',
            driver=self.driver_profile,
            vehicle=self.vehicle,
            status=MissionStatus.ACTIVE,
            origin='Qom',
            destination='Tehran',
            people_count=2,
        )
        self.done_mission = self._create_mission(
            title='Done Route',
            driver=self.driver_profile,
            status=MissionStatus.DONE,
            origin='Shiraz',
            destination='Isfahan',
            people_count=4,
        )
        self.rejected_mission = self._create_mission(
            title='Rejected Route',
            driver=self.driver_profile,
            status=MissionStatus.CANCELED,
            origin='Mashhad',
            destination='Neyshabur',
            people_count=1,
        )
        self.other_mission = self._create_mission(
            title='Other Driver Route',
            driver=self.other_driver_profile,
            status=MissionStatus.PLANNED,
            origin='Tabriz',
            destination='Ardabil',
            people_count=5,
        )

    def _create_mission(self, **kwargs):
        defaults = {
            'vehicle_type': MissionVehicleType.IN_CITY,
            'mission_type': MissionType.SINGLE,
            'is_special': False,
        }
        defaults.update(kwargs)
        return Mission.objects.create(**defaults)

    def authenticate(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def test_driver_only_sees_assigned_missions(self):
        self.authenticate(self.driver_user)

        response = self.client.get('/api/missions/')

        self.assertEqual(response.status_code, 200)
        mission_ids = {item['id'] for item in response.data}
        self.assertEqual(
            mission_ids,
            {
                self.pending_mission.id,
                self.active_mission.id,
                self.done_mission.id,
                self.rejected_mission.id,
            },
        )
        pending_payload = next(item for item in response.data if item['id'] == self.pending_mission.id)
        self.assertEqual(pending_payload['driverStatus'], 'pending')
        self.assertEqual(pending_payload['availableActions'], ['accept', 'reject'])

    def test_manager_only_sees_and_updates_subordinate_driver_missions(self):
        self.authenticate(self.manager_user)

        list_response = self.client.get('/api/missions/')

        self.assertEqual(list_response.status_code, 200)
        mission_ids = {item['id'] for item in list_response.data}
        self.assertIn(self.pending_mission.id, mission_ids)
        self.assertNotIn(self.other_mission.id, mission_ids)

        patch_response = self.client.patch(
            f'/api/missions/{self.other_mission.id}/',
            {'title': 'Unauthorized edit'},
            format='json',
        )

        self.assertEqual(patch_response.status_code, 404)
        self.other_mission.refresh_from_db()
        self.assertEqual(self.other_mission.title, 'Other Driver Route')

    def test_driver_list_hides_missions_after_effective_end_date(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        today = timezone.localdate()
        expired_single = self._create_mission(
            title='Expired Single Route',
            driver=self.driver_profile,
            status=MissionStatus.PLANNED,
            origin='Tehran',
            destination='Saveh',
            people_count=1,
            start_date=yesterday,
        )
        expired_periodic = self._create_mission(
            title='Expired Periodic Route',
            driver=self.driver_profile,
            status=MissionStatus.PLANNED,
            origin='Tehran',
            destination='Qazvin',
            people_count=1,
            start_date=yesterday - timedelta(days=3),
            end_date=yesterday,
        )
        visible_periodic = self._create_mission(
            title='Visible Periodic Route',
            driver=self.driver_profile,
            status=MissionStatus.PLANNED,
            origin='Tehran',
            destination='Qom',
            people_count=1,
            start_date=yesterday,
            end_date=today,
        )
        self.authenticate(self.driver_user)

        response = self.client.get('/api/missions/')

        self.assertEqual(response.status_code, 200)
        mission_ids = {item['id'] for item in response.data}
        self.assertNotIn(expired_single.id, mission_ids)
        self.assertNotIn(expired_periodic.id, mission_ids)
        self.assertIn(visible_periodic.id, mission_ids)

    def test_driver_can_accept_mission(self):
        self.authenticate(self.driver_user)

        accept_response = self.client.post(
            f'/api/missions/{self.pending_mission.id}/accept/'
        )

        self.assertEqual(accept_response.status_code, 200)
        self.pending_mission.refresh_from_db()
        self.assertEqual(self.pending_mission.status, MissionStatus.ACTIVE)
        self.assertEqual(accept_response.data['driverStatus'], 'accepted')

    def test_driver_completion_requires_final_report(self):
        self.authenticate(self.driver_user)

        done_response = self.client.post(
            f'/api/missions/{self.active_mission.id}/done/',
            {},
            format='json',
        )

        self.assertEqual(done_response.status_code, 400)
        self.active_mission.refresh_from_db()
        self.assertEqual(self.active_mission.status, MissionStatus.ACTIVE)

    def test_driver_can_complete_mission_with_final_report(self):
        self.authenticate(self.driver_user)

        response = self.client.post(
            f'/api/missions/{self.active_mission.id}/done/',
            {
                'startKilometers': 1000,
                'endKilometers': 1125,
                'note': 'Mission completed without issue.',
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.active_mission.refresh_from_db()
        self.vehicle.refresh_from_db()
        self.assertEqual(self.active_mission.status, MissionStatus.DONE)
        self.assertEqual(self.vehicle.current_kilometer, 1125)
        report = MissionCompletionReport.objects.get(
            mission=self.active_mission,
            report_type=MissionCompletionReportType.DRIVER,
        )
        self.assertEqual(report.action, MissionCompletionReportAction.COMPLETED)
        self.assertEqual(report.start_kilometers, 1000)
        self.assertEqual(report.end_kilometers, 1125)
        self.assertEqual(report.note, 'Mission completed without issue.')
        self.assertEqual(response.data['driverReport']['endKilometers'], 1125)

    def test_driver_can_reject_pending_mission(self):
        self.authenticate(self.driver_user)

        response = self.client.post(
            f'/api/missions/{self.pending_mission.id}/reject/',
            {'note': 'Vehicle is not available.'},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.pending_mission.refresh_from_db()
        self.assertEqual(self.pending_mission.status, MissionStatus.CANCELED)
        self.assertEqual(response.data['driverStatus'], 'canceled')
        report = MissionCompletionReport.objects.get(
            mission=self.pending_mission,
            report_type=MissionCompletionReportType.DRIVER,
        )
        self.assertEqual(report.action, MissionCompletionReportAction.CANCELED)
        self.assertEqual(report.note, 'Vehicle is not available.')
        self.assertIsNone(report.start_kilometers)
        self.assertIsNone(report.end_kilometers)

    def test_driver_reject_requires_note_report(self):
        self.authenticate(self.driver_user)

        response = self.client.post(
            f'/api/missions/{self.pending_mission.id}/reject/',
            {},
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.pending_mission.refresh_from_db()
        self.assertEqual(self.pending_mission.status, MissionStatus.PLANNED)

    def test_parent_manager_can_submit_note_only_manager_report_for_driver_mission(self):
        self.authenticate(self.driver_user)
        self.client.post(
            f'/api/missions/{self.active_mission.id}/done/',
            {
                'startKilometers': 1000,
                'endKilometers': 1125,
                'note': 'Driver final report.',
            },
            format='json',
        )
        self.authenticate(self.manager_user)

        response = self.client.post(
            f'/api/missions/{self.active_mission.id}/manager-report/',
            {'note': 'Manager confirmed the report.'},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        report = MissionCompletionReport.objects.get(
            mission=self.active_mission,
            report_type=MissionCompletionReportType.MANAGER,
        )
        self.assertEqual(report.action, MissionCompletionReportAction.COMPLETED)
        self.assertEqual(report.submitted_by, self.manager_user)
        self.assertIsNone(report.start_kilometers)
        self.assertIsNone(report.end_kilometers)
        self.assertEqual(response.data['managerReport']['note'], 'Manager confirmed the report.')

    def test_driver_report_returns_only_own_summary(self):
        self.authenticate(self.driver_user)

        response = self.client.get('/api/missions/report/')

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data['summary'],
            {
                'total': 4,
                'pending': 1,
                'accepted': 1,
                'done': 1,
                'rejected': 1,
            },
        )
        mission_ids = {item['id'] for item in response.data['missions']}
        self.assertNotIn(self.other_mission.id, mission_ids)


class MissionRequestDecisionFlowTests(APITestCase):
    def setUp(self):
        self.client = APIClient()

        self.admin_user = User.objects.create_superuser(
            username='request-admin',
            password='123Qwe',
        )
        self.staff_group = AccessGroup.objects.create(
            code='request-staff-group',
            name='Request Staff Group',
            permission_codes=[
                'mission_requests.view',
                'mission_requests.create',
                'mission_requests.update',
                'mission_requests.delete',
                'missions.create',
            ],
        )
        self.staff_user = User.objects.create_user(
            username='request-staff',
            password='123Qwe',
            access_group=self.staff_group,
        )
        self.driver_user = User.objects.create_user(
            username='request-driver',
            password='123Qwe',
        )
        self.driver_profile = Driver.objects.create(
            name='Request Driver',
            status='active',
            user=self.driver_user,
        )
        self.other_driver_user = User.objects.create_user(
            username='request-other-driver',
            password='123Qwe',
        )
        self.other_driver_profile = Driver.objects.create(
            name='Other Request Driver',
            status='active',
            user=self.other_driver_user,
        )
        self.vehicle = Vehicle.objects.create(
            model='Request Vehicle',
            assigned_driver=self.driver_profile,
        )
        self.other_vehicle = Vehicle.objects.create(
            model='Other Request Vehicle',
            assigned_driver=self.other_driver_profile,
        )
        self.request_obj = MissionRequest.objects.create(
            requested_by=self.staff_user,
            title='Staff Trip',
            vehicle_type=MissionVehicleType.IN_CITY,
            mission_type=MissionType.SINGLE,
            origin='Tehran',
            destination='Karaj',
            people_count=1,
        )

    def authenticate(self, user):
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def test_accept_request_uses_selected_drivers_vehicle_when_request_has_no_vehicle(self):
        self.authenticate(self.admin_user)

        response = self.client.post(
            f'/api/missions/requests/{self.request_obj.id}/accept/',
            {
                'adminNote': 'Ready for dispatch',
                'driverId': self.driver_profile.id,
                'firstCost': 12500000,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.request_obj.refresh_from_db()
        self.assertEqual(self.request_obj.status, MissionRequestStatus.APPROVED)
        self.assertIsNotNone(self.request_obj.converted_mission)
        self.assertEqual(self.request_obj.converted_mission.driver_id, self.driver_profile.id)
        self.assertEqual(self.request_obj.converted_mission.vehicle_id, self.vehicle.id)
        self.assertEqual(self.request_obj.converted_mission.first_cost, 12500000)
        self.assertEqual(response.data['firstCost'], 0)
        self.assertEqual(response.data['missionFirstCost'], 12500000)

    def test_request_can_save_suggested_driver_and_vehicle_for_acceptance_defaults(self):
        self.authenticate(self.admin_user)

        create_response = self.client.post(
            '/api/missions/requests/',
            {
                'title': 'Suggested Trip',
                'vehicleType': MissionVehicleType.IN_CITY,
                'missionType': MissionType.SINGLE,
                'origin': 'Tehran',
                'destination': 'Qom',
                'peopleCount': 1,
                'startDate': str(timezone.localdate()),
                'suggestedDriverId': self.driver_profile.id,
                'vehicleId': self.vehicle.id,
            },
            format='json',
        )

        self.assertEqual(create_response.status_code, 201)
        self.assertEqual(create_response.data['suggestedDriverId'], self.driver_profile.id)
        self.assertEqual(create_response.data['vehicleId'], self.vehicle.id)

        request_obj = MissionRequest.objects.get(pk=create_response.data['id'])
        self.assertEqual(request_obj.suggested_driver_id, self.driver_profile.id)
        self.assertEqual(request_obj.vehicle_id, self.vehicle.id)

        accept_response = self.client.post(
            f'/api/missions/requests/{request_obj.id}/accept/',
            {
                'adminNote': 'Use suggested assignment',
                'firstCost': 3000000,
            },
            format='json',
        )

        self.assertEqual(accept_response.status_code, 200)
        request_obj.refresh_from_db()
        self.assertEqual(request_obj.status, MissionRequestStatus.APPROVED)
        self.assertEqual(request_obj.converted_mission.driver_id, self.driver_profile.id)
        self.assertEqual(request_obj.converted_mission.vehicle_id, self.vehicle.id)
        self.assertEqual(request_obj.converted_mission.first_cost, 3000000)

    def test_request_rejects_suggested_vehicle_not_assigned_to_suggested_driver(self):
        self.authenticate(self.admin_user)

        response = self.client.post(
            '/api/missions/requests/',
            {
                'title': 'Mismatched Suggested Trip',
                'vehicleType': MissionVehicleType.IN_CITY,
                'missionType': MissionType.SINGLE,
                'origin': 'Tehran',
                'destination': 'Qom',
                'peopleCount': 1,
                'startDate': str(timezone.localdate()),
                'suggestedDriverId': self.driver_profile.id,
                'vehicleId': self.other_vehicle.id,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn('vehicleId', response.data)

    def test_accept_request_defaults_first_cost_to_zero(self):
        self.authenticate(self.admin_user)

        response = self.client.post(
            f'/api/missions/requests/{self.request_obj.id}/accept/',
            {'adminNote': '', 'driverId': self.driver_profile.id},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.request_obj.refresh_from_db()
        self.assertEqual(self.request_obj.converted_mission.first_cost, 0)

    def test_user_with_review_permissions_can_accept_request(self):
        self.authenticate(self.staff_user)

        response = self.client.post(
            f'/api/missions/requests/{self.request_obj.id}/accept/',
            {'adminNote': '', 'driverId': self.driver_profile.id},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.request_obj.refresh_from_db()
        self.assertEqual(self.request_obj.status, MissionRequestStatus.APPROVED)
        self.assertIsNotNone(self.request_obj.converted_mission)

    def test_staff_can_soft_delete_own_pending_request(self):
        self.authenticate(self.staff_user)

        response = self.client.delete(f'/api/missions/requests/{self.request_obj.id}/')

        self.assertEqual(response.status_code, 204)
        self.request_obj.refresh_from_db()
        self.assertIsNotNone(self.request_obj.deleted_at)
        self.assertEqual(self.request_obj.deleted_by_id, self.staff_user.id)

        list_response = self.client.get('/api/missions/requests/')
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(list_response.data, [])

    def test_staff_cannot_delete_request_after_review(self):
        self.request_obj.status = MissionRequestStatus.REJECTED
        self.request_obj.reviewed_by = self.admin_user
        self.request_obj.save(update_fields=['status', 'reviewed_by'])
        self.authenticate(self.staff_user)

        response = self.client.delete(f'/api/missions/requests/{self.request_obj.id}/')

        self.assertEqual(response.status_code, 400)
        self.request_obj.refresh_from_db()
        self.assertIsNone(self.request_obj.deleted_at)
