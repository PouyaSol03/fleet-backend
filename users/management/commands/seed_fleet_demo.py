from __future__ import annotations

import random
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from missions.models import (
    Mission,
    MissionDirection,
    MissionRequest,
    MissionRequestStatus,
    MissionStatus,
    MissionType,
    MissionVehicleType,
)
from reports.models import (
    AUTOMATIC_OFFENSE_TYPES,
    Offense,
    OffenseSeverity,
    OffenseSource,
    OffenseType,
)
from users.constants import ALL_PERMISSION_CODES, DRIVER_PERMISSION_CODES
from users.models import AccessGroup, Driver, DriverStatus
from vehicle.models import (
    InspectionStatus,
    Vehicle,
    VehicleGroup,
    VehicleInspection,
    VehicleStatus,
    VehicleTracking,
    VehicleType,
)

User = get_user_model()

DEMO_MARKER = "[نمونه]"
OLD_DEMO_MARKER = "[DEMO]"

DEMO_USER_PROFILES = {
    "admin": ("آرمان", "مدیرکل"),
    "manager": ("مریم", "مدیر ترابری"),
    "specialist": ("سعید", "کارشناس ناوگان"),
    "staff1": ("نگار", "کارمند عملیات"),
    "staff2": ("رضا", "کارمند پشتیبانی"),
    "inspector": ("الهام", "بازرس فنی"),
    "mechanic": ("حامد", "تعمیرکار"),
    "contractor": ("کاوه", "پیمانکار"),
}

DEMO_DRIVER_NAMES = [
    "علی رضایی",
    "محمد حسینی",
    "حسین کریمی",
    "امیر محمدی",
    "رضا احمدی",
    "مهدی جعفری",
    "مجید عباسی",
    "بهزاد نادری",
]

DEMO_VEHICLE_TYPE_NAMES = [
    "نمونه - سواری",
    "نمونه - ون",
    "نمونه - اتوبوس",
    "نمونه - وانت",
    "نمونه - موتورسیکلت",
]

DEMO_VEHICLE_GROUP_NAMES = [
    "نمونه - ناوگان مرکزی",
    "نمونه - محدوده شمال",
    "نمونه - محدوده جنوب",
    "نمونه - تعمیرات و نگهداری",
]

DEMO_ORIGINS = [
    "ستاد مرکزی",
    "پارکینگ آزادی",
    "ایستگاه شمال",
    "انبار جنوب",
    "فرودگاه مهرآباد",
    "ترمینال شرق",
    "مرکز تعمیرات",
    "ساختمان فناوری",
    "ایستگاه راه آهن",
]

DEMO_DESTINATIONS = [
    "شهرداری منطقه یک",
    "بیمارستان امام خمینی",
    "دانشگاه تهران",
    "نمایشگاه بین المللی",
    "پایانه بیهقی",
    "مرکز لجستیک غرب",
    "پایگاه خدمات شهری",
    "اداره کل حمل و نقل",
    "کارگاه تعمیرات شرق",
    "انبار مرکزی",
    "فرودگاه امام خمینی",
    "میدان ونک",
    "پایانه جنوب",
]

DEMO_PICKUP_POINTS = [
    "ورودی اصلی",
    "نگهبانی غربی",
    "پارکینگ شماره یک",
    "سالن انتظار",
    "در شمالی",
    "محوطه اداری",
]

DEMO_DROPOFF_POINTS = [
    "محل تحویل اسناد",
    "پارکینگ مقصد",
    "ورودی ارباب رجوع",
    "بخش اداری",
    "انبار مقصد",
    "ایستگاه پیاده سازی",
    "درب جنوبی",
    "محوطه بارگیری",
]


DEMO_ADMIN_GROUP = "admin"
DEMO_MANAGER_GROUP = "manager"
DEMO_SPECIALIST_GROUP = "specialist"
DEMO_STAFF_GROUP = "staff"
DEMO_INSPECTOR_GROUP = "inspector"
DEMO_MECHANIC_GROUP = "mechanic"
DEMO_CONTRACTOR_GROUP = "contractor"
DEMO_DRIVER_GROUP = "driver"

DEMO_GROUP_PERMISSION_MAP = {
    DEMO_ADMIN_GROUP: ALL_PERMISSION_CODES,
    DEMO_MANAGER_GROUP: sorted(
        {
            'dashboard.view',
            'users.view',
            'users.create',
            'users.update',
            'access_groups.view',
            'drivers.view',
            'drivers.create',
            'drivers.update',
            'vehicles.view',
            'vehicles.create',
            'vehicles.update',
            'vehicle_types.view',
            'vehicle_groups.view',
            'inspections.view',
            'missions.view',
            'missions.create',
            'missions.update',
            'mission_requests.view',
            'mission_requests.create',
            'mission_requests.update',
            'reports.operational.view',
        }
    ),
    DEMO_SPECIALIST_GROUP: sorted(
        {
            'dashboard.view',
            'users.view',
            'drivers.view',
            'vehicles.view',
            'inspections.view',
            'missions.view',
            'missions.create',
            'missions.update',
            'mission_requests.view',
            'mission_requests.create',
            'mission_requests.update',
        }
    ),
    DEMO_STAFF_GROUP: sorted(
        {
            'dashboard.view',
            'mission_requests.view',
            'mission_requests.create',
            'missions.view',
        }
    ),
    DEMO_INSPECTOR_GROUP: sorted(
        {
            'dashboard.view',
            'drivers.view',
            'vehicles.view',
            'inspections.view',
            'inspections.create',
            'inspections.update',
        }
    ),
    DEMO_MECHANIC_GROUP: sorted(
        {
            'dashboard.view',
            'vehicles.view',
            'inspections.view',
        }
    ),
    DEMO_CONTRACTOR_GROUP: sorted(
        {
            'dashboard.view',
            'drivers.view',
            'vehicles.view',
            'missions.view',
            'mission_requests.view',
            'mission_requests.create',
        }
    ),
    DEMO_DRIVER_GROUP: DRIVER_PERMISSION_CODES,
}


class Command(BaseCommand):
    help = "Seed Persian demo fleet data (users, drivers, vehicles, missions, requests, inspections, reports)."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete previously seeded demo data before creating a new dataset.",
        )
        parser.add_argument(
            "--password",
            default="Demo@12345",
            help="Password for all seeded demo users (default: Demo@12345).",
        )
        parser.add_argument(
            "--missions",
            type=int,
            default=60,
            help="Number of demo missions to generate (default: 60).",
        )
        parser.add_argument(
            "--requests",
            type=int,
            default=24,
            help="Number of demo mission requests to generate (default: 24).",
        )
        parser.add_argument(
            "--offenses",
            type=int,
            default=80,
            help="Number of demo offenses to generate (default: 80).",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        random.seed(42)

        password = options["password"]
        mission_count = max(0, options["missions"])
        request_count = max(0, options["requests"])
        offense_count = max(0, options["offenses"])
        do_reset = options["reset"]

        if do_reset:
            self._reset_demo_data()

        self.stdout.write(self.style.NOTICE("در حال ایجاد داده های نمونه فارسی..."))

        access_groups = self._seed_access_groups()
        users = self._seed_users(access_groups, password)
        drivers = self._seed_drivers(users)
        vehicle_types, vehicle_groups = self._seed_vehicle_taxonomy(users["admin"])
        vehicles = self._seed_vehicles(users["admin"], drivers, vehicle_types, vehicle_groups)
        self._seed_vehicle_inspections(users["inspector"], vehicles)
        missions = self._seed_missions(mission_count, drivers, vehicles, users)
        self._seed_mission_requests(request_count, users, drivers, vehicles, missions)
        self._seed_offenses(offense_count, users["specialist"], missions, drivers, vehicles)
        self._seed_trackings(vehicles, missions)

        self.stdout.write(self.style.SUCCESS("داده های نمونه فارسی با موفقیت ایجاد شدند."))
        self.stdout.write("")
        self.stdout.write(self.style.WARNING("حساب های ورود نمونه:"))
        for key in ["admin", "manager", "specialist", "staff1", "staff2", "inspector", "mechanic", "contractor"]:
            user = users[key]
            self.stdout.write(f"  - {user.username} / {password} ({user.access_group})")
        self.stdout.write("  - demo_driver_01 .. demo_driver_08 / همان رمز عبور")
        self.stdout.write("")
        self.stdout.write(self.style.NOTICE("برای ساخت دوباره داده های نمونه، دستور را با --reset اجرا کنید."))

    def _reset_demo_data(self):
        self.stdout.write(self.style.NOTICE("در حال حذف داده های نمونه قبلی..."))

        demo_users_qs = User.objects.filter(username__startswith="demo_")
        demo_user_ids = list(demo_users_qs.values_list("id", flat=True))

        for marker in [DEMO_MARKER, OLD_DEMO_MARKER]:
            Offense.objects.filter(description__startswith=marker).delete()
            MissionRequest.objects.filter(title__startswith=marker).delete()
            Mission.objects.filter(title__startswith=marker).delete()
            VehicleTracking.objects.filter(notes__startswith=marker).delete()

        VehicleInspection.objects.filter(inspector_name__startswith="تیم بازرسی نمونه").delete()
        VehicleInspection.objects.filter(inspector_name__startswith="Demo").delete()

        Vehicle.objects.filter(model__startswith="خودروی نمونه").delete()
        Vehicle.objects.filter(model__startswith="DEMO-").delete()
        VehicleGroup.objects.filter(name__startswith="نمونه -").delete()
        VehicleGroup.objects.filter(name__startswith="DEMO ").delete()
        VehicleType.objects.filter(name__startswith="نمونه -").delete()
        VehicleType.objects.filter(name__startswith="DEMO ").delete()
        Driver.objects.filter(name__in=DEMO_DRIVER_NAMES).delete()
        Driver.objects.filter(name__startswith="Demo Driver").delete()
        AccessGroup.objects.filter(code__startswith="demo_").delete()

        if demo_user_ids:
            User.objects.filter(id__in=demo_user_ids).delete()

    def _seed_access_groups(self):
        groups_data = [
            ("demo_admin", "گروه نمونه مدیر سامانه", None, DEMO_ADMIN_GROUP),
            ("demo_manager", "گروه نمونه مدیر ترابری", None, DEMO_MANAGER_GROUP),
            ("demo_specialist", "گروه نمونه کارشناس ناوگان", None, DEMO_SPECIALIST_GROUP),
            ("demo_staff", "گروه نمونه کارکنان", None, DEMO_STAFF_GROUP),
            ("demo_inspector", "گروه نمونه بازرسان", None, DEMO_INSPECTOR_GROUP),
            ("demo_mechanic", "گروه نمونه تعمیرکاران", None, DEMO_MECHANIC_GROUP),
            ("demo_contractor", "گروه نمونه پیمانکاران", None, DEMO_CONTRACTOR_GROUP),
            ("demo_driver", "گروه نمونه رانندگان", None, DEMO_DRIVER_GROUP),
        ]

        group_map: dict[str, AccessGroup] = {}
        for code, name, parent_code, group_key in groups_data:
            parent = group_map.get(parent_code) if parent_code else None
            group, _ = AccessGroup.objects.get_or_create(
                code=code,
                defaults={
                    "name": name,
                    "parent": parent,
                    "permission_codes": DEMO_GROUP_PERMISSION_MAP.get(group_key, []),
                    "is_default": False,
                    "is_active": True,
                },
            )
            group.name = name
            group.parent = parent
            group.permission_codes = DEMO_GROUP_PERMISSION_MAP.get(group_key, [])
            group.is_active = True
            group.save()
            group_map[code] = group
        return group_map

    def _upsert_user(
        self,
        username: str,
        access_group: AccessGroup,
        password: str,
        parent: User | None = None,
        first_name: str = "",
        last_name: str = "",
        phone: str | None = None,
        national_code: str | None = None,
        is_superuser: bool = False,
        is_staff: bool = False,
    ) -> User:
        phone = self._get_available_user_value(
            'phone',
            phone,
            username,
            lambda counter: f"09129{counter:06d}",
        )
        national_code = self._get_available_user_value(
            'national_code',
            national_code,
            username,
            lambda counter: f"9000{counter:06d}",
        )
        user, _ = User.objects.get_or_create(
            username=username,
            defaults={
                "email": f"{username}@demo.local",
            },
        )
        user.access_group = access_group
        user.parent = parent
        user.first_name = first_name
        user.last_name = last_name
        user.phone = phone
        user.national_code = national_code
        user.is_active = True
        user.is_superuser = is_superuser
        user.is_staff = is_staff or is_superuser
        user.set_password(password)
        user.save()
        return user

    def _get_available_user_value(self, field: str, preferred: str | None, username: str, fallback_factory) -> str | None:
        if not preferred:
            return preferred

        candidate = preferred
        counter = 1
        while User.objects.filter(**{field: candidate}).exclude(username=username).exists():
            candidate = fallback_factory(counter)
            counter += 1
        return candidate

    def _seed_users(self, access_groups, password):
        admin = self._upsert_user(
            username="demo_admin",
            access_group=access_groups["demo_admin"],
            password=password,
            first_name=DEMO_USER_PROFILES["admin"][0],
            last_name=DEMO_USER_PROFILES["admin"][1],
            phone="09120000001",
            national_code="1000000001",
            is_superuser=True,
            is_staff=True,
        )
        manager = self._upsert_user(
            username="demo_manager",
            access_group=access_groups["demo_manager"],
            password=password,
            parent=admin,
            first_name=DEMO_USER_PROFILES["manager"][0],
            last_name=DEMO_USER_PROFILES["manager"][1],
            phone="09120000002",
            national_code="1000000002",
        )
        specialist = self._upsert_user(
            username="demo_specialist",
            access_group=access_groups["demo_specialist"],
            password=password,
            parent=manager,
            first_name=DEMO_USER_PROFILES["specialist"][0],
            last_name=DEMO_USER_PROFILES["specialist"][1],
            phone="09120000003",
            national_code="1000000003",
        )
        staff1 = self._upsert_user(
            username="demo_staff_01",
            access_group=access_groups["demo_staff"],
            password=password,
            parent=specialist,
            first_name=DEMO_USER_PROFILES["staff1"][0],
            last_name=DEMO_USER_PROFILES["staff1"][1],
            phone="09120000004",
            national_code="1000000004",
        )
        staff2 = self._upsert_user(
            username="demo_staff_02",
            access_group=access_groups["demo_staff"],
            password=password,
            parent=specialist,
            first_name=DEMO_USER_PROFILES["staff2"][0],
            last_name=DEMO_USER_PROFILES["staff2"][1],
            phone="09120000005",
            national_code="1000000005",
        )
        inspector = self._upsert_user(
            username="demo_inspector",
            access_group=access_groups["demo_inspector"],
            password=password,
            parent=manager,
            first_name=DEMO_USER_PROFILES["inspector"][0],
            last_name=DEMO_USER_PROFILES["inspector"][1],
            phone="09120000006",
            national_code="1000000006",
        )
        mechanic = self._upsert_user(
            username="demo_mechanic",
            access_group=access_groups["demo_mechanic"],
            password=password,
            parent=manager,
            first_name=DEMO_USER_PROFILES["mechanic"][0],
            last_name=DEMO_USER_PROFILES["mechanic"][1],
            phone="09120000007",
            national_code="1000000007",
        )
        contractor = self._upsert_user(
            username="demo_contractor",
            access_group=access_groups["demo_contractor"],
            password=password,
            parent=manager,
            first_name=DEMO_USER_PROFILES["contractor"][0],
            last_name=DEMO_USER_PROFILES["contractor"][1],
            phone="09120000008",
            national_code="1000000008",
        )

        driver_users = []
        for idx in range(1, 9):
            driver_users.append(
                self._upsert_user(
                    username=f"demo_driver_{idx:02d}",
                    access_group=access_groups["demo_driver"],
                    password=password,
                    parent=contractor if idx <= 4 else manager,
                    first_name=DEMO_DRIVER_NAMES[idx - 1].split()[0],
                    last_name=DEMO_DRIVER_NAMES[idx - 1].split()[1],
                    phone=f"09121000{idx:03d}",
                    national_code=f"2000000{idx:03d}",
                )
            )

        return {
            "admin": admin,
            "manager": manager,
            "specialist": specialist,
            "staff1": staff1,
            "staff2": staff2,
            "inspector": inspector,
            "mechanic": mechanic,
            "contractor": contractor,
            "driver_users": driver_users,
        }

    def _seed_drivers(self, users):
        today = timezone.localdate()
        drivers = []
        for idx, driver_user in enumerate(users["driver_users"], start=1):
            driver, _ = Driver.objects.get_or_create(
                user=driver_user,
                defaults={
                    "name": DEMO_DRIVER_NAMES[idx - 1],
                    "phone": driver_user.phone or "",
                    "status": DriverStatus.ACTIVE if idx % 5 else DriverStatus.INACTIVE,
                    "start_date": today - timedelta(days=120 + idx * 7),
                    "score": Decimal(str(round(6 + (idx % 4) * 0.8, 1))),
                    "created_by": users["manager"],
                },
            )
            driver.name = DEMO_DRIVER_NAMES[idx - 1]
            driver.phone = driver_user.phone or ""
            driver.status = DriverStatus.ACTIVE if idx % 5 else DriverStatus.INACTIVE
            driver.start_date = today - timedelta(days=120 + idx * 7)
            driver.score = Decimal(str(round(6 + (idx % 4) * 0.8, 1)))
            driver.created_by = users["manager"]
            driver.save()
            drivers.append(driver)
        return drivers

    def _seed_vehicle_taxonomy(self, actor):
        types = []
        groups = []
        for name in DEMO_VEHICLE_TYPE_NAMES:
            obj, _ = VehicleType.objects.get_or_create(
                name=name,
                defaults={"description": f"نوع وسیله نقلیه {name}", "created_by": actor},
            )
            obj.description = f"نوع وسیله نقلیه {name}"
            obj.created_by = actor
            obj.save()
            types.append(obj)
        for name in DEMO_VEHICLE_GROUP_NAMES:
            obj, _ = VehicleGroup.objects.get_or_create(
                name=name,
                defaults={"description": f"گروه ناوگان {name}", "created_by": actor},
            )
            obj.description = f"گروه ناوگان {name}"
            obj.created_by = actor
            obj.save()
            groups.append(obj)
        return types, groups

    def _seed_vehicles(self, actor, drivers, vehicle_types, vehicle_groups):
        vehicles = []
        for idx in range(1, 19):
            assigned_driver = drivers[(idx - 1) % len(drivers)] if idx <= 12 else None
            vehicle, _ = Vehicle.objects.get_or_create(
                model=f"خودروی نمونه {idx:02d}",
                defaults={
                    "vehicle_type": random.choice(vehicle_types),
                    "group": random.choice(vehicle_groups),
                    "plate_number": f"نمونه-{idx:03d}",
                    "capacity": random.randint(2, 20),
                    "status": random.choice(
                        [
                            VehicleStatus.ACTIVE,
                            VehicleStatus.ACTIVE,
                            VehicleStatus.MAINTENANCE,
                            VehicleStatus.INACTIVE,
                        ]
                    ),
                    "assigned_driver": assigned_driver,
                    "parking_place": f"محوطه {random.choice(['الف', 'ب', 'ج'])}",
                    "station_place": "ستاد مرکزی",
                    "mission_place": "",
                    "first_kilometer": 1000 + idx * 500,
                    "current_kilometer": 1000 + idx * 500 + random.randint(1000, 12000),
                    "gas_liters": Decimal(str(round(random.uniform(10, 70), 2))),
                    "insurance_provider": "بیمه نمونه ایرانیان",
                    "insurance_policy_number": f"بیمه-نمونه-{idx:04d}",
                    "insurance_expiry_date": timezone.localdate() + timedelta(days=90 + idx),
                    "latitude": Decimal(str(round(35.70 + random.random() * 0.2, 6))),
                    "longitude": Decimal(str(round(51.30 + random.random() * 0.2, 6))),
                    "created_by": actor,
                },
            )
            vehicle.vehicle_type = random.choice(vehicle_types)
            vehicle.group = random.choice(vehicle_groups)
            vehicle.plate_number = f"نمونه-{idx:03d}"
            vehicle.capacity = random.randint(2, 20)
            vehicle.status = random.choice(
                [VehicleStatus.ACTIVE, VehicleStatus.ACTIVE, VehicleStatus.MAINTENANCE, VehicleStatus.INACTIVE]
            )
            vehicle.assigned_driver = assigned_driver
            vehicle.parking_place = f"محوطه {random.choice(['الف', 'ب', 'ج'])}"
            vehicle.station_place = "ستاد مرکزی"
            vehicle.current_kilometer = max(vehicle.first_kilometer, vehicle.first_kilometer + random.randint(1000, 12000))
            vehicle.gas_liters = Decimal(str(round(random.uniform(10, 70), 2)))
            vehicle.latitude = Decimal(str(round(35.70 + random.random() * 0.2, 6)))
            vehicle.longitude = Decimal(str(round(51.30 + random.random() * 0.2, 6)))
            vehicle.created_by = actor
            vehicle.save()

            linked_drivers = [assigned_driver] if assigned_driver else []
            if random.random() > 0.6:
                linked_drivers.append(random.choice(drivers))
            vehicle.drivers.set([d for d in linked_drivers if d])

            vehicles.append(vehicle)
        return vehicles

    def _seed_vehicle_inspections(self, actor, vehicles):
        today = timezone.localdate()
        for vehicle in vehicles:
            for shift in [30, 5]:
                inspection_date = today - timedelta(days=shift + random.randint(0, 25))
                status = random.choice(
                    [InspectionStatus.PASSED, InspectionStatus.PASSED, InspectionStatus.NEEDS_REPAIR, InspectionStatus.FAILED]
                )
                VehicleInspection.objects.create(
                    vehicle=vehicle,
                    inspection_date=inspection_date,
                    status=status,
                    inspector_name="تیم بازرسی نمونه",
                    inspection_report=f"{DEMO_MARKER} گزارش بازدید فنی برای {vehicle.model}",
                    next_inspection_date=inspection_date + timedelta(days=30),
                    created_by=actor,
                )

    def _seed_missions(self, count, drivers, vehicles, users):
        today = timezone.localdate()
        missions = []
        candidate_vehicles = [vehicle for vehicle in vehicles if vehicle.assigned_driver_id]
        passengers_pool = [users["staff1"], users["staff2"], users["specialist"], users["mechanic"], users["inspector"]]

        for idx in range(1, count + 1):
            vehicle = random.choice(candidate_vehicles)
            driver = vehicle.assigned_driver or random.choice(drivers)
            start_date = today + timedelta(days=random.randint(-40, 50))
            duration = random.randint(0, 3)
            end_date = start_date + timedelta(days=duration) if duration else None
            status = random.choice(
                [MissionStatus.PLANNED, MissionStatus.ACTIVE, MissionStatus.DONE, MissionStatus.CANCELED]
            )
            passenger_count = random.randint(1, min(4, len(passengers_pool)))
            passengers = random.sample(passengers_pool, k=passenger_count)
            origin = DEMO_ORIGINS[idx % len(DEMO_ORIGINS)]
            destination = DEMO_DESTINATIONS[idx % len(DEMO_DESTINATIONS)]
            pickup_points = [
                DEMO_PICKUP_POINTS[idx % len(DEMO_PICKUP_POINTS)],
                DEMO_PICKUP_POINTS[(idx + 1) % len(DEMO_PICKUP_POINTS)],
            ]
            dropoff_points = [DEMO_DROPOFF_POINTS[idx % len(DEMO_DROPOFF_POINTS)]]

            mission = Mission.objects.create(
                title=f"{DEMO_MARKER} ماموریت شماره {idx:03d}",
                driver=driver,
                vehicle=vehicle,
                vehicle_type=random.choice([MissionVehicleType.IN_CITY, MissionVehicleType.OUT_OF_CITY]),
                mission_type=random.choice([MissionType.SINGLE, MissionType.PERIODIC]),
                is_special=bool(idx % 7 == 0),
                origin=origin,
                destination=destination,
                pickup_points=pickup_points,
                dropoff_points=dropoff_points,
                origin_points=[{"address": origin}],
                destination_points=[{"address": destination}],
                direction=random.choice([MissionDirection.ONE_WAY, MissionDirection.ROUND_TRIP]),
                driver_wait_minutes=random.choice([0, 5, 10, 15, 20]),
                people_count=max(passenger_count, random.randint(passenger_count, passenger_count + 2)),
                start_date=start_date,
                end_date=end_date,
                status=status,
                notes=f"{DEMO_MARKER} یادداشت خودکار ماموریت شماره {idx}",
            )
            mission.passengers.set(passengers)
            missions.append(mission)

        return missions

    def _seed_mission_requests(self, count, users, drivers, vehicles, missions):
        today = timezone.localdate()
        requester_pool = [users["staff1"], users["staff2"], users["contractor"], users["specialist"]]
        reviewer_pool = [users["manager"], users["specialist"], users["admin"]]
        mission_pool = missions.copy()
        random.shuffle(mission_pool)
        mission_index = 0

        for idx in range(1, count + 1):
            requester = random.choice(requester_pool)
            vehicle = random.choice(vehicles)
            status = random.choice(
                [
                    MissionRequestStatus.PENDING,
                    MissionRequestStatus.PENDING,
                    MissionRequestStatus.APPROVED,
                    MissionRequestStatus.REJECTED,
                ]
            )
            reviewed_by = random.choice(reviewer_pool) if status != MissionRequestStatus.PENDING else None
            converted_mission = None
            if status == MissionRequestStatus.APPROVED and mission_index < len(mission_pool):
                converted_mission = mission_pool[mission_index]
                mission_index += 1
            origin = DEMO_ORIGINS[(idx + 2) % len(DEMO_ORIGINS)]
            destination = DEMO_DESTINATIONS[(idx + 3) % len(DEMO_DESTINATIONS)]
            pickup_points = [DEMO_PICKUP_POINTS[idx % len(DEMO_PICKUP_POINTS)]]
            dropoff_points = [DEMO_DROPOFF_POINTS[(idx + 2) % len(DEMO_DROPOFF_POINTS)]]

            request_obj = MissionRequest.objects.create(
                requested_by=requester,
                reviewed_by=reviewed_by,
                converted_mission=converted_mission,
                vehicle=vehicle,
                title=f"{DEMO_MARKER} درخواست ماموریت شماره {idx:03d}",
                vehicle_type=random.choice([MissionVehicleType.IN_CITY, MissionVehicleType.OUT_OF_CITY]),
                mission_type=random.choice([MissionType.SINGLE, MissionType.PERIODIC]),
                is_special=bool(idx % 8 == 0),
                origin=origin,
                destination=destination,
                pickup_points=pickup_points,
                dropoff_points=dropoff_points,
                origin_points=[{"address": origin}],
                destination_points=[{"address": destination}],
                direction=random.choice([MissionDirection.ONE_WAY, MissionDirection.ROUND_TRIP]),
                driver_wait_minutes=random.choice([0, 5, 10, 20]),
                people_count=random.randint(1, 6),
                start_date=today + timedelta(days=random.randint(-15, 35)),
                end_date=None,
                status=status,
                notes=f"{DEMO_MARKER} توضیحات درخواست ماموریت شماره {idx}",
                admin_note=f"{DEMO_MARKER} یادداشت بررسی درخواست شماره {idx}" if reviewed_by else "",
            )
            passenger_candidates = [users["staff1"], users["staff2"], users["mechanic"], users["inspector"]]
            request_obj.passengers.set(random.sample(passenger_candidates, k=random.randint(1, min(3, len(passenger_candidates)))))

    def _seed_offenses(self, count, actor, missions, drivers, vehicles):
        offense_types = [choice[0] for choice in OffenseType.choices]
        today = timezone.now()

        for idx in range(1, count + 1):
            mission = random.choice(missions)
            driver = mission.driver or random.choice(drivers)
            vehicle = mission.vehicle or random.choice(vehicles)
            source = random.choice([OffenseSource.AUTOMATIC, OffenseSource.STAFF, OffenseSource.INSPECTION])
            if source == OffenseSource.AUTOMATIC:
                offense_type = random.choice(list(AUTOMATIC_OFFENSE_TYPES))
            else:
                offense_type = random.choice(offense_types)

            Offense.objects.create(
                driver=driver,
                mission=mission,
                offense_type=offense_type,
                source=source,
                severity=random.choice([OffenseSeverity.LOW, OffenseSeverity.MEDIUM, OffenseSeverity.HIGH, OffenseSeverity.CRITICAL]),
                vehicle=vehicle,
                distance_km=Decimal(str(round(random.uniform(0.5, 75), 2))),
                latitude=Decimal(str(round(35.60 + random.random() * 0.3, 6))),
                longitude=Decimal(str(round(51.20 + random.random() * 0.3, 6))),
                offense_time=today - timedelta(days=random.randint(0, 90), minutes=random.randint(0, 1440)),
                description=f"{DEMO_MARKER} رخداد تخلف شماره {idx}",
                registered_by=actor,
            )

    def _seed_trackings(self, vehicles, missions):
        now = timezone.now()
        for idx, vehicle in enumerate(vehicles, start=1):
            for point in range(3):
                VehicleTracking.objects.create(
                    vehicle=vehicle,
                    latitude=Decimal(str(round(float(vehicle.latitude or 35.7) + random.uniform(-0.01, 0.01), 6))),
                    longitude=Decimal(str(round(float(vehicle.longitude or 51.4) + random.uniform(-0.01, 0.01), 6))),
                    speed_kmh=random.randint(0, 110),
                    kilometer=max(vehicle.first_kilometer, vehicle.current_kilometer - random.randint(0, 300)),
                    gas_liters=Decimal(str(round(random.uniform(5, 70), 2))),
                    reported_at=now - timedelta(hours=point * 4 + idx),
                    notes=f"{DEMO_MARKER} نقطه رهگیری شماره {point + 1}",
                    mission=random.choice(missions) if missions and idx % 2 else None,
                )
