from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from .models import Device, DeviceRole, DeviceType


class DeviceConstraintTest(TestCase):
    def make_device(self, code, role, is_active=False, **extra):
        return Device.objects.create(
            device_code=code,
            device_name=code,
            device_role=role,
            device_type=DeviceType.MOCK,
            is_active=is_active,
            **extra,
        )

    def test_two_active_same_role_rejected(self):
        # CK-03
        self.make_device("CAM-01", DeviceRole.INSPECTION, is_active=True)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_device("CAM-03", DeviceRole.INSPECTION, is_active=True)

    def test_one_active_per_role_allowed(self):
        self.make_device("CAM-01", DeviceRole.INSPECTION, is_active=True)
        self.make_device("CAM-02", DeviceRole.MONITOR, is_active=True)
        self.assertEqual(Device.objects.filter(is_active=True).count(), 2)

    def test_inactive_devices_allowed(self):
        self.make_device("CAM-01", DeviceRole.INSPECTION)
        self.make_device("CAM-03", DeviceRole.INSPECTION)
        self.assertEqual(Device.objects.filter(is_active=False).count(), 2)

    def test_inspection_motion_rejected(self):
        # CK-17
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_device(
                "CAM-01", DeviceRole.INSPECTION, last_motion_at=timezone.now()
            )

    def test_invalid_role_rejected(self):
        # CK-02
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_device("CAM-09", "CAMERA")
