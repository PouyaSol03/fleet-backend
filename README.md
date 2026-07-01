# Fleet Backend

## Run locally

1. Create and activate a Python virtual environment.
2. Install dependencies:
   - `pip install -r requirements.txt`
3. Run migrations:
   - `python manage.py migrate`
4. Start server:
   - `python manage.py runserver 8000`

## API docs

- Swagger UI: `/api/swagger/`
- OpenAPI schema: `/api/schema/`

## Auth API

Base path: `/api/users/`

- `POST /sign-in/`
- `POST /token/refresh/`
- `POST /sign-out/`
- `GET /me/`

Use `Authorization: Bearer <access_token>` for protected endpoints such as `/api/users/me/`, `/api/missions/missions/`, and `/api/vehicle/map/vehicles/`.

## Users API

Base path: `/api/users/`

- `GET|POST /`
- `GET|PUT|PATCH|DELETE /{id}/`
- `GET|POST /drivers/`
- `GET|PUT|PATCH|DELETE /drivers/{id}/`
- `GET /dashboard/summary/`

## Vehicle API

Base path: `/api/vehicle/`

- `GET /map/vehicles/`
- `GET|POST /types/`
- `GET|PUT|PATCH|DELETE /types/{id}/`
- `GET|POST /groups/`
- `GET|PUT|PATCH|DELETE /groups/{id}/`
- `GET|POST /vehicles/`
- `GET|PUT|PATCH|DELETE /vehicles/{id}/`
- `GET|POST /trackings/`
- `GET|PUT|PATCH|DELETE /trackings/{id}/`
- `GET|POST /inspections/`
- `GET|PUT|PATCH|DELETE /inspections/{id}/`

## Missions API

Base path: `/api/missions/`

- `GET|POST /missions/`
- `GET|PUT|PATCH|DELETE /missions/{id}/`
- `POST /missions/{id}/accept/`
- `POST /missions/{id}/reject/`
- `POST /missions/{id}/done/`
- `GET /report/`

## Reports API

Base path: `/api/reports/`

- `GET|POST /offenses/`
- `GET|PUT|PATCH|DELETE /offenses/{id}/`
- `GET /operational/`
- `GET /operational/export/xlsx/`

## Demo Seeder (Manual Command)

Use this command to populate a realistic demo dataset for showcasing system capabilities:

- `python manage.py seed_fleet_demo`

Optional flags:

- `--reset` : remove previously seeded demo records and recreate from scratch
- `--password Demo@12345` : set demo users password
- `--missions 80` : number of generated demo missions
- `--requests 30` : number of generated demo mission requests
- `--offenses 120` : number of generated demo offenses

Example:

- `python manage.py seed_fleet_demo --reset --missions 100 --requests 40 --offenses 150`

After seeding, sample login accounts:

- `demo_admin` / configured password
- `demo_manager` / configured password
- `demo_specialist` / configured password
- `demo_staff_01` / configured password
- `demo_driver_01` (and up to `demo_driver_08`) / configured password

## Useful query params

### Drivers
- `status`
- `start_date_after`
- `start_date_before`
- `score_min`
- `score_max`
- `search`

### Vehicle (new app)
- `status`
- `typeId`
- `groupId`
- `driverId`
- `min_kilometer`
- `max_kilometer`
- `has_location=true`
- `search`

### Vehicle tracking (new app)
- `vehicleId`
- `date_from`
- `date_to`
- `search`

### Vehicle inspections (new app)
- `status`
- `vehicleId`
- `date_from`
- `date_to`
- `search`

### Missions
- `driverId`
- `vehicleType` (`in_city`, `out_of_city`)
- `missionType` (`single`, `periodic`)
- `status`
- `isSpecial`
- `origin`
- `peopleCount`
- `start_date_from`
- `start_date_to`
- `search`

### Report offenses
- `driverId`
- `missionId`
- `offenseType`
- `severity`
- `date_from`
- `date_to`
- `search`

### Operational report
- `driverId`
- `missionId`
- `offenseType`
- `severity`
- `date_from`
- `date_to`
