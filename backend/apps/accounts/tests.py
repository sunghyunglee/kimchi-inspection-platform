from django.contrib import admin
from django.contrib.auth.models import Permission
from django.db import IntegrityError, transaction
from django.test import RequestFactory, TestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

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


class UserFieldLabelTest(TestCase):
    def test_inherited_fields_use_table_spec_labels(self):
        # 테이블 명세서 "사용자 정보"의 논리명
        labels = {
            "username": "아이디",
            "email": "이메일",
            "is_staff": "스태프여부",
            "is_superuser": "최고관리자여부",
            "is_active": "사용여부",
            "last_login": "최종로그인일시",
            "date_joined": "가입일시",
        }
        for name, label in labels.items():
            self.assertEqual(User._meta.get_field(name).verbose_name, label)


class SignupAPITest(APITestCase):
    url = reverse("signup-api")

    def signup_data(self, **overrides):
        data = {
            "username": "worker1",
            "full_name": "김작업",
            "email": "",
            "password": "kimchi-line-01",
            "password_confirm": "kimchi-line-01",
        }
        data.update(overrides)
        return data

    def test_signup_creates_pending_worker(self):
        # 역할을 보내도 무시되고 작업자·승인 대기로 가입
        response = self.client.post(
            self.url, self.signup_data(role=UserRole.ADMIN), format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertNotIn("password", response.data)
        user = User.objects.get(username="worker1")
        self.assertEqual(user.role, UserRole.WORKER)
        self.assertFalse(user.is_active)
        self.assertFalse(user.is_staff)
        self.assertTrue(user.check_password("kimchi-line-01"))

    def test_password_mismatch_rejected(self):
        response = self.client.post(
            self.url, self.signup_data(password_confirm="other-pass-01"), format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password_confirm", response.data)

    def test_weak_password_rejected(self):
        response = self.client.post(
            self.url,
            self.signup_data(password="1234", password_confirm="1234"),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", response.data)

    def test_full_name_required(self):
        response = self.client.post(
            self.url, self.signup_data(full_name=""), format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("full_name", response.data)

    def test_duplicate_username_rejected(self):
        User.objects.create_user("worker1", password="pass1234!", full_name="기존")
        response = self.client.post(self.url, self.signup_data(), format="json")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["username"], ["이미 사용 중인 아이디입니다."])


class LoginAPITest(APITestCase):
    url = reverse("token-api")

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.pending = User.objects.create_user(
            "worker2", password="kimchi-line-02", full_name="이대기", is_active=False
        )

    def login(self, username, password):
        return self.client.post(
            self.url, {"username": username, "password": password}, format="json"
        )

    def test_login_returns_tokens(self):
        response = self.login("worker1", "kimchi-line-01")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)
        self.assertIn("refresh", response.data)

    def test_wrong_password_rejected(self):
        response = self.login("worker1", "wrong-pass-01")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(
            response.data["detail"], "아이디 또는 비밀번호가 맞지 않습니다."
        )

    def test_pending_account_rejected(self):
        response = self.login("worker2", "kimchi-line-02")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(
            response.data["detail"], "관리자 승인 후 로그인할 수 있습니다."
        )

    def test_pending_account_with_wrong_password_hides_status(self):
        response = self.login("worker2", "wrong-pass-01")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(
            response.data["detail"], "아이디 또는 비밀번호가 맞지 않습니다."
        )

    def test_login_updates_last_login(self):
        self.assertIsNone(self.worker.last_login)
        self.login("worker1", "kimchi-line-01")
        self.worker.refresh_from_db()
        self.assertIsNotNone(self.worker.last_login)

    def test_refresh_returns_new_access(self):
        refresh = self.login("worker1", "kimchi-line-01").data["refresh"]
        response = self.client.post(
            reverse("token-refresh-api"), {"refresh": refresh}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("access", response.data)


class MeAPITest(APITestCase):
    url = reverse("me-api")

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )

    def test_me_returns_role(self):
        access = self.client.post(
            reverse("token-api"),
            {"username": "worker1", "password": "kimchi-line-01"},
            format="json",
        ).data["access"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["username"], "worker1")
        self.assertEqual(response.data["full_name"], "김작업")
        self.assertEqual(response.data["role"], UserRole.WORKER)

    def test_me_without_token_rejected(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class UserAdminPermissionTest(TestCase):
    """
    /admin/ 가입 승인: 최고관리자는 모든 칸, 권한을 받은 관리자는 작업자 승인만
    """

    @classmethod
    def setUpTestData(cls):
        cls.superuser = User.objects.create_superuser(
            "root", password="pass1234!", full_name="최고관리자"
        )
        cls.manager = User.objects.create_user(
            "manager1",
            password="pass1234!",
            full_name="박관리",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        cls.manager.user_permissions.add(
            *Permission.objects.filter(codename__in=["view_user", "change_user"])
        )
        cls.pending = User.objects.create_user(
            "worker1", password="pass1234!", full_name="김작업", is_active=False
        )

    def setUp(self):
        self.model_admin = admin.site._registry[User]

    def request_by(self, user):
        request = RequestFactory().get("/admin/")
        request.user = user
        return request

    def test_superuser_can_edit_privilege_fields(self):
        readonly = self.model_admin.get_readonly_fields(
            self.request_by(self.superuser), self.pending
        )
        self.assertNotIn("role", readonly)
        self.assertNotIn("is_superuser", readonly)

    def test_manager_cannot_edit_privilege_fields(self):
        readonly = self.model_admin.get_readonly_fields(
            self.request_by(self.manager), self.pending
        )
        for field in self.model_admin.superuser_only_fields:
            self.assertIn(field, readonly)

    def test_manager_can_change_worker_only(self):
        request = self.request_by(self.manager)
        self.assertTrue(self.model_admin.has_change_permission(request, self.pending))
        self.assertFalse(
            self.model_admin.has_change_permission(request, self.superuser)
        )
        self.assertFalse(self.model_admin.has_change_permission(request, self.manager))

    def test_manager_approves_worker_in_admin(self):
        # 승인(is_active)과 함께 role·is_staff를 보내도 읽기 전용이라 바뀌지 않음
        self.client.force_login(self.manager)
        url = reverse("admin:accounts_user_change", args=[self.pending.pk])
        response = self.client.post(
            url,
            {
                "username": "worker1",
                "full_name": "김작업",
                "email": "",
                "is_active": "on",
                "role": UserRole.ADMIN,
                "is_staff": "on",
                "date_joined_0": "2026-12-08",
                "date_joined_1": "07:50:00",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.pending.refresh_from_db()
        self.assertTrue(self.pending.is_active)
        self.assertEqual(self.pending.role, UserRole.WORKER)
        self.assertFalse(self.pending.is_staff)


class AuthPageTest(TestCase):
    """로그인·회원가입 화면은 토큰 없이 열린다 (토큰 확인은 브라우저 JS에서 함)."""

    def test_login_page(self):
        response = self.client.get(reverse("login-page"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/login.html")
        self.assertContains(response, 'id="loginForm"')
        self.assertContains(response, "js/login.js")

    def test_signup_page(self):
        response = self.client.get(reverse("signup-page"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "accounts/signup.html")
        self.assertContains(response, 'id="signupForm"')
        self.assertContains(response, "js/signup.js")
