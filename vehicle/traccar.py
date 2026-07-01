import logging
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, timezone as dt_timezone

import requests
from requests.auth import HTTPBasicAuth

from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import TraccarConfig, VehicleTracking

logger = logging.getLogger('fleet.traccar')


class TraccarAPIError(Exception):
    def __init__(self, message, *, status_code=None):
        super().__init__(message)
        self.status_code = status_code


def parse_traccar_datetime(value):
    if not value:
        return None

    parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
    if timezone.is_naive(parsed):
        return timezone.make_aware(parsed, dt_timezone.utc)
    return parsed


def extract_kilometer(position):
    attributes = position.get('attributes') or {}
    odometer = attributes.get('odometer')
    total_distance = attributes.get('totalDistance')

    if odometer is not None:
        return max(int(round(float(odometer) / 1000)), 0)
    if total_distance is not None:
        return max(int(round(float(total_distance) / 1000)), 0)
    return 0


def extract_speed_kmh(position):
    speed = position.get('speed')
    if speed is None:
        return 0
    return max(int(round(float(speed) * 1.852)), 0)


def quantize_coordinate(value):
    if value is None:
        return None
    return Decimal(str(value)).quantize(Decimal('0.000001'), rounding=ROUND_HALF_UP)


class TraccarClient:
    def __init__(self, config: TraccarConfig):
        self.config = config

    def _base_url(self):
        base_url = (self.config.api_url or '').strip().rstrip('/')
        if base_url.endswith('/api'):
            return base_url
        return f'{base_url}/api'

    def _auth(self):
        return HTTPBasicAuth(self.config.username, self.config.password)

    def validate(self):
        logger.info(
            'Validating Traccar config. api_url=%s active=%s username=%s',
            self.config.api_url,
            self.config.is_active,
            self.config.username,
        )
        if not (self.config.api_url and self.config.username and self.config.password):
            raise ValidationError('Traccar configuration is incomplete.')
        if not self.config.is_active:
            raise ValidationError('Traccar configuration is inactive.')

    def _request(self, method, path, *, params=None, json_body=None, data=None):
        self.validate()
        url = f'{self._base_url()}/{path.lstrip("/")}'
        logger.info(
            'Sending Traccar request. method=%s url=%s params=%s json=%s data_keys=%s',
            method,
            url,
            params,
            bool(json_body),
            sorted(list((data or {}).keys())),
        )

        try:
            response = requests.request(
                method,
                url,
                params=params,
                json=json_body,
                data=data,
                auth=self._auth(),
                headers={'Accept': 'application/json'},
                timeout=30,
            )
        except requests.RequestException as exc:
            logger.exception('Traccar network error. url=%s error=%s', url, str(exc))
            raise TraccarAPIError(f'Could not reach Traccar: {exc}.') from exc

        logger.info('Received Traccar response. status=%s url=%s', response.status_code, url)

        if response.status_code >= 400:
            logger.error(
                'Traccar HTTP error. status=%s url=%s body=%s',
                response.status_code,
                url,
                response.text[:1000],
            )
            raise TraccarAPIError(
                f'Traccar request failed with status {response.status_code}.',
                status_code=response.status_code,
            )

        if not response.text.strip():
            return None

        try:
            return response.json()
        except ValueError as exc:
            logger.exception('Traccar returned invalid JSON. url=%s payload=%s', url, response.text[:1000])
            raise TraccarAPIError('Traccar returned invalid JSON.') from exc

    def authenticate(self):
        logger.info('Authenticating against Traccar session endpoint.')
        result = self._request(
            'POST',
            '/session',
            data={
                'email': self.config.username,
                'password': self.config.password,
            },
        )
        logger.info('Traccar session authentication succeeded.')
        return result

    def list_devices(self, *, unique_ids=None, all_devices=None, keyword=None, limit=None, offset=None):
        params = {}
        if unique_ids:
            params['uniqueId'] = [str(value).strip() for value in unique_ids if str(value).strip()]
        if all_devices is not None:
            params['all'] = str(bool(all_devices)).lower()
        if keyword:
            params['keyword'] = keyword
        if limit is not None:
            params['limit'] = int(limit)
        if offset is not None:
            params['offset'] = int(offset)

        devices = self._request('GET', '/devices', params=params)
        logger.info('Fetched Traccar devices. count=%s', len(devices) if isinstance(devices, list) else 0)
        return devices if isinstance(devices, list) else []

    def list_positions(self, *, ids=None):
        params = {}
        if ids:
            params['id'] = [int(value) for value in ids]

        positions = self._request('GET', '/positions', params=params)
        logger.info('Fetched Traccar positions. count=%s', len(positions) if isinstance(positions, list) else 0)
        return positions if isinstance(positions, list) else []


def build_vehicle_live_status(vehicle):
    prefetched_trackings = getattr(vehicle, '_prefetched_objects_cache', {}).get('trackings')
    latest_tracking = prefetched_trackings[0] if prefetched_trackings else vehicle.trackings.order_by('-reported_at', '-id').first()
    if not latest_tracking:
        return {
            'trackingStatus': 'not_available' if vehicle.imei else 'not_linked',
            'traccarOnline': None,
            'traccarMotion': None,
            'traccarIgnition': None,
            'traccarSpeedKmh': 0,
            'lastReportedAt': vehicle.traccar_last_update,
        }

    payload = latest_tracking.raw_payload or {}
    return {
        'trackingStatus': 'live' if latest_tracking.source == VehicleTracking.TrackingSource.TRACCAR else latest_tracking.source,
        'traccarOnline': payload.get('device', {}).get('status') == 'online',
        'traccarMotion': latest_tracking.motion,
        'traccarIgnition': latest_tracking.ignition,
        'traccarSpeedKmh': latest_tracking.speed_kmh,
        'lastReportedAt': latest_tracking.reported_at,
    }


def sync_vehicle_queryset_with_traccar(queryset, *, config=None):
    config = config or TraccarConfig.get_solo()
    client = TraccarClient(config)
    client.validate()

    vehicles = list(queryset.filter(imei__isnull=False).exclude(imei=''))
    logger.info('Starting Traccar sync. vehicles_with_imei=%s', len(vehicles))
    devices = client.list_devices()
    positions = client.list_positions()

    device_by_unique_id = {
        str(device.get('uniqueId', '')).strip(): device
        for device in devices
        if device.get('uniqueId')
    }
    position_by_device_id = {
        position.get('deviceId'): position
        for position in positions
        if position.get('deviceId') is not None
    }

    synced = 0
    missing = 0

    for vehicle in vehicles:
        device = device_by_unique_id.get((vehicle.imei or '').strip())
        if not device:
            logger.warning('No Traccar device matched vehicle IMEI. vehicle_id=%s imei=%s', vehicle.id, vehicle.imei)
            missing += 1
            continue

        position = position_by_device_id.get(device.get('id'))
        if not position:
            logger.warning(
                'No Traccar position found for matched device. vehicle_id=%s imei=%s device_id=%s',
                vehicle.id,
                vehicle.imei,
                device.get('id'),
            )
            missing += 1
            continue

        reported_at = (
            parse_traccar_datetime(position.get('fixTime'))
            or parse_traccar_datetime(position.get('deviceTime'))
            or parse_traccar_datetime(position.get('serverTime'))
            or timezone.now()
        )
        kilometer = extract_kilometer(position)
        latest_tracking = vehicle.trackings.filter(
            source=VehicleTracking.TrackingSource.TRACCAR
        ).order_by('-reported_at', '-id').first()

        if (
            latest_tracking
            and latest_tracking.reported_at == reported_at
            and latest_tracking.latitude == quantize_coordinate(position.get('latitude') or 0)
            and latest_tracking.longitude == quantize_coordinate(position.get('longitude') or 0)
        ):
            logger.info(
                'Skipping duplicate Traccar tracking point. vehicle_id=%s imei=%s device_id=%s',
                vehicle.id,
                vehicle.imei,
                device.get('id'),
            )
            vehicle.traccar_device_id = device.get('id')
            vehicle.traccar_last_update = reported_at
            vehicle.save(update_fields=['traccar_device_id', 'traccar_last_update'])
            synced += 1
            continue

        latitude = quantize_coordinate(position.get('latitude') or 0)
        longitude = quantize_coordinate(position.get('longitude') or 0)

        tracking = VehicleTracking.objects.create(
            vehicle=vehicle,
            latitude=latitude,
            longitude=longitude,
            speed_kmh=extract_speed_kmh(position),
            kilometer=max(kilometer, vehicle.first_kilometer),
            reported_at=reported_at,
            source=VehicleTracking.TrackingSource.TRACCAR,
            motion=(position.get('attributes') or {}).get('motion'),
            ignition=(position.get('attributes') or {}).get('ignition'),
            raw_payload={
                'device': {
                    'id': device.get('id'),
                    'name': device.get('name'),
                    'status': device.get('status'),
                    'lastUpdate': device.get('lastUpdate'),
                },
                'position': position,
            },
            notes='[Traccar sync]',
        )

        update_fields = ['traccar_device_id', 'traccar_last_update']
        vehicle.traccar_device_id = device.get('id')
        vehicle.traccar_last_update = reported_at

        if vehicle.latitude != latitude:
            vehicle.latitude = latitude
            update_fields.append('latitude')
        if vehicle.longitude != longitude:
            vehicle.longitude = longitude
            update_fields.append('longitude')
        if tracking.kilometer > vehicle.current_kilometer:
            vehicle.current_kilometer = tracking.kilometer
            update_fields.append('current_kilometer')

        vehicle.save(update_fields=update_fields)
        logger.info(
            'Synced Traccar tracking point. vehicle_id=%s imei=%s device_id=%s lat=%s lng=%s',
            vehicle.id,
            vehicle.imei,
            device.get('id'),
            tracking.latitude,
            tracking.longitude,
        )
        synced += 1

    result = {
        'syncedCount': synced,
        'missingCount': missing,
        'vehicleCount': len(vehicles),
    }
    logger.info('Finished Traccar sync. result=%s', result)
    return result
