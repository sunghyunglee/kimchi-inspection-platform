from datetime import timedelta

from apps.accounts.models import User, UserRole
from apps.alerts.models import Alert, AlertStatus, AlertType
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from . import services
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


class MonitorMotionTest(TestCase):
    """
    PL-08 2·3단계 (12 문서 5.8): 감시 카메라 최신 값 3개
    """

    def setUp(self):
        self.monitor = Device.objects.create(
            device_code="MON-01",
            device_name="감시 카메라",
            device_role=DeviceRole.MONITOR,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        self.t0 = timezone.now().replace(microsecond=0)

    def test_motion_starts_flow(self):
        services.update_monitor_motion(self.monitor, self.t0, moving=True)
        self.monitor.refresh_from_db()
        self.assertEqual(self.monitor.last_seen_at, self.t0)
        self.assertEqual(self.monitor.last_motion_at, self.t0)
        self.assertEqual(self.monitor.motion_started_at, self.t0)

    def test_flow_keeps_start(self):
        services.update_monitor_motion(self.monitor, self.t0, moving=True)
        later = self.t0 + timedelta(seconds=10)
        services.update_monitor_motion(self.monitor, later, moving=True)
        self.monitor.refresh_from_db()
        self.assertEqual(self.monitor.last_motion_at, later)
        self.assertEqual(self.monitor.motion_started_at, self.t0)

    def test_motion_after_silence_starts_new_flow(self):
        # 영상이 끊겨 흐름 끝을 적지 못한 채 다음 날 다시 움직여도 새 흐름
        services.update_monitor_motion(self.monitor, self.t0, moving=True)
        later = self.t0 + timedelta(hours=20)
        services.update_monitor_motion(self.monitor, later, moving=True)
        self.monitor.refresh_from_db()
        self.assertEqual(self.monitor.motion_started_at, later)
        self.assertEqual(self.monitor.last_motion_at, later)

    def test_flow_ends_after_window(self):
        services.update_monitor_motion(self.monitor, self.t0, moving=True)
        # 1분까지는 흐르는 중, 1분 넘게 움직임이 없으면 흐름 끝 (영상 수신은 계속)
        services.update_monitor_motion(
            self.monitor, self.t0 + timedelta(seconds=60), moving=False
        )
        self.assertEqual(self.monitor.motion_started_at, self.t0)
        end = self.t0 + timedelta(seconds=70)
        services.update_monitor_motion(self.monitor, end, moving=False)
        self.monitor.refresh_from_db()
        self.assertIsNone(self.monitor.motion_started_at)
        self.assertEqual(self.monitor.last_motion_at, self.t0)
        self.assertEqual(self.monitor.last_seen_at, end)


class DeviceAPITest(APITestCase):
    """
    카메라 관리 API (SCR-06): 관리자만, 같은 역할 사용 중 1대는 409
    """

    list_url = reverse("device-list")

    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            "admin1",
            password="kimchi-line-01",
            full_name="김관리",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.cam1 = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )

    def setUp(self):
        self.client.force_authenticate(self.admin)

    def detail_url(self, device):
        return reverse("device-detail", args=[device.pk])

    def new_camera(self, **extra):
        data = {
            "device_code": "CAM-03",
            "device_name": "검사 카메라 예비",
            "device_role": DeviceRole.INSPECTION,
            "device_type": DeviceType.USB,
        }
        data.update(extra)
        return data

    def test_without_token_rejected(self):
        self.client.force_authenticate(None)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_worker_forbidden(self):
        self.client.force_authenticate(self.worker)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(str(response.data["detail"]), "관리자만 사용할 수 있습니다.")

    def test_list(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data[0]["device_code"], "CAM-01")
        self.assertIn("last_seen_at", response.data[0])

    def test_create_inactive(self):
        response = self.client.post(self.list_url, self.new_camera(), format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertFalse(response.data["is_active"])
        self.assertIsNone(response.data["last_seen_at"])

    def test_create_active_same_role_conflict(self):
        response = self.client.post(
            self.list_url, self.new_camera(is_active=True), format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("CAM-01", str(response.data["detail"]))
        self.assertFalse(Device.objects.filter(device_code="CAM-03").exists())

    def test_create_active_other_role(self):
        data = self.new_camera(
            device_code="CAM-02",
            device_role=DeviceRole.MONITOR,
            is_active=True,
        )
        response = self.client.post(self.list_url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(response.data["is_active"])

    def test_create_duplicate_code_rejected(self):
        response = self.client.post(
            self.list_url, self.new_camera(device_code="CAM-01"), format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("device_code", response.data)

    def test_last_seen_at_read_only(self):
        response = self.client.post(
            self.list_url,
            self.new_camera(last_seen_at="2026-12-09T08:00:00+09:00"),
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIsNone(response.data["last_seen_at"])

    def test_activate_same_role_conflict(self):
        spare = Device.objects.create(**self.new_camera())
        response = self.client.patch(
            self.detail_url(spare), {"is_active": True}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        spare.refresh_from_db()
        self.assertFalse(spare.is_active)

    def test_swap_after_deactivate(self):
        # 자동 교체 없음: 기존 카메라를 먼저 사용 중지하고 새 카메라를 지정
        spare = Device.objects.create(**self.new_camera())
        response = self.client.patch(
            self.detail_url(self.cam1), {"is_active": False}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        response = self.client.patch(
            self.detail_url(spare), {"is_active": True}, format="json"
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["is_active"])

    def test_role_and_code_not_changed_by_patch(self):
        response = self.client.patch(
            self.detail_url(self.cam1),
            {"device_name": "검사 카메라 1번", "device_role": DeviceRole.MONITOR},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.cam1.refresh_from_db()
        self.assertEqual(self.cam1.device_name, "검사 카메라 1번")
        self.assertEqual(self.cam1.device_role, DeviceRole.INSPECTION)

    def test_put_and_delete_not_allowed(self):
        url = self.detail_url(self.cam1)
        self.assertEqual(
            self.client.put(url, {}, format="json").status_code,
            status.HTTP_405_METHOD_NOT_ALLOWED,
        )
        self.assertEqual(
            self.client.delete(url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED
        )

    def test_alerts_recent_days_without_unknown(self):
        now = timezone.now()
        gap = Alert.objects.create(
            device=self.cam1,
            alert_type=AlertType.INSPECTION_GAP,
            message="검사 공백: 검사 카메라를 확인하세요",
            gap_started_at=now - timedelta(minutes=10),
        )
        old = Alert.objects.create(
            device=self.cam1,
            alert_type=AlertType.INSPECTION_GAP,
            message="검사 공백: 검사 카메라를 확인하세요",
            status=AlertStatus.RESOLVED,
            gap_started_at=now - timedelta(days=9),
            gap_ended_at=now - timedelta(days=9),
            resolved_at=now - timedelta(days=9),
        )
        Alert.objects.filter(pk=old.pk).update(created_at=now - timedelta(days=9))
        url = reverse("device-alerts", args=[self.cam1.pk])

        response = self.client.get(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([row["id"] for row in response.data], [gap.pk])
        self.assertIsNone(response.data[0]["resolved_by_name"])

        response = self.client.get(url, {"days": 10})
        self.assertEqual(len(response.data), 2)

    def test_alerts_days_out_of_range(self):
        url = reverse("device-alerts", args=[self.cam1.pk])
        response = self.client.get(url, {"days": 0})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("days", response.data)


class DevicePageTest(TestCase):
    """
    SCR-06 카메라 관리 화면 (/dashboard/devices/)
    화면은 토큰 없이 열리고, 역할 확인은 devices.js의 loadCurrentUser("ADMIN"), 실제 권한 검사는 카메라 API
    """

    url = reverse("device-page")

    def test_device_page(self):
        response = self.client.get(self.url)
        self.assertEqual(self.url, "/dashboard/devices/")
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "devices/devices.html")
        for element_id in [
            "modelBadge",
            "refreshButton",
            "deviceTableBody",
            "devicePager",
            "monitorPanel",
            "alertTableBody",
            "alertHistoryPager",
            "readyList",
            "registerForm",
        ]:
            self.assertContains(response, f'id="{element_id}"')
        self.assertContains(response, "js/devices.js")

    def test_header_and_admin_tabs(self):
        # 공통 헤더는 「관리자」 메뉴가 지금 영역 (작업자에게는 api.js가 숨김),
        # 카메라 관리는 관리자 탭에서 (SCR-05 결정 ③, 열린 경보 숫자는 대시보드에서만)
        response = self.client.get(self.url)
        self.assertContains(
            response,
            '<a href="/dashboard/" data-role="ADMIN" hidden aria-current="page">관리자</a>',
            html=True,
        )
        self.assertContains(
            response,
            '<a class="tab is-current" href="/dashboard/devices/" aria-current="page">카메라 관리</a>',
            html=True,
        )
        self.assertContains(
            response, '<a class="tab" href="/dashboard/">대시보드</a>', html=True
        )
        self.assertNotContains(response, 'id="openAlertCount"')

    def test_page_elements_do_not_use_data_role(self):
        # api.js loadCurrentUser가 [data-role] 요소를 역할에 따라 숨김 → 화면 요소는 data-device-role
        response = self.client.get(self.url)
        content = response.content.decode().split("</header>", 1)[1]
        self.assertNotIn("data-role", content)
