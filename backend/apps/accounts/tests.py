from django.db import IntegrityError, transaction
from django.test import TestCase

from .models import User, UserRole


class UserRoleStaffConstraintTest(TestCase):
    def test_create_superuser_is_admin_and_staff(self):
        user = User.objects.create_superuser(
            "admin1", password="pass1234!", full_name="관리자"
        )
        self.assertEqual(user.role, UserRole.ADMIN)
        self.assertTrue(user.is_staff)

    def test_worker_with_staff_rejected(self):
        # TC-14 ①
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(
                "worker1", password="pass1234!", full_name="작업자", is_staff=True
            )

    def test_admin_without_staff_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(
                "admin2", password="pass1234!", full_name="관리자", role=UserRole.ADMIN
            )
