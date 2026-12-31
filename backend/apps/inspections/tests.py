import ast
import hashlib
import json
import os
import shutil
import tempfile
import uuid
from datetime import UTC, date, datetime, timedelta
from io import BytesIO, StringIO
from pathlib import Path
from unittest import mock

import requests
from apps.accounts.models import User, UserRole
from apps.ai_gateway.models import AIModel, RawInferenceLog
from apps.ai_gateway.services import MOCK_RESPONSE, PredictResult
from apps.alerts.models import Alert, AlertStatus, AlertType
from apps.analytics.services import close_day
from apps.devices.models import Device, DeviceRole, DeviceType
from celery.exceptions import SoftTimeLimitExceeded
from config import celery_app
from config.celery import expose_worker_metrics
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.core.management.base import SystemCheckError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from kombu.exceptions import OperationalError
from PIL import Image
from prometheus_client import REGISTRY
from redis.exceptions import ConnectionError as RedisConnectionError
from rest_framework import status
from rest_framework.test import APITestCase

from . import metrics, services, tasks
from .checks import check_inspection_interval
from .models import (
    Decision,
    DecisionCorrection,
    DetectionResult,
    FinalSource,
    InferenceEvent,
    InspectionJob,
    InspectionSession,
    JobStatus,
    ManualReview,
    ReviewDecision,
    SessionStatus,
)
from .serializers import LiveStateSerializer


class InspectionSessionConstraintTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="pass1234!", full_name="작업자"
        )

    def make_stopped_session(self):
        return InspectionSession.objects.create(
            started_by=self.worker,
            ended_by=self.worker,
            status=SessionStatus.STOPPED,
            ended_at=timezone.now(),
        )

    def test_two_running_sessions_rejected(self):
        # CK-06
        InspectionSession.objects.create(started_by=self.worker)
        with self.assertRaises(IntegrityError), transaction.atomic():
            InspectionSession.objects.create(started_by=self.worker)

    def test_stopped_sessions_with_one_running_allowed(self):
        self.make_stopped_session()
        self.make_stopped_session()
        InspectionSession.objects.create(started_by=self.worker)
        self.assertEqual(InspectionSession.objects.count(), 3)

    def test_stopped_without_end_rejected(self):
        # CK-05
        with self.assertRaises(IntegrityError), transaction.atomic():
            InspectionSession.objects.create(
                started_by=self.worker, status=SessionStatus.STOPPED
            )

    def test_running_with_ended_at_rejected(self):
        # CK-05
        with self.assertRaises(IntegrityError), transaction.atomic():
            InspectionSession.objects.create(
                started_by=self.worker, ended_at=timezone.now()
            )

    def test_zero_interval_rejected(self):
        # CK-05
        with self.assertRaises(IntegrityError), transaction.atomic():
            InspectionSession.objects.create(started_by=self.worker, interval_sec=0)


class InspectionTestData(TestCase):
    """요청 테스트와 결과 테스트가 같이 쓰는 준비 데이터 (테스트 메서드 없음)"""

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="pass1234!", full_name="작업자"
        )
        cls.device = Device.objects.create(
            device_code="CAM-01",
            device_name="컨베이어 상단 검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
        )
        cls.session = InspectionSession.objects.create(started_by=cls.worker)
        cls.scheduled_at = timezone.now().replace(second=0, microsecond=0)

    @classmethod
    def make_job(cls, **extra):
        fields = {
            "session": cls.session,
            "device": cls.device,
            "request_key": uuid.uuid4(),
            "scheduled_at": cls.scheduled_at,
            "frame_ref": "frames/CAM-01/0001.jpg",
            "captured_at": cls.scheduled_at,
        }
        fields.update(extra)
        return InspectionJob.objects.create(**fields)


class InspectionJobConstraintTest(InspectionTestData):
    def test_same_session_scheduled_rejected(self):
        # CK-21
        self.make_job()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_job()

    def test_retry_count_over_three_rejected(self):
        # CK-07
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_job(retry_count=4)

    def test_invalid_status_rejected(self):
        # CK-07
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_job(status="DONE")

    def test_pending_with_started_at_rejected(self):
        # CK-07: 시작 안 한 요청에 시작 시각 없음
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_job(started_at=self.scheduled_at)

    def test_running_success_without_started_at_rejected(self):
        # CK-07: 처리 중·성공 요청은 시작 시각 있음
        for status in (JobStatus.RUNNING, JobStatus.SUCCESS):
            with self.subTest(status=status):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    self.make_job(status=status)

    def test_failed_without_started_at_allowed(self):
        # 시작 전에 멈춘 요청 정리(PL-05)로 FAILED가 되면 시작 시각 없음
        job = self.make_job(status=JobStatus.FAILED)
        self.assertIsNone(job.started_at)

    def test_session_with_jobs_protected(self):
        self.make_job()
        with self.assertRaises(ProtectedError):
            self.session.delete()


class InspectionResultTestData(InspectionTestData):
    """결과 1건(UNKNOWN)까지 만들어 둔 준비 데이터 (테스트 메서드 없음)"""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.admin = User.objects.create_user(
            "admin1",
            password="pass1234!",
            full_name="관리자",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        cls.ai_model = AIModel.objects.create(
            model_key="mock",
            model_name="YOLO 이물 검출",
            model_version="v0",
            weight_path="weights/mock.pt",
        )
        cls.job = cls.make_job()
        cls.event = cls.make_event(cls.job)

    @classmethod
    def make_event(cls, job, **extra):
        fields = {
            "job": job,
            "ai_model": cls.ai_model,
            "frame_ref": "frames/CAM-01/0001.jpg",
            "predicted_label": "foreign_object",
            "max_confidence": 0.45,
            "decision": Decision.UNKNOWN,
            "rule_version": "R1.0",
            "detect_count": 0,
            "captured_at": cls.scheduled_at,
        }
        fields.update(extra)
        return InferenceEvent.objects.create(**fields)


class InferenceEventConstraintTest(InspectionResultTestData):
    def test_second_event_for_same_job_rejected(self):
        # UK (job_id)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_event(self.job)

    def test_invalid_decision_rejected(self):
        # CK-10
        with self.assertRaises(IntegrityError), transaction.atomic():
            InferenceEvent.objects.filter(pk=self.event.pk).update(decision="MAYBE")

    def test_confidence_over_one_rejected(self):
        # CK-10
        with self.assertRaises(IntegrityError), transaction.atomic():
            InferenceEvent.objects.filter(pk=self.event.pk).update(max_confidence=1.3)

    def test_negative_detect_count_rejected(self):
        # CK-10
        with self.assertRaises(IntegrityError), transaction.atomic():
            InferenceEvent.objects.filter(pk=self.event.pk).update(detect_count=-1)

    def test_box_confidence_over_one_rejected(self):
        # CK-11
        with self.assertRaises(IntegrityError), transaction.atomic():
            DetectionResult.objects.create(
                inference_event=self.event,
                class_id=1,
                class_name="plastic_stone_metal",
                box_confidence=1.5,
                bbox=[10, 20, 30, 40],
            )

    def test_detections_deleted_with_event(self):
        # CASCADE
        for class_id, class_name in [(1, "plastic_stone_metal"), (2, "twig")]:
            DetectionResult.objects.create(
                inference_event=self.event,
                class_id=class_id,
                class_name=class_name,
                box_confidence=0.9,
                bbox=[10, 20, 30, 40],
            )
        self.event.delete()
        self.assertEqual(DetectionResult.objects.count(), 0)


class ManualReviewConstraintTest(InspectionResultTestData):
    def test_second_review_for_same_event_rejected(self):
        # UK (inference_event_id)
        ManualReview.objects.create(
            inference_event=self.event,
            reviewer=self.worker,
            review_decision=ReviewDecision.OK,
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            ManualReview.objects.create(
                inference_event=self.event,
                reviewer=self.worker,
                review_decision=ReviewDecision.NG,
            )

    def test_unknown_review_decision_rejected(self):
        # CK-12
        with self.assertRaises(IntegrityError), transaction.atomic():
            ManualReview.objects.create(
                inference_event=self.event,
                reviewer=self.worker,
                review_decision=Decision.UNKNOWN,
            )


class DecisionCorrectionConstraintTest(InspectionResultTestData):
    def make_correction(self, **extra):
        fields = {
            "inference_event": self.event,
            "corrected_by": self.admin,
            "before_decision": ReviewDecision.OK,
            "after_decision": ReviewDecision.NG,
            "correction_reason": "사진 우측 하단 비닐 확인",
        }
        fields.update(extra)
        return DecisionCorrection.objects.create(**fields)

    def test_same_before_after_rejected(self):
        # CK-18
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_correction(after_decision=ReviewDecision.OK)

    def test_empty_reason_rejected(self):
        # CK-18
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_correction(correction_reason="")

    def test_correction_of_correction_allowed(self):
        self.make_correction()
        self.make_correction(
            before_decision=ReviewDecision.NG,
            after_decision=ReviewDecision.OK,
            correction_reason="재확인 결과 배추 잎 그림자",
        )
        self.assertEqual(self.event.corrections.count(), 2)

    def test_event_with_corrections_protected(self):
        # PROTECT
        self.make_correction()
        with self.assertRaises(ProtectedError):
            self.event.delete()


class PageShellTest(TestCase):
    """로그인 뒤 이동할 화면 (역할 확인은 api.js loadCurrentUser가 함)."""

    def test_inspection_page(self):
        # SCR-02 작업자 메인: 화면은 토큰 없이 열리고, 값은 inspection.js가 실시간 현황 API로 채움
        response = self.client.get(reverse("inspection-page"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "inspections/inspection.html")
        for element_id in [
            "reviewWaitingCount",
            "modelBadge",
            "refreshState",
            "gapBanner",
            "sessionButton",
            "stopPanel",
            "frameImage",
            "detailBox",
            "recentTableBody",
            "openAlertList",
            "resolvedAlertList",
            "hourlyChart",
        ]:
            self.assertContains(response, f'id="{element_id}"')
        self.assertContains(response, "js/timefmt.js")
        self.assertContains(response, "js/inspection.js")
        # 판정 배지 · 판정 근거 · 이물 박스는 SCR-03과 같은 judgment.js (먼저 읽음)
        content = response.content.decode()
        self.assertLess(
            content.index("js/judgment.js"), content.index("js/inspection.js")
        )
        # 검사 이력 탭은 SCR-03, 재검수 탭은 SCR-04 화면 링크 (재검수 숫자는 탭 안)
        self.assertContains(response, '<a class="tab" href="/inspection/history/">')
        self.assertContains(
            response,
            '<a class="tab" href="/inspection/reviews/">재검수 <span id="reviewWaitingCount"',
        )

    def test_inspection_page_elements_do_not_use_data_role(self):
        # api.js loadCurrentUser가 [data-role] 요소를 역할에 따라 숨김
        response = self.client.get(reverse("inspection-page"))
        content = response.content.decode().split("</header>", 1)[1]
        self.assertNotIn("data-role", content)

    def test_history_page(self):
        # SCR-03 검사 이력 · 판정 정정 · 검사 실패 상세: 한 주소에 목록 · 상세 · 정정 모달
        # 값은 history.js가 검사 이력 API로 채움 (정정 버튼은 history.js가 관리자에게만 보임)
        response = self.client.get(reverse("inspection-history-page"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "inspections/history.html")
        for element_id in [
            "lastLoaded",
            "filterForm",
            "fromDate",
            "toDate",
            "decisionFilter",
            "finalFilter",
            "searchButton",
            "listSummary",
            "historyTableBody",
            "pager",
            "detailEmpty",
            "resultDetail",
            "frameImage",
            "decisionFlow",
            "objectsTableBody",
            "reviewInfo",
            "correctionTableBody",
            "correctionButton",
            "workerTodo",
            "failureDetail",
            "failureInfo",
            "failureTodo",
            "correctionDialog",
            "beforeDecision",
            "correctionReason",
        ]:
            self.assertContains(response, f'id="{element_id}"')
        self.assertContains(response, '<option value="FAILED">검사 실패</option>')
        self.assertContains(response, 'maxlength="255"')
        self.assertContains(
            response,
            '<a class="tab is-current" href="/inspection/history/" aria-current="page">',
        )
        self.assertContains(
            response, '<a class="tab" href="/inspection/reviews/">재검수</a>'
        )
        content = response.content.decode()
        self.assertLess(content.index("js/judgment.js"), content.index("js/history.js"))

    def test_history_page_elements_do_not_use_data_role(self):
        response = self.client.get(reverse("inspection-history-page"))
        content = response.content.decode().split("</header>", 1)[1]
        self.assertNotIn("data-role", content)

    def test_review_page(self):
        # SCR-04 재검수: 왼쪽 대기 · 오늘 처리, 가운데 선택한 결과, 오른쪽 입력
        # 값은 reviews.js가 검사 이력 · 재검수 · 실시간 현황 API로 채움 (작업자 · 관리자 모두 저장)
        response = self.client.get(reverse("inspection-review-page"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "inspections/reviews.html")
        for element_id in [
            "reviewWaitingCount",
            "lastLoaded",
            "refreshButton",
            "pageMessage",
            "queueSummary",
            "queueTableBody",
            "queuePager",
            "todaySummary",
            "todayTableBody",
            "resultEmpty",
            "resultBody",
            "frameImage",
            "frameOverlay",
            "resultInfo",
            "infoAlert",
            "reviewForm",
            "reviewNote",
            "reviewerText",
            "reviewError",
            "reviewSave",
            "reviewResult",
        ]:
            self.assertContains(response, f'id="{element_id}"')
        self.assertContains(response, 'name="review_decision" value="OK"')
        self.assertContains(response, 'name="review_decision" value="NG"')
        self.assertContains(response, 'maxlength="500"')
        self.assertContains(
            response,
            '<a class="tab is-current" href="/inspection/reviews/" aria-current="page">',
        )
        content = response.content.decode()
        self.assertLess(content.index("js/judgment.js"), content.index("js/reviews.js"))

    def test_review_page_elements_do_not_use_data_role(self):
        response = self.client.get(reverse("inspection-review-page"))
        content = response.content.decode().split("</header>", 1)[1]
        self.assertNotIn("data-role", content)

    def test_dashboard_page(self):
        # SCR-05 관리자 대시보드: 값은 dashboard.js가 실시간 현황 · 재검수 · 정정 · 실패 목록 API로 채움
        # (마감 조건 · 종료 보고 · 일별 통계는 마감 조건 확인 · 일별 통계 API, [마감]은 일일 마감 API)
        # 역할 확인은 dashboard.js의 loadCurrentUser("ADMIN") (작업자는 /inspection/ 으로), 실제 권한 검사는 API
        response = self.client.get(reverse("dashboard-page"))
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "inspections/dashboard.html")
        for element_id in [
            "openAlertCount",
            "modelBadge",
            "lastLoaded",
            "refreshButton",
            "pageMessage",
            "cameraCards",
            "sessionLine",
            "kpiGrid",
            "unknownLine",
            "alertCards",
            "alertEmpty",
            "openAlertPager",
            "resolvedTableBody",
            "resolvedPager",
            "reviewTableBody",
            "reviewPager",
            "correctionList",
            "correctionPager",
            "failureSummary",
            "failureTableBody",
            "failurePager",
            "failureMore",
            "attemptTableBody",
            "attemptEmpty",
            "closeChecks",
            "closeButton",
            "endReports",
            "endReportPager",
            "lastClose",
            "closeConfirm",
            "closeYes",
            "closeNo",
            "closeMessage",
            "statsRange",
            "dailyTableBody",
            "defectBars",
        ]:
            self.assertContains(response, f'id="{element_id}"')
        # 관리자 탭 3개: 대시보드(열린 경보 수) · 카메라 관리 · 작업자 화면
        self.assertContains(
            response,
            '<a class="tab is-current" href="/dashboard/" aria-current="page">대시보드 <span id="openAlertCount"',
        )
        self.assertContains(
            response, '<a class="tab" href="/dashboard/devices/">카메라 관리</a>'
        )
        self.assertContains(
            response, '<a class="tab" href="/inspection/">작업자 화면 ↗</a>'
        )
        # [마감]은 꺼진 채 시작 (마감 조건 3개가 모두 맞으면 dashboard.js가 켬), 한 번 더 확인하는 칸은 자리만 두고 안 보임 (is-off)
        self.assertContains(
            response,
            '<button type="button" id="closeButton" class="btn-primary" disabled>',
        )
        self.assertContains(
            response, '<div id="closeConfirm" class="close-confirm is-off">'
        )
        self.assertNotContains(response, "집계 단계에서 연결")
        content = response.content.decode()
        self.assertLess(
            content.index("js/judgment.js"), content.index("js/dashboard.js")
        )

    def test_dashboard_page_elements_do_not_use_data_role(self):
        response = self.client.get(reverse("dashboard-page"))
        content = response.content.decode().split("</header>", 1)[1]
        self.assertNotIn("data-role", content)

    def test_header_marks_current_area(self):
        # 공통 헤더 메뉴 2개: /dashboard/… 은 관리자, 그 밖은 검사 시스템이 지금 영역 (관리자 링크는 작업자에게 api.js가 숨김)
        response = self.client.get(reverse("inspection-review-page"))
        self.assertContains(
            response,
            '<a href="/inspection/" aria-current="page">검사 시스템</a>',
            html=True,
        )
        self.assertContains(
            response,
            '<a href="/dashboard/" data-role="ADMIN" hidden>관리자</a>',
            html=True,
        )
        response = self.client.get(reverse("dashboard-page"))
        self.assertContains(
            response, '<a href="/inspection/">검사 시스템</a>', html=True
        )
        self.assertContains(
            response,
            '<a href="/dashboard/" data-role="ADMIN" hidden aria-current="page">관리자</a>',
            html=True,
        )

    def test_common_scripts_load_before_page_script(self):
        # base.html 공통 스크립트 순서: api.js → timefmt.js → ui.js → 화면 스크립트 (화면 스크립트가 공통 함수를 씀)
        pages = {
            "login-page": "js/login.js",
            "signup-page": "js/signup.js",
            "inspection-page": "js/inspection.js",
            "inspection-history-page": "js/history.js",
            "inspection-review-page": "js/reviews.js",
            "dashboard-page": "js/dashboard.js",
            "device-page": "js/devices.js",
        }
        for name, page_script in pages.items():
            with self.subTest(page=name):
                content = self.client.get(reverse(name)).content.decode()
                common = ["js/api.js", "js/timefmt.js", "js/ui.js"]
                order = [content.index(script) for script in common + [page_script]]
                self.assertEqual(order, sorted(order))


class SessionAPITest(APITestCase):
    """
    U-01 검사 시작 · U-02 검사 종료·종료 보고 (작업자·관리자)
    """

    start_url = reverse("session-start")
    stop_url = reverse("session-stop")

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.admin = User.objects.create_user(
            "admin1",
            password="kimchi-line-01",
            full_name="김관리",
            role=UserRole.ADMIN,
            is_staff=True,
        )

    def setUp(self):
        self.client.force_authenticate(self.worker)

    def test_without_token_rejected(self):
        self.client.force_authenticate(None)
        response = self.client.post(self.start_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_start(self):
        response = self.client.post(self.start_url)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["status"], SessionStatus.RUNNING)
        self.assertEqual(response.data["interval_sec"], 60)
        self.assertEqual(response.data["started_by"], self.worker.pk)
        self.assertEqual(response.data["started_by_name"], "김작업")

    @override_settings(INSPECTION_INTERVAL_SEC=30)
    def test_start_saves_interval_setting(self):
        # 검사 간격은 [검사 시작] 때의 설정값으로 세션에 저장 (가동 중에 .env를 바꿔도 이 세션은 그대로)
        response = self.client.post(self.start_url)
        self.assertEqual(response.data["interval_sec"], 30)
        self.assertEqual(InspectionSession.objects.get().interval_sec, 30)
        self.assertIsNone(response.data["ended_at"])

    def test_start_twice_returns_running_session(self):
        # TC-05 ② [검사 시작] 연타
        first = self.client.post(self.start_url)
        self.client.force_authenticate(self.admin)
        second = self.client.post(self.start_url)
        self.assertEqual(second.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(second.data["detail"], "이미 가동 중인 검사가 있습니다.")
        self.assertEqual(second.data["session"]["id"], first.data["id"])
        self.assertEqual(
            InspectionSession.objects.filter(status=SessionStatus.RUNNING).count(), 1
        )

    def test_stop_with_end_note(self):
        session_id = self.client.post(self.start_url).data["id"]
        self.client.force_authenticate(self.admin)
        response = self.client.post(
            self.stop_url,
            {
                "end_note": "13:00~13:15 검사 공백, 커넥터 재연결. 공백 구간 배추 육안 확인 이상 없음"
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], session_id)
        self.assertEqual(response.data["status"], SessionStatus.STOPPED)
        self.assertEqual(response.data["ended_by_name"], "김관리")
        self.assertIsNotNone(response.data["ended_at"])
        self.assertIn("커넥터 재연결", response.data["end_note"])

    def test_stop_without_end_note(self):
        self.client.post(self.start_url)
        response = self.client.post(self.stop_url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["end_note"], "")

    def test_stop_without_running_session(self):
        response = self.client.post(self.stop_url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(str(response.data["detail"]), "가동 중인 검사가 없습니다.")

    def test_restart_after_stop_makes_new_session(self):
        first = self.client.post(self.start_url).data["id"]
        self.client.post(self.stop_url, {}, format="json")
        response = self.client.post(self.start_url)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertNotEqual(response.data["id"], first)

    @mock.patch("apps.inspections.services.broadcast")
    def test_start_and_stop_send_session_changed(self, broadcast):
        # PL-04: 시작·종료 커밋 후 session.changed (12 문서 10.2)
        with self.captureOnCommitCallbacks(execute=True):
            session_id = self.client.post(self.start_url).data["id"]
        broadcast.assert_called_once()
        message_type, data = broadcast.call_args.args
        self.assertEqual(message_type, "session.changed")
        self.assertEqual(set(data), {"id", "status", "started_at", "ended_at"})
        self.assertEqual(data["id"], session_id)
        self.assertEqual(data["status"], SessionStatus.RUNNING)
        self.assertIsNone(data["ended_at"])
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(self.stop_url, {}, format="json")
        self.assertEqual(broadcast.call_count, 2)
        message_type, data = broadcast.call_args.args
        self.assertEqual(message_type, "session.changed")
        self.assertEqual(data["id"], session_id)
        self.assertEqual(data["status"], SessionStatus.STOPPED)
        self.assertIsNotNone(data["ended_at"])

    @mock.patch("apps.inspections.services.broadcast")
    def test_rejected_start_or_stop_sends_nothing(self, broadcast):
        # 409로 거절되면 세션이 바뀌지 않았으니 보내지 않음
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            self.client.post(self.stop_url, {}, format="json")
        self.assertEqual(callbacks, [])
        InspectionSession.objects.create(started_by=self.worker)
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            response = self.client.post(self.start_url)
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(callbacks, [])
        broadcast.assert_not_called()

    def test_get_not_allowed(self):
        response = self.client.get(self.start_url)
        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)


class CreateInspectionJobTest(TestCase):
    """
    PL-01 요청 생성 (run_inspection_once 1회분)
    """

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.camera = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )

    def setUp(self):
        media = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, media)
        override = override_settings(MEDIA_ROOT=media, FRAME_DIR=media / "frames")
        override.enable()
        self.addCleanup(override.disable)
        self.day_dir = media / "frames" / "2026" / "12" / "10"
        self.day_dir.mkdir(parents=True)
        self.now = timezone.make_aware(datetime(2026, 12, 10, 10, 16, 5))
        self.session = InspectionSession.objects.create(
            started_by=self.worker, started_at=self.at(8, 0)
        )

    def put_frame(self, hhmmss):
        (self.day_dir / f"{hhmmss}.jpg").write_bytes(b"jpg")

    def at(self, hour, minute, second=0):
        return timezone.make_aware(datetime(2026, 12, 10, hour, minute, second))

    def test_no_running_session(self):
        self.session.status = SessionStatus.STOPPED
        self.session.ended_by = self.worker
        self.session.ended_at = self.now
        self.session.save()
        self.put_frame("101600")
        result = services.create_inspection_job(now=self.now)
        self.assertIsNone(result.job)
        self.assertEqual(result.skip_reason, "가동 중인 검사가 없습니다.")

    def test_no_active_camera(self):
        Device.objects.filter(pk=self.camera.pk).update(is_active=False)
        self.put_frame("101600")
        result = services.create_inspection_job(now=self.now)
        self.assertIsNone(result.job)
        self.assertEqual(result.skip_reason, "사용 중인 검사 카메라가 없습니다.")

    def test_no_new_frame_makes_nothing(self):
        # BR-15: 라인 정지 구간은 요청도 실패도 없음
        result = services.create_inspection_job(now=self.now)
        self.assertIsNone(result.job)
        self.assertEqual(result.skip_reason, "새 사진이 없습니다.")
        self.assertEqual(InspectionJob.objects.count(), 0)
        self.camera.refresh_from_db()
        self.assertIsNone(self.camera.last_seen_at)

    def test_create_job_from_latest_frame(self):
        self.put_frame("101400")
        self.put_frame("101530")
        result = services.create_inspection_job(now=self.now)
        job = result.job
        self.assertEqual(job.status, JobStatus.PENDING)
        self.assertEqual(job.device, self.camera)
        self.assertEqual(job.scheduled_at, self.at(10, 15))
        self.assertEqual(
            job.request_key, services.make_request_key(self.session.id, self.at(10, 15))
        )
        # 고른 사진 경로·촬영 시각은 요청 행에 저장, 시작 시각은 PL-02에서
        saved = InspectionJob.objects.get(pk=job.pk)
        self.assertEqual(saved.frame_ref, "frames/2026/12/10/101530.jpg")
        self.assertEqual(saved.captured_at, self.at(10, 15, 30))
        self.assertIsNone(saved.started_at)
        self.camera.refresh_from_db()
        self.assertEqual(self.camera.last_seen_at, self.now)

    def test_frame_of_done_round_ignored(self):
        # 이미 요청을 만든 10:15 회차 사진은 다시 고르지 않음
        self.put_frame("101500")
        services.create_inspection_job(now=self.at(10, 15, 3))
        result = services.create_inspection_job(now=self.now)
        self.assertIsNone(result.job)
        self.assertEqual(result.skip_reason, "새 사진이 없습니다.")
        self.put_frame("101600")
        result = services.create_inspection_job(now=self.now)
        self.assertEqual(result.job.scheduled_at, self.at(10, 16))

    def test_frame_before_session_start_ignored(self):
        # BR-18: 첫 요청은 세션 시작 회차 사진부터
        InspectionSession.objects.filter(pk=self.session.pk).update(
            started_at=self.at(10, 16, 2)
        )
        self.put_frame("101530")
        result = services.create_inspection_job(now=self.now)
        self.assertIsNone(result.job)
        self.put_frame("101600")
        result = services.create_inspection_job(now=self.now)
        self.assertEqual(result.job.scheduled_at, self.at(10, 16))

    def test_half_written_frame_ignored(self):
        # 카메라가 아직 쓰는 중인 사진(.part)은 고르지 않음. 다 쓰고 .jpg로 바뀌면 다음 실행에서 잡힘
        (self.day_dir / "101600.jpg.part").write_bytes(b"jp")
        result = services.create_inspection_job(now=self.now)
        self.assertEqual(result.skip_reason, "새 사진이 없습니다.")

    def test_round_start_60_is_minute_floor(self):
        # 검사 간격 60초: 회차 = 분 단위 내림 (10-4 전과 같은 회차 · request_key)
        for second in (0, 30, 59):
            with self.subTest(second=second):
                rounded = services.round_start(self.session, self.at(10, 15, second))
                # 시각과 표기(시간대)가 같아야 request_key도 같음
                self.assertEqual(rounded.isoformat(), self.at(10, 15).isoformat())

    def test_round_start_follows_interval(self):
        # 회차 = 세션 시작 분 + 검사 간격의 배수 (시작 08:01:20, 90초 → 08:01:00, 08:02:30, 08:04:00 ...)
        self.session.started_at = self.at(8, 1, 20)
        self.session.interval_sec = 90
        for captured, expected in (
            (self.at(8, 1, 20), self.at(8, 1)),
            (self.at(8, 3, 59), self.at(8, 2, 30)),
            (self.at(8, 4), self.at(8, 4)),
        ):
            with self.subTest(captured=captured):
                self.assertEqual(services.round_start(self.session, captured), expected)

    def test_interval_30_makes_two_rounds_a_minute(self):
        # 검사 간격 30초: 10:15:00 · 10:15:30 사진이 회차 2개, request_key도 2개
        InspectionSession.objects.filter(pk=self.session.pk).update(interval_sec=30)
        self.put_frame("101500")
        first = services.create_inspection_job(now=self.at(10, 15, 5)).job
        self.put_frame("101530")
        second = services.create_inspection_job(now=self.at(10, 15, 35)).job
        self.assertEqual(
            [first.scheduled_at, second.scheduled_at],
            [self.at(10, 15), self.at(10, 15, 30)],
        )
        self.assertNotEqual(first.request_key, second.request_key)
        # 다음은 10:16:00 회차부터: 10:15:30 사진을 다시 고르지 않음
        result = services.create_inspection_job(now=self.at(10, 15, 40))
        self.assertEqual(result.skip_reason, "새 사진이 없습니다.")

    def test_same_round_twice_rejected(self):
        # TC-05 ①: 같은 회차 요청 생성이 동시에 두 번 돌아도 요청 1건
        self.put_frame("101600")
        services.create_inspection_job(now=self.now)
        # 두 번째 실행이 첫 실행의 커밋 전에 기준 시각을 읽은 경우
        with mock.patch.object(
            services, "next_round_start", return_value=self.at(10, 16)
        ):
            result = services.create_inspection_job(now=self.now)
        self.assertIsNone(result.job)
        self.assertEqual(result.skip_reason, "같은 회차 요청이 이미 있습니다.")
        self.assertEqual(InspectionJob.objects.count(), 1)

    def test_open_gap_alert_resolved(self):
        # BR-07: 13:15 커넥터 재연결처럼 사진이 다시 들어오면 검사 공백 경보 해소
        # 공백 끝 = 10:16:00 사진 촬영 시각, 해소 시각 = 처리한 10:16:05
        gap = Alert.objects.create(
            device=self.camera,
            alert_type=AlertType.INSPECTION_GAP,
            message="검사 공백: 검사 카메라를 확인하세요",
            gap_started_at=self.at(10, 5),
        )
        self.put_frame("101600")
        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            services.create_inspection_job(now=self.now)
        gap.refresh_from_db()
        self.assertEqual(gap.status, AlertStatus.RESOLVED)
        self.assertEqual(gap.gap_ended_at, self.at(10, 16))
        self.assertEqual(gap.resolved_at, self.now)
        self.assertIsNone(gap.resolved_by)
        self.assertEqual(len(callbacks), 2)

    def test_gap_resolved_logged(self):
        # 사진으로 검사 공백이 닫히면 요청 줄 다음에 alert.resolved 1줄 (같은 request_key)
        gap = Alert.objects.create(
            device=self.camera,
            alert_type=AlertType.INSPECTION_GAP,
            message="검사 공백: 검사 카메라를 확인하세요",
            gap_started_at=self.at(10, 5),
        )
        self.put_frame("101600")
        with self.assertLogs("apps.inspections.services", "INFO") as logs:
            job = services.create_inspection_job(now=self.now).job
        self.assertEqual(
            [(r.event, r.levelname) for r in logs.records],
            [("job.created", "INFO"), ("alert.resolved", "INFO")],
        )
        fields = logs.records[1].fields
        self.assertEqual(
            (fields["alert_id"], fields["alert_type"], fields["device_code"]),
            (gap.id, AlertType.INSPECTION_GAP, self.camera.device_code),
        )
        self.assertEqual(fields["request_key"], job.request_key)
        self.assertEqual(fields["gap_ended_at"], self.at(10, 16))

    def test_gap_alert_opened_after_photo_resolved(self):
        # CK-14: 경보가 열리기 전에 찍힌 사진이 들어와도 공백 끝은 공백 시작보다 이르지 않음
        # 10:16:00 사진 → 공백 시작 10:16:40으로 경보가 열림 → 10:17:05 처리
        gap = Alert.objects.create(
            device=self.camera,
            alert_type=AlertType.INSPECTION_GAP,
            message="검사 공백: 검사 카메라를 확인하세요",
            gap_started_at=self.at(10, 16, 40),
        )
        self.put_frame("101600")
        result = services.create_inspection_job(now=self.at(10, 17, 5))
        self.assertEqual(result.job.scheduled_at, self.at(10, 16))
        gap.refresh_from_db()
        self.assertEqual(gap.status, AlertStatus.RESOLVED)
        self.assertEqual(gap.gap_ended_at, self.at(10, 16, 40))
        self.assertEqual(gap.resolved_at, self.at(10, 17, 5))

    def run_minutes(self, photo_delay, run_delay):
        """
        10:00~10:09 사진 10장과 10:00~10:10 매 분 실행을 시각 순서대로 흘림
        photo_delay·run_delay = 정각에서 사진 저장·실행까지 걸린 초
        """
        events = []
        for minute in range(11):
            at = self.at(10, minute)
            if minute < 10:
                events.append((at + timedelta(seconds=photo_delay), "photo", at))
            events.append((at + timedelta(seconds=run_delay), "run", at))
        for when, kind, at in sorted(events, key=lambda e: (e[0], e[1])):
            if kind == "photo":
                self.put_frame(f"{at:%H%M%S}")
            else:
                services.create_inspection_job(now=when)
        return [
            f"{timezone.localtime(t):%H:%M}"
            for t in InspectionJob.objects.order_by("scheduled_at").values_list(
                "scheduled_at", flat=True
            )
        ]

    def assert_no_missing_round(self, rounds):
        self.assertEqual(rounds, [f"10:{m:02d}" for m in range(10)])

    def test_photo_before_run(self):
        # (가) 사진 정각, 실행 +0.5초
        self.assert_no_missing_round(self.run_minutes(photo_delay=0, run_delay=0.5))

    def test_run_before_photo(self):
        # (나) 실행 +0.05초, 사진 +0.2초: 사진은 다음 실행에서 잡힘
        self.assert_no_missing_round(self.run_minutes(photo_delay=0.2, run_delay=0.05))

    def test_photo_saved_late(self):
        # (다) 실행 +0.5초, 사진 +2초
        self.assert_no_missing_round(self.run_minutes(photo_delay=2, run_delay=0.5))

    def test_command_without_frame(self):
        out = StringIO()
        call_command("run_inspection_once", stdout=out)
        self.assertIn("요청을 만들지 않았습니다: 새 사진이 없습니다.", out.getvalue())

    @override_settings(AI_USE_MOCK=True, AI_MOCK_SCHEDULE="")
    def test_command_creates_job(self):
        call_command("loaddata", "mock_model", verbosity=0)
        now = timezone.localtime()
        frame_dir = settings.FRAME_DIR / now.strftime("%Y/%m/%d")
        frame_dir.mkdir(parents=True, exist_ok=True)
        (frame_dir / f"{now:%H%M%S}.jpg").write_bytes(b"jpg")
        out = StringIO()
        call_command("run_inspection_once", stdout=out)
        self.assertIn("생성: 회차", out.getvalue())
        # 큐에 넣고 끝남. 테스트에서는 작업이 그 자리에서 실행됨 (settings CELERY_TASK_ALWAYS_EAGER)
        self.assertIn("큐에 넣음: task", out.getvalue())
        self.assertEqual(InspectionJob.objects.get().status, JobStatus.SUCCESS)
        self.assertEqual(RawInferenceLog.objects.count(), 1)
        self.assertEqual(InferenceEvent.objects.count(), 1)


TIMEOUT = PredictResult(error="timeout")
SERVER_ERROR = PredictResult(
    http_status=500, response_payload={"error": "inference_error"}, error="HTTP 500"
)
OK_RESPONSE = PredictResult(http_status=200, response_payload=MOCK_RESPONSE)


@mock.patch("apps.inspections.services.time.sleep")
class RunInferenceTest(TestCase):
    """
    PL-02 AI 호출 · 원천 저장
    """

    fixtures = ["mock_model"]

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.camera = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        cls.session = InspectionSession.objects.create(started_by=cls.worker)

    def setUp(self):
        media = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, media)
        # 로컬 .env의 Mock 시각표와 상관없이 고정 응답으로 시작
        override = override_settings(
            MEDIA_ROOT=media, AI_USE_MOCK=True, AI_MOCK_SCHEDULE=""
        )
        override.enable()
        self.addCleanup(override.disable)
        self.frame_ref = "frames/2026/12/10/101500.jpg"
        self.frame_path = media / self.frame_ref
        self.frame_path.parent.mkdir(parents=True)
        self.frame_path.write_bytes(b"jpg")
        self.job = self.make_job(15)

    def make_job(self, minute):
        # 2026-12-10 10:{minute} 촬영 요청 (사진 파일은 같은 것을 씀)
        captured_at = timezone.make_aware(datetime(2026, 12, 10, 10, minute))
        return InspectionJob.objects.create(
            session=self.session,
            device=self.camera,
            request_key=services.make_request_key(self.session.id, captured_at),
            scheduled_at=captured_at,
            frame_ref=self.frame_ref,
            captured_at=captured_at,
        )

    def run_inference(self):
        # 요청 id만 넘김: 사진 경로·촬영 시각은 요청 행에서 읽음
        return services.run_inference(self.job.id)

    def test_mock_success_saves_one_raw_log(self, sleep):
        event = self.run_inference()
        self.assertEqual(event.decision, Decision.OK)
        raw_log = RawInferenceLog.objects.get(job=self.job)
        self.assertEqual(raw_log.attempt_no, 1)
        self.assertEqual(raw_log.http_status, 200)
        self.assertEqual(raw_log.response_payload["model_key"], "mock")
        self.assertEqual(
            raw_log.request_payload,
            {
                "request_key": str(self.job.request_key),
                "device_code": "CAM-01",
                "frame_ref": self.frame_ref,
                "captured_at": "2026-12-10T01:15:00Z",
            },
        )
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobStatus.SUCCESS)
        self.assertEqual(self.job.retry_count, 0)
        self.assertLessEqual(self.job.created_at, self.job.started_at)
        self.assertLessEqual(self.job.started_at, raw_log.requested_at)
        sleep.assert_not_called()

    def test_second_delivery_does_nothing(self, sleep):
        # TC-05 ②: 같은 작업이 두 번 전달돼도 호출·원천은 1번
        self.run_inference()
        self.assertIsNone(self.run_inference())
        self.assertEqual(RawInferenceLog.objects.count(), 1)

    @mock.patch("apps.inspections.services.call_predict")
    def test_frame_not_found_fails_without_call(self, call_predict, sleep):
        self.frame_path.unlink()
        self.assertIsNone(self.run_inference())
        call_predict.assert_not_called()
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobStatus.FAILED)
        self.assertEqual(self.job.error_message, "frame not found")
        self.assertIsNotNone(self.job.finished_at)
        self.assertEqual(RawInferenceLog.objects.count(), 0)

    @mock.patch("apps.inspections.services.call_predict")
    def test_retry_then_success(self, call_predict, sleep):
        call_predict.side_effect = [TIMEOUT, SERVER_ERROR, OK_RESPONSE]
        self.assertIsNotNone(self.run_inference())
        logs = RawInferenceLog.objects.filter(job=self.job).order_by("attempt_no")
        self.assertEqual([log.http_status for log in logs], [None, 500, 200])
        self.assertEqual(logs[1].response_payload, {"error": "inference_error"})
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobStatus.SUCCESS)
        self.assertEqual(self.job.retry_count, 2)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 2])

    @mock.patch("apps.inspections.services.broadcast")
    @mock.patch("apps.inspections.services.call_predict")
    def test_four_timeouts_mark_failed(self, call_predict, broadcast, sleep):
        # TC-04: FastAPI 지연 → 4회 시도 후 FAILED, 원천 4줄, 결과 없음
        call_predict.return_value = TIMEOUT
        with self.captureOnCommitCallbacks(execute=True):
            self.assertIsNone(self.run_inference())
        logs = RawInferenceLog.objects.filter(job=self.job)
        self.assertEqual(logs.count(), 4)
        self.assertTrue(all(log.http_status is None for log in logs))
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobStatus.FAILED)
        self.assertEqual(self.job.retry_count, 3)
        self.assertEqual(self.job.error_message, "FastAPI timeout x4")
        self.assertIn("total", self.job.durations_ms)
        self.assertFalse(InferenceEvent.objects.exists())
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 2, 4])
        broadcast.assert_called_once()
        self.assertEqual(broadcast.call_args.args[0], "job.failed")

    @mock.patch("apps.inspections.services.call_predict")
    def test_mixed_failures_message(self, call_predict, sleep):
        call_predict.side_effect = [TIMEOUT, TIMEOUT, TIMEOUT, SERVER_ERROR]
        self.run_inference()
        self.job.refresh_from_db()
        self.assertEqual(self.job.error_message, "FastAPI timeout x3, HTTP 500 x1")

    def test_mock_schedule_goes_through_rules(self, sleep):
        # Mock 시각표: 응답 모양만 바꾸고 판정은 R1.0(judge)이 함 (기준값 숫자를 박지 않음)
        cases = [
            (16, "unknown", Decision.UNKNOWN, "low_confidence:"),
            (17, "ng", Decision.NG, "foreign_object:plastic_stone_metal:"),
            (18, "blur", Decision.UNKNOWN, "frame_quality:blur"),
        ]
        schedule = ",".join(f"10:{minute}={kind}" for minute, kind, *_ in cases)
        with override_settings(AI_MOCK_SCHEDULE=schedule):
            for minute, kind, decision, reason in cases:
                with self.subTest(kind=kind):
                    event = services.run_inference(self.make_job(minute).id)
                    self.assertEqual(event.decision, decision)
                    self.assertTrue(event.reasons[0].startswith(reason))
            # 10:15는 시각표에 없음 → 고정 응답
            self.assertEqual(self.run_inference().decision, Decision.OK)
        # BR-05: 판정불가 2건(unknown, blur)은 재검수 경보 1건씩
        self.assertEqual(Alert.objects.filter(alert_type=AlertType.UNKNOWN).count(), 2)
        sleep.assert_not_called()

    @override_settings(AI_MOCK_SCHEDULE="10:15=timeout")
    def test_mock_schedule_timeout_fails_after_four_attempts(self, sleep):
        # TC-04를 Mock으로 재현: 원천 4줄(응답 없음), FAILED, 결과 없음
        self.assertIsNone(self.run_inference())
        logs = RawInferenceLog.objects.filter(job=self.job)
        self.assertEqual(logs.count(), 4)
        self.assertTrue(all(log.http_status is None for log in logs))
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobStatus.FAILED)
        self.assertEqual(self.job.error_message, "FastAPI timeout x4")
        self.assertFalse(InferenceEvent.objects.exists())
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [1, 2, 4])


@override_settings(DETECT_MIN_CONF=0.3, NG_CONF=0.5, RULE_VERSION="R1.0")
class RefineInferenceTest(TestCase):
    """
    PL-03 정제 · 판정 규칙 R1.0
    """

    fixtures = ["mock_model"]

    @classmethod
    def setUpTestData(cls):
        worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.camera = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        cls.session = InspectionSession.objects.create(started_by=worker)

    def setUp(self):
        self.captured_at = timezone.make_aware(datetime(2026, 12, 10, 10, 15))
        self.job = InspectionJob.objects.create(
            session=self.session,
            device=self.camera,
            request_key=uuid.uuid4(),
            scheduled_at=self.captured_at,
            frame_ref="frames/2026/12/10/101500.jpg",
            captured_at=self.captured_at,
            status=JobStatus.RUNNING,
            started_at=self.captured_at,
        )

    def refine(self, drop=(), **changes):
        # 응답 약속(12 문서 10.1)의 AI 서버 필드만
        payload = {
            "model_key": "mock",
            "detections": [],
            "frame_quality": "ok",
            "elapsed_ms": 0,
        }
        payload.update(changes)
        for key in drop:
            payload.pop(key)
        requested_at = timezone.now()
        raw_log = RawInferenceLog.objects.create(
            job=self.job,
            attempt_no=1,
            request_payload={
                "request_key": str(self.job.request_key),
                "device_code": "CAM-01",
                "frame_ref": "frames/2026/12/10/101500.jpg",
                "captured_at": "2026-12-10T01:15:00Z",
            },
            response_payload=payload,
            http_status=200,
            requested_at=requested_at,
            received_at=requested_at + timedelta(milliseconds=158),
        )
        return services.refine_inference(self.job, raw_log)

    def box(self, class_id, class_name, confidence):
        return {
            "class_id": class_id,
            "class_name": class_name,
            "box_confidence": confidence,
            "bbox": [120, 40, 210, 130],
        }

    def test_no_detection_is_ok(self):
        event = self.refine()
        self.assertEqual(event.decision, Decision.OK)
        self.assertEqual(event.reasons, [])
        self.assertEqual(event.detect_count, 0)
        self.assertEqual(event.predicted_label, "clean")
        self.assertIsNone(event.max_confidence)
        self.assertEqual(event.rule_version, "R1.0")
        self.assertEqual(event.frame_ref, "frames/2026/12/10/101500.jpg")
        self.assertEqual(event.captured_at, self.captured_at)
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobStatus.SUCCESS)
        self.assertIsNotNone(self.job.finished_at)
        self.assertEqual(self.job.durations_ms["ai_http"], 158)
        self.assertIn("total", self.job.durations_ms)
        self.assertFalse(Alert.objects.exists())

    def test_frame_from_job_row(self):
        # 결과의 사진 경로·촬영 시각 = 요청 행 값 (원천 요청 본문을 다시 읽지 않음)
        InspectionJob.objects.filter(pk=self.job.pk).update(
            frame_ref="frames/2026/12/10/101502.jpg",
            captured_at=self.captured_at + timedelta(seconds=2),
        )
        self.job.refresh_from_db()
        event = self.refine()
        self.assertEqual(event.frame_ref, "frames/2026/12/10/101502.jpg")
        self.assertEqual(event.captured_at, self.captured_at + timedelta(seconds=2))

    def test_sure_box_is_ng_and_weak_box_dropped(self):
        event = self.refine(
            detections=[
                self.box(1, "plastic_stone_metal", 0.88),
                self.box(2, "twig", 0.35),
                self.box(0, "leaf_paper", 0.12),
            ],
        )
        self.assertEqual(event.decision, Decision.NG)
        self.assertEqual(event.reasons, ["foreign_object:plastic_stone_metal:0.88"])
        self.assertEqual(event.detect_count, 2)
        # 백엔드 계산 (PL-03 2번)
        self.assertEqual(event.predicted_label, "foreign_object")
        self.assertEqual(event.max_confidence, 0.88)
        names = set(event.detections.values_list("class_name", flat=True))
        self.assertEqual(names, {"plastic_stone_metal", "twig"})
        self.assertFalse(Alert.objects.exists())

    def test_sure_box_wins_over_bad_frame(self):
        # 1번 조건(NG)을 먼저 봄
        event = self.refine(
            detections=[self.box(1, "plastic_stone_metal", 0.6)],
            frame_quality="blur",
        )
        self.assertEqual(event.decision, Decision.NG)

    @mock.patch("apps.inspections.services.broadcast")
    def test_bad_frame_is_unknown_with_alert(self, broadcast):
        with self.captureOnCommitCallbacks(execute=True):
            event = self.refine(frame_quality="blur")
        self.assertEqual(event.decision, Decision.UNKNOWN)
        self.assertEqual(event.reasons, ["frame_quality:blur"])
        alert = Alert.objects.get()
        self.assertEqual(alert.alert_type, AlertType.UNKNOWN)
        self.assertEqual(alert.status, AlertStatus.OPEN)
        self.assertEqual(alert.inference_event, event)
        self.assertEqual(alert.device, self.camera)
        self.assertEqual(alert.message, "판정불가: 육안 재검수 필요")
        sent = [c.args[0] for c in broadcast.call_args_list]
        self.assertEqual(sent, ["event.created", "alert.opened"])

    def test_low_confidence_is_unknown(self):
        # TC-02: 최고 신뢰도 0.41 (AI가 max_confidence를 보내지 않아도 백엔드가 계산)
        event = self.refine(detections=[self.box(2, "twig", 0.41)])
        self.assertEqual(event.decision, Decision.UNKNOWN)
        self.assertEqual(event.reasons, ["low_confidence:0.41"])
        self.assertEqual(event.detect_count, 1)
        self.assertEqual(event.max_confidence, 0.41)
        self.assertEqual(Alert.objects.count(), 1)

    def test_ai_label_and_confidence_ignored(self):
        # AI가 보낸 predicted_label·max_confidence는 원천에만 남고 쓰지 않음
        event = self.refine(predicted_label="foreign_object", max_confidence=0.41)
        self.assertEqual(event.decision, Decision.OK)
        self.assertEqual(event.predicted_label, "clean")
        self.assertIsNone(event.max_confidence)

    def test_weak_box_only_is_ok(self):
        # 최고 신뢰도는 0.3 미만 박스까지 포함, 박스는 저장하지 않음 (JR-04)
        event = self.refine(detections=[self.box(0, "leaf_paper", 0.12)])
        self.assertEqual(event.decision, Decision.OK)
        self.assertEqual(event.predicted_label, "clean")
        self.assertEqual(event.max_confidence, 0.12)
        self.assertEqual(event.detect_count, 0)

    def test_class_pair_mismatch_fails(self):
        # class_id 1의 이름은 plastic_stone_metal
        self.assertIsNone(self.refine(detections=[self.box(1, "twig", 0.9)]))
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobStatus.FAILED)
        self.assertEqual(self.job.error_message, "invalid response")
        self.assertFalse(InferenceEvent.objects.exists())

    def test_missing_field_fails(self):
        self.assertIsNone(self.refine(drop=["frame_quality"]))
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobStatus.FAILED)
        self.assertEqual(self.job.error_message, "invalid response")
        self.assertFalse(InferenceEvent.objects.exists())

    def test_unknown_model_key_fails(self):
        self.assertIsNone(self.refine(model_key="yolo-unknown"))
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobStatus.FAILED)
        self.assertEqual(self.job.error_message, "unknown model_key")
        self.assertFalse(InferenceEvent.objects.exists())
        self.assertEqual(RawInferenceLog.objects.count(), 1)

    def test_second_refine_ignored(self):
        # TC-06: 같은 요청의 결과는 1건
        first = self.refine()
        raw_log = RawInferenceLog.objects.get(job=self.job)
        self.assertIsNone(services.refine_inference(self.job, raw_log))
        self.assertEqual(InferenceEvent.objects.get(), first)

    def test_finished_job_not_changed(self):
        # 12 문서 7.2: DB에서 이미 끝난 요청은 메모리 객체가 RUNNING이어도 바꾸지 않음
        with self.subTest(case="refine after stale FAILED"):
            # 멈춘 요청 정리(PL-05)가 먼저 닫음
            InspectionJob.objects.filter(pk=self.job.pk).update(
                status=JobStatus.FAILED,
                error_message="stale job (worker lost)",
                finished_at=timezone.now(),
            )
            self.assertEqual(self.job.status, JobStatus.RUNNING)
            self.assertIsNone(self.refine())
            self.job.refresh_from_db()
            self.assertEqual(self.job.status, JobStatus.FAILED)
            self.assertEqual(self.job.error_message, "stale job (worker lost)")
            self.assertFalse(InferenceEvent.objects.exists())
        with self.subTest(case="fail_job after SUCCESS"):
            # 다른 회차 요청: 정제가 먼저 SUCCESS로 닫음
            scheduled_at = self.captured_at + timedelta(minutes=1)
            job = InspectionJob.objects.create(
                session=self.session,
                device=self.camera,
                request_key=uuid.uuid4(),
                scheduled_at=scheduled_at,
                frame_ref="frames/2026/12/10/101600.jpg",
                captured_at=scheduled_at,
                status=JobStatus.RUNNING,
                started_at=scheduled_at,
            )
            InspectionJob.objects.filter(pk=job.pk).update(
                status=JobStatus.SUCCESS, finished_at=timezone.now()
            )
            self.assertEqual(job.status, JobStatus.RUNNING)
            services.fail_job(job, "FastAPI timeout x4")
            job.refresh_from_db()
            self.assertEqual(job.status, JobStatus.SUCCESS)
            self.assertEqual(job.error_message, "")


class ResponseContractTest(SimpleTestCase):
    """
    AI 응답 약속 검사 (12 문서 10.1, PL-03 1번)
    """

    BOX = {
        "class_id": 1,
        "class_name": "plastic_stone_metal",
        "box_confidence": 0.88,
        "bbox": [120, 40, 210, 130],
    }

    def payload(self, **changes):
        payload = {
            "model_key": "yolo-kimchi-v1.0",
            "detections": [
                {
                    "class_id": class_id,
                    "class_name": class_name,
                    "box_confidence": 0.5,
                    "bbox": [10, 20, 30.5, 40],
                }
                for class_id, class_name in services.CLASS_NAMES.items()
            ],
            "frame_quality": "ok",
            "elapsed_ms": 42,
        }
        payload.update(changes)
        return payload

    def test_contract_response_valid(self):
        # 이물 종류 7개 모두, 흐림(blur)도 허용
        self.assertTrue(services.is_valid_response(self.payload()))
        self.assertTrue(
            services.is_valid_response(
                self.payload(detections=[], frame_quality="blur")
            )
        )

    def test_mock_response_follows_contract(self):
        # Mock은 AI 서버가 만드는 필드만 보냄 (max_confidence·predicted_label 없음)
        self.assertTrue(services.is_valid_response(MOCK_RESPONSE))
        self.assertEqual(
            set(MOCK_RESPONSE),
            {"model_key", "detections", "frame_quality", "elapsed_ms"},
        )

    def test_extra_fields_allowed(self):
        # 약속 밖 필드·백엔드 계산 필드를 보내도 통과 (원천에만 남음)
        payload = self.payload(predicted_label="clean", max_confidence=2, note="x")
        self.assertTrue(services.is_valid_response(payload))

    def test_broken_box_rejected(self):
        broken = {
            "class_id 7": {"class_id": 7},
            "class_id -1": {"class_id": -1},
            "class_id 문자열": {"class_id": "1"},
            "class_id 실수": {"class_id": 1.0},
            "class_id true": {"class_id": True},
            "class_name 짝 틀림": {"class_name": "twig"},
            "box_confidence 1 초과": {"box_confidence": 1.2},
            "bbox 3개": {"bbox": [120, 40, 210]},
            "bbox x1 >= x2": {"bbox": [210, 40, 120, 130]},
            "bbox y1 >= y2": {"bbox": [120, 130, 210, 40]},
            "bbox 음수": {"bbox": [-1, 40, 210, 130]},
            "bbox 문자열": {"bbox": ["120", 40, 210, 130]},
        }
        for name, change in broken.items():
            with self.subTest(name):
                payload = self.payload(detections=[{**self.BOX, **change}])
                self.assertFalse(services.is_valid_response(payload))

    def test_class_id_outside_table_with_null_name_rejected(self):
        # 대응표 밖 class_id는 class_name이 None이어도 통과하지 못함
        for class_id in (7, -1):
            with self.subTest(class_id):
                box = {**self.BOX, "class_id": class_id, "class_name": None}
                payload = self.payload(detections=[box])
                self.assertFalse(services.is_valid_response(payload))

    def test_broken_body_rejected(self):
        broken = {
            "frame_quality overlap": self.payload(frame_quality="overlap"),
            "detections 리스트 아님": self.payload(detections=self.BOX),
            "검출 항목이 dict 아님": self.payload(detections=["plastic"]),
            "검출 필드 빠짐": self.payload(detections=[{"class_id": 1}]),
            "본문이 dict 아님": ["model_key"],
        }
        for field in ("model_key", "detections", "frame_quality"):
            payload = self.payload()
            del payload[field]
            broken[f"{field} 없음"] = payload
        for name, payload in broken.items():
            with self.subTest(name):
                self.assertFalse(services.is_valid_response(payload))


class InspectionHistoryAPITest(APITestCase):
    """
    검사 이력 API (SCR-03-1·03-3, SCR-04 재검수 대기)
    """

    list_url = reverse("inspection-list")

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.admin = User.objects.create_user(
            "admin1",
            password="kimchi-line-01",
            full_name="박관리",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        cls.camera = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        cls.model = AIModel.objects.create(
            model_key="yolo-kimchi-v1.0",
            model_name="YOLO 이물 검출",
            model_version="v1.0",
            weight_path="weights/best.pt",
        )
        cls.session = InspectionSession.objects.create(started_by=cls.worker)
        cls.ok = cls.make_job(10, 14, decision=Decision.OK)
        # 10:15 UNKNOWN → 재검수 OK → 관리자 정정 NG (TC-02, TC-03)
        cls.corrected = cls.make_job(10, 15, decision=Decision.UNKNOWN)
        event = cls.corrected.event
        DetectionResult.objects.create(
            inference_event=event,
            class_id=1,
            class_name="plastic_stone_metal",
            box_confidence=0.41,
            bbox=[120, 40, 210, 130],
        )
        ManualReview.objects.create(
            inference_event=event,
            reviewer=cls.worker,
            review_decision=ReviewDecision.OK,
        )
        DecisionCorrection.objects.create(
            inference_event=event,
            corrected_by=cls.admin,
            before_decision=ReviewDecision.OK,
            after_decision=ReviewDecision.NG,
            correction_reason="사진 우측 하단 비닐 확인",
        )
        cls.ng = cls.make_job(10, 16, decision=Decision.NG)
        cls.waiting = cls.make_job(10, 17, decision=Decision.UNKNOWN)
        cls.failed = cls.make_job(
            11, 10, status=JobStatus.FAILED, error_message="FastAPI timeout x4"
        )
        cls.yesterday = cls.make_job(10, 14, day=9, decision=Decision.OK)
        cls.make_job(11, 11, status=JobStatus.RUNNING)

    @classmethod
    def make_job(
        cls, hour, minute, day=10, status=JobStatus.SUCCESS, decision=None, **extra
    ):
        scheduled_at = timezone.make_aware(datetime(2026, 12, day, hour, minute))
        job = InspectionJob.objects.create(
            session=cls.session,
            device=cls.camera,
            request_key=uuid.uuid4(),
            scheduled_at=scheduled_at,
            frame_ref=f"frames/2026/12/{day:02d}/{hour:02d}{minute:02d}00.jpg",
            captured_at=scheduled_at,
            status=status,
            started_at=None if status == JobStatus.PENDING else scheduled_at,
            **extra,
        )
        if decision:
            InferenceEvent.objects.create(
                job=job,
                ai_model=cls.model,
                frame_ref=f"frames/2026/12/{day:02d}/{hour:02d}{minute:02d}00.jpg",
                predicted_label="foreign_object",
                max_confidence=0.41,
                decision=decision,
                rule_version="R1.0",
                detect_count=0,
                captured_at=scheduled_at,
            )
        return job

    def get_list(self, **params):
        self.client.force_authenticate(self.worker)
        return self.client.get(self.list_url, params)

    def ids(self, response):
        return [row["id"] for row in response.data["results"]]

    def test_login_required(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_list_mixes_failed_rows_newest_first(self):
        response = self.get_list()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.ids(response),
            [
                self.failed.id,
                self.waiting.id,
                self.ng.id,
                self.corrected.id,
                self.ok.id,
                self.yesterday.id,
            ],
        )
        failed = response.data["results"][0]
        self.assertEqual(failed["status"], JobStatus.FAILED)
        self.assertIsNone(failed["decision"])
        self.assertIsNone(failed["final_decision"])
        self.assertEqual(failed["error_message"], "FastAPI timeout x4")
        ok = response.data["results"][4]
        self.assertEqual(ok["device_code"], "CAM-01")
        self.assertEqual(ok["model_version"], "v1.0")

    def test_final_decision_correction_then_review_then_ai(self):
        # BR-23
        rows = {row["id"]: row for row in self.get_list().data["results"]}
        self.assertEqual(rows[self.corrected.id]["decision"], Decision.UNKNOWN)
        self.assertEqual(rows[self.corrected.id]["final_decision"], Decision.NG)
        self.assertEqual(rows[self.waiting.id]["final_decision"], Decision.UNKNOWN)
        self.assertEqual(rows[self.ok.id]["final_decision"], Decision.OK)

    def test_final_source(self):
        # G7: 최종 판정을 정한 출처 (BR-23 순서). 검사 실패 줄은 None
        rows = {row["id"]: row for row in self.get_list().data["results"]}
        self.assertEqual(
            rows[self.corrected.id]["final_source"], FinalSource.CORRECTION
        )
        self.assertEqual(rows[self.waiting.id]["final_source"], FinalSource.AI)
        self.assertEqual(rows[self.ok.id]["final_source"], FinalSource.AI)
        self.assertIsNone(rows[self.failed.id]["final_source"])
        # 재검수만 있으면 REVIEW, 재검수 없이 정정만 있어도 CORRECTION
        ManualReview.objects.create(
            inference_event=self.waiting.event,
            reviewer=self.worker,
            review_decision=ReviewDecision.NG,
        )
        DecisionCorrection.objects.create(
            inference_event=self.ok.event,
            corrected_by=self.admin,
            before_decision=Decision.OK,
            after_decision=Decision.NG,
            correction_reason="재확인 결과 비닐",
        )
        rows = {row["id"]: row for row in self.get_list().data["results"]}
        self.assertEqual(
            (
                rows[self.waiting.id]["final_decision"],
                rows[self.waiting.id]["final_source"],
            ),
            (Decision.NG, FinalSource.REVIEW),
        )
        self.assertEqual(
            (rows[self.ok.id]["final_decision"], rows[self.ok.id]["final_source"]),
            (Decision.NG, FinalSource.CORRECTION),
        )

    def test_list_rows_have_reasons(self):
        # G9: 재검수 대기 목록(SCR-04-E02) 행에 판정 근거. 검사 실패 줄은 None
        InferenceEvent.objects.filter(job=self.waiting).update(
            reasons=["low_confidence:0.41"]
        )
        response = self.get_list(decision="UNKNOWN", final="UNKNOWN")
        self.assertEqual(
            response.data["results"][0]["reasons"], ["low_confidence:0.41"]
        )
        failed = self.get_list(decision="FAILED").data["results"][0]
        self.assertIsNone(failed["reasons"])

    def test_list_rows_have_retry_count(self):
        # SCR-05-E07 실패 현황 「시도」 칸: 목록 행에 재시도 수 (상세를 부르지 않아도 됨)
        InspectionJob.objects.filter(id=self.failed.id).update(retry_count=3)
        failed = self.get_list(decision="FAILED").data["results"][0]
        self.assertEqual((failed["id"], failed["retry_count"]), (self.failed.id, 3))
        ok = self.get_list(decision="OK").data["results"][0]
        self.assertEqual(ok["retry_count"], 0)

    def test_filter_period(self):
        response = self.get_list(**{"from": "2026-12-09", "to": "2026-12-09"})
        self.assertEqual(self.ids(response), [self.yesterday.id])

    def test_filter_failed(self):
        response = self.get_list(decision="FAILED")
        self.assertEqual(self.ids(response), [self.failed.id])

    def test_filter_review_waiting(self):
        # SCR-04 재검수 대기 = AI 판정 UNKNOWN이고 재검수·정정이 없음
        response = self.get_list(decision="UNKNOWN", final="UNKNOWN")
        self.assertEqual(self.ids(response), [self.waiting.id])

    def test_bad_filter_rejected(self):
        response = self.get_list(**{"from": "2026-12-10", "to": "2026-12-09"})
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        response = self.get_list(decision="BAD")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_page_has_50_rows(self):
        for minute in range(50):
            self.make_job(13, minute, status=JobStatus.FAILED)
        response = self.get_list()
        self.assertEqual(response.data["count"], 56)
        self.assertEqual(len(response.data["results"]), 50)
        self.assertIsNotNone(response.data["next"])

    def test_page_size_param(self):
        # 화면이 page_size로 한 쪽 줄 수를 정함 (검사 이력 20 · 재검수 대기 8)
        for minute in range(20):
            self.make_job(13, minute, status=JobStatus.FAILED)
        response = self.get_list(page_size=20)
        self.assertEqual(response.data["count"], 26)
        self.assertEqual(len(response.data["results"]), 20)
        response = self.get_list(page_size=20, page=2)
        self.assertEqual(len(response.data["results"]), 6)
        self.assertIsNone(response.data["next"])

    def test_page_size_capped_at_50(self):
        # 50보다 크게 달라고 해도 50행까지만
        for minute in range(50):
            self.make_job(13, minute, status=JobStatus.FAILED)
        response = self.get_list(page_size=500)
        self.assertEqual(len(response.data["results"]), 50)

    def test_detail_has_detections_review_corrections(self):
        self.client.force_authenticate(self.worker)
        url = reverse("inspection-detail", args=[self.corrected.id])
        data = self.client.get(url).data
        self.assertEqual(data["final_decision"], Decision.NG)
        self.assertEqual(data["final_source"], FinalSource.CORRECTION)
        self.assertEqual(data["reasons"], [])
        self.assertEqual(data["frame_ref"], "frames/2026/12/10/101500.jpg")
        # G8: 요청 키와 결과 저장 시각 (SCR-02-E07, SCR-03-1-E06)
        self.assertEqual(data["request_key"], str(self.corrected.request_key))
        self.assertEqual(
            datetime.fromisoformat(data["recorded_at"]),
            self.corrected.event.recorded_at,
        )
        self.assertEqual(data["detections"][0]["class_name"], "plastic_stone_metal")
        self.assertEqual(data["review"]["review_decision"], ReviewDecision.OK)
        self.assertEqual(data["review"]["reviewer_name"], "김작업")
        self.assertEqual(len(data["corrections"]), 1)
        self.assertEqual(data["corrections"][0]["corrected_by_name"], "박관리")
        self.assertEqual(
            data["corrections"][0]["correction_reason"], "사진 우측 하단 비닐 확인"
        )

    def test_detail_attempts(self):
        # G4 (SCR-05-E07): AI 호출 시도는 시도 번호 순, 원천 응답 본문은 주지 않음
        # 1번째 타임아웃(http_status 없음) → 2번째 HTTP 200
        for attempt_no, http_status in ((2, 200), (1, None)):
            requested_at = self.corrected.scheduled_at + timedelta(
                seconds=attempt_no * 5
            )
            RawInferenceLog.objects.create(
                job=self.corrected,
                attempt_no=attempt_no,
                request_payload={"request_key": str(self.corrected.request_key)},
                response_payload={"detections": []} if http_status else None,
                http_status=http_status,
                requested_at=requested_at,
                received_at=requested_at + timedelta(seconds=3),
            )
        self.client.force_authenticate(self.worker)
        url = reverse("inspection-detail", args=[self.corrected.id])
        attempts = self.client.get(url).data["attempts"]
        self.assertEqual(
            [(row["attempt_no"], row["http_status"]) for row in attempts],
            [(1, None), (2, 200)],
        )
        self.assertEqual(
            list(attempts[0]),
            ["attempt_no", "http_status", "requested_at", "received_at"],
        )
        self.assertEqual(
            datetime.fromisoformat(attempts[1]["received_at"]),
            self.corrected.scheduled_at + timedelta(seconds=13),
        )

    def test_detail_without_raw_logs_has_empty_attempts(self):
        self.client.force_authenticate(self.worker)
        url = reverse("inspection-detail", args=[self.ok.id])
        self.assertEqual(self.client.get(url).data["attempts"], [])

    def test_detail_failed_row(self):
        # SCR-03-3-E03: 검사 실패 상세는 요청 정보만
        self.client.force_authenticate(self.worker)
        url = reverse("inspection-detail", args=[self.failed.id])
        data = self.client.get(url).data
        self.assertEqual(data["error_message"], "FastAPI timeout x4")
        self.assertEqual(data["retry_count"], 0)
        self.assertEqual(data["request_key"], str(self.failed.request_key))
        self.assertIsNone(data["recorded_at"])
        self.assertIsNone(data["review"])
        self.assertIsNone(data["detections"])
        # 사진을 못 찾은 실패처럼 원천 로그가 없으면 시도는 빈 목록 (G4)
        self.assertEqual(data["attempts"], [])


class ReviewAPITest(APITestCase):
    """
    U-03 육안 재검수 저장 (SCR-04, 작업자·관리자)
    """

    url = reverse("review-list")

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.admin = User.objects.create_user(
            "admin1",
            password="kimchi-line-01",
            full_name="박관리",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        cls.camera = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        cls.model = AIModel.objects.create(
            model_key="yolo-kimchi-v1.0",
            model_name="YOLO 이물 검출",
            model_version="v1.0",
            weight_path="weights/best.pt",
        )
        cls.session = InspectionSession.objects.create(started_by=cls.worker)
        cls.unknown = cls.make_event(15, Decision.UNKNOWN)
        cls.alert = Alert.objects.create(
            device=cls.camera,
            alert_type=AlertType.UNKNOWN,
            inference_event=cls.unknown,
            message="판정불가: 육안 재검수 필요",
        )
        cls.ok = cls.make_event(16, Decision.OK)

    @classmethod
    def make_event(cls, minute, decision):
        scheduled_at = timezone.make_aware(datetime(2026, 12, 10, 10, minute))
        job = InspectionJob.objects.create(
            session=cls.session,
            device=cls.camera,
            request_key=uuid.uuid4(),
            scheduled_at=scheduled_at,
            frame_ref=f"frames/2026/12/10/10{minute}00.jpg",
            captured_at=scheduled_at,
            status=JobStatus.SUCCESS,
            started_at=scheduled_at,
        )
        return InferenceEvent.objects.create(
            job=job,
            ai_model=cls.model,
            frame_ref=f"frames/2026/12/10/10{minute}00.jpg",
            predicted_label="foreign_object",
            max_confidence=0.41,
            decision=decision,
            rule_version="R1.0",
            detect_count=1,
            captured_at=scheduled_at,
        )

    def post(self, user, **data):
        self.client.force_authenticate(user)
        return self.client.post(self.url, data, format="json")

    def test_login_required(self):
        response = self.client.post(
            self.url, {"inference_event": self.unknown.id, "review_decision": "OK"}
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    @mock.patch("apps.inspections.services.broadcast")
    def test_review_resolves_unknown_alert(self, broadcast):
        # TC-02: 10:15 판정불가 → 작업자 재검수 OK → 경보 자동 해소
        with self.captureOnCommitCallbacks(execute=True):
            response = self.post(
                self.worker,
                inference_event=self.unknown.id,
                review_decision="OK",
                note="배추 확인, 이물 없음",
            )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["reviewer_name"], "김작업")
        self.assertEqual(response.data["inference_event"], self.unknown.id)
        review = ManualReview.objects.get()
        self.assertEqual(review.reviewer, self.worker)
        self.assertEqual(review.note, "배추 확인, 이물 없음")
        self.alert.refresh_from_db()
        self.assertEqual(self.alert.status, AlertStatus.RESOLVED)
        self.assertIsNone(self.alert.resolved_by)
        self.assertEqual(self.alert.resolved_at, review.reviewed_at)
        sent = [c.args[0] for c in broadcast.call_args_list]
        self.assertEqual(sent, ["review.created", "alert.resolved"])

    def test_admin_can_review(self):
        response = self.post(
            self.admin, inference_event=self.unknown.id, review_decision="NG"
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

    def test_second_review_conflict(self):
        self.post(self.worker, inference_event=self.unknown.id, review_decision="OK")
        response = self.post(
            self.admin, inference_event=self.unknown.id, review_decision="NG"
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(response.data["detail"], "이미 재검수한 결과입니다.")
        self.assertEqual(ManualReview.objects.get().review_decision, "OK")

    def test_not_unknown_rejected(self):
        response = self.post(
            self.worker, inference_event=self.ok.id, review_decision="NG"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("inference_event", response.data)
        self.assertFalse(ManualReview.objects.exists())

    def test_review_decision_must_be_ok_or_ng(self):
        response = self.post(
            self.worker, inference_event=self.unknown.id, review_decision="UNKNOWN"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_history_final_decision_follows_review(self):
        # BR-23: 정정이 없으면 재검수 판정이 최종 판정
        self.post(self.worker, inference_event=self.unknown.id, review_decision="NG")
        url = reverse("inspection-detail", args=[self.unknown.job_id])
        data = self.client.get(url).data
        self.assertEqual(data["decision"], Decision.UNKNOWN)
        self.assertEqual(data["final_decision"], Decision.NG)
        self.assertEqual(data["review"]["reviewer_name"], "김작업")


class ReviewListAPITest(APITestCase):
    """
    그날 재검수 목록 (SCR-04-E08, SCR-05-E06, G1): 한국시간 재검수 시각 날짜, 최근 순
    """

    url = reverse("review-list")

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.admin = User.objects.create_user(
            "admin1",
            password="kimchi-line-01",
            full_name="박관리",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        cls.camera = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        cls.model = AIModel.objects.create(
            model_key="yolo-kimchi-v1.0",
            model_name="YOLO 이물 검출",
            model_version="v1.0",
            weight_path="weights/best.pt",
        )
        cls.session = InspectionSession.objects.create(started_by=cls.worker)
        cls.first = cls.make_review(cls.at(10, 15), cls.at(10, 20), ReviewDecision.OK)
        # 10:16 판정불가 → 관리자 재검수 OK(10:40) → 정정 NG: 최종 판정은 정정 판정
        cls.corrected = cls.make_review(
            cls.at(10, 16), cls.at(10, 40), ReviewDecision.OK, reviewer=cls.admin
        )
        DecisionCorrection.objects.create(
            inference_event=cls.corrected.inference_event,
            corrected_by=cls.admin,
            before_decision=ReviewDecision.OK,
            after_decision=ReviewDecision.NG,
            correction_reason="사진 우측 하단 비닐 확인",
        )
        # 00:10 한국시간 = 어제 15:10 UTC. 날짜를 한국시간으로 봐야 들어감
        cls.early = cls.make_review(cls.at(0, 5), cls.at(0, 10), ReviewDecision.NG)
        # 어제 23:50 한국시간 재검수는 빠짐
        cls.yesterday = cls.make_review(
            cls.at(23, 40, day=9), cls.at(23, 50, day=9), ReviewDecision.OK
        )

    @staticmethod
    def at(hour, minute, day=10):
        return timezone.make_aware(datetime(2026, 12, day, hour, minute))

    @classmethod
    def make_review(cls, captured_at, reviewed_at, decision, reviewer=None):
        job = InspectionJob.objects.create(
            session=cls.session,
            device=cls.camera,
            request_key=uuid.uuid4(),
            scheduled_at=captured_at,
            frame_ref="frames/2026/12/10/101500.jpg",
            captured_at=captured_at,
            status=JobStatus.SUCCESS,
            started_at=captured_at,
        )
        event = InferenceEvent.objects.create(
            job=job,
            ai_model=cls.model,
            frame_ref="frames/2026/12/10/101500.jpg",
            predicted_label="foreign_object",
            max_confidence=0.41,
            decision=Decision.UNKNOWN,
            rule_version="R1.0",
            detect_count=1,
            captured_at=captured_at,
        )
        return ManualReview.objects.create(
            inference_event=event,
            reviewer=reviewer or cls.worker,
            review_decision=decision,
            note="배추 확인",
            reviewed_at=reviewed_at,
        )

    def get_list(self, user, **params):
        self.client.force_authenticate(user)
        return self.client.get(self.url, params)

    def test_login_required(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_list_of_day_newest_first(self):
        response = self.get_list(self.worker, date="2026-12-10")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [row["id"] for row in response.data],
            [self.corrected.id, self.first.id, self.early.id],
        )
        row = response.data[0]
        self.assertEqual(
            list(row),
            [
                "id",
                "job_id",
                "event_id",
                "captured_at",
                "device_code",
                "review_decision",
                "note",
                "reviewer_name",
                "reviewed_at",
                "final_decision",
                "final_source",
            ],
        )
        event = self.corrected.inference_event
        self.assertEqual((row["job_id"], row["event_id"]), (event.job_id, event.id))
        self.assertEqual(datetime.fromisoformat(row["captured_at"]), self.at(10, 16))
        self.assertEqual(row["device_code"], "CAM-01")
        self.assertEqual(row["reviewer_name"], "박관리")
        self.assertEqual(
            (row["review_decision"], row["final_decision"]),
            (ReviewDecision.OK, Decision.NG),
        )
        self.assertEqual(
            [row["final_decision"] for row in response.data[1:]],
            [Decision.OK, Decision.NG],
        )
        self.assertEqual(
            [row["final_source"] for row in response.data],
            [FinalSource.CORRECTION, FinalSource.REVIEW, FinalSource.REVIEW],
        )

    def test_corrected_back_is_still_correction(self):
        # 재검수 OK → 정정 NG → 다시 OK: 최종 판정은 재검수와 같아도 출처는 정정 (SCR-04-E08 「정정」 태그)
        DecisionCorrection.objects.create(
            inference_event=self.corrected.inference_event,
            corrected_by=self.admin,
            before_decision=ReviewDecision.NG,
            after_decision=ReviewDecision.OK,
            correction_reason="비닐이 아니라 배추잎",
            corrected_at=timezone.now() + timedelta(minutes=1),
        )
        row = self.get_list(self.worker, date="2026-12-10").data[0]
        self.assertEqual(row["id"], self.corrected.id)
        self.assertEqual(
            (row["review_decision"], row["final_decision"], row["final_source"]),
            (ReviewDecision.OK, Decision.OK, FinalSource.CORRECTION),
        )

    def test_admin_can_list(self):
        response = self.get_list(self.admin, date="2026-12-09")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual([row["id"] for row in response.data], [self.yesterday.id])

    def test_default_is_today(self):
        today = self.make_review(
            timezone.now() - timedelta(minutes=5), timezone.now(), ReviewDecision.OK
        )
        response = self.get_list(self.worker)
        self.assertEqual([row["id"] for row in response.data], [today.id])

    def test_bad_date_rejected(self):
        response = self.get_list(self.worker, date="2026-13-01")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("date", response.data)

    def test_one_query(self):
        # 카메라 · 재검수자 · 최종 판정을 한 번에 읽음 (행마다 다시 묻지 않음)
        self.client.force_authenticate(self.worker)
        with self.assertNumQueries(1):
            self.client.get(self.url, {"date": "2026-12-10"})


class CorrectionListAPITest(APITestCase):
    """
    그날 판정 정정 이력 (SCR-05-E06, G2): 관리자만, 한국시간 정정 시각 날짜, 최근 순
    """

    url = reverse("correction-list")

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.admin = User.objects.create_user(
            "admin1",
            password="kimchi-line-01",
            full_name="박관리",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        cls.camera = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        cls.model = AIModel.objects.create(
            model_key="yolo-kimchi-v1.0",
            model_name="YOLO 이물 검출",
            model_version="v1.0",
            weight_path="weights/best.pt",
        )
        cls.session = InspectionSession.objects.create(started_by=cls.worker)
        # 10:15 AI OK → 10:20 NG로 정정 → 10:40 다시 OK로 정정: 같은 결과가 2줄
        cls.event = cls.make_event(cls.at(10, 15), Decision.OK)
        cls.first = cls.make_correction(
            cls.event, cls.at(10, 20), ReviewDecision.OK, ReviewDecision.NG
        )
        cls.second = cls.make_correction(
            cls.event, cls.at(10, 40), ReviewDecision.NG, ReviewDecision.OK
        )
        # 00:10 한국시간 = 어제 15:10 UTC. 날짜를 한국시간으로 봐야 들어감
        cls.early = cls.make_correction(
            cls.make_event(cls.at(0, 5), Decision.NG),
            cls.at(0, 10),
            ReviewDecision.NG,
            ReviewDecision.OK,
        )
        # 어제 23:50 한국시간 정정은 빠짐
        cls.yesterday = cls.make_correction(
            cls.make_event(cls.at(23, 40, day=9), Decision.OK),
            cls.at(23, 50, day=9),
            ReviewDecision.OK,
            ReviewDecision.NG,
        )

    @staticmethod
    def at(hour, minute, day=10):
        return timezone.make_aware(datetime(2026, 12, day, hour, minute))

    @classmethod
    def make_event(cls, captured_at, decision):
        job = InspectionJob.objects.create(
            session=cls.session,
            device=cls.camera,
            request_key=uuid.uuid4(),
            scheduled_at=captured_at,
            frame_ref="frames/2026/12/10/101500.jpg",
            captured_at=captured_at,
            status=JobStatus.SUCCESS,
            started_at=captured_at,
        )
        return InferenceEvent.objects.create(
            job=job,
            ai_model=cls.model,
            frame_ref="frames/2026/12/10/101500.jpg",
            predicted_label="clean",
            decision=decision,
            rule_version="R1.0",
            detect_count=0,
            captured_at=captured_at,
        )

    @classmethod
    def make_correction(cls, event, corrected_at, before, after):
        return DecisionCorrection.objects.create(
            inference_event=event,
            corrected_by=cls.admin,
            before_decision=before,
            after_decision=after,
            correction_reason="사진 재확인",
            corrected_at=corrected_at,
        )

    def get_list(self, user=None, **params):
        self.client.force_authenticate(user or self.admin)
        return self.client.get(self.url, params)

    def test_admin_only(self):
        response = self.get_list(self.worker, date="2026-12-10")
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(None)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_list_of_day_newest_first(self):
        response = self.get_list(date="2026-12-10")
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [row["id"] for row in response.data],
            [self.second.id, self.first.id, self.early.id],
        )
        row = response.data[0]
        self.assertEqual(
            list(row),
            [
                "id",
                "job_id",
                "event_id",
                "captured_at",
                "before_decision",
                "after_decision",
                "correction_reason",
                "corrected_by_name",
                "corrected_at",
            ],
        )
        self.assertEqual(
            (row["job_id"], row["event_id"]), (self.event.job_id, self.event.id)
        )
        self.assertEqual(datetime.fromisoformat(row["captured_at"]), self.at(10, 15))
        self.assertEqual(
            (row["before_decision"], row["after_decision"]),
            (ReviewDecision.NG, ReviewDecision.OK),
        )
        self.assertEqual(row["correction_reason"], "사진 재확인")
        self.assertEqual(row["corrected_by_name"], "박관리")
        self.assertEqual(datetime.fromisoformat(row["corrected_at"]), self.at(10, 40))

    def test_other_day(self):
        response = self.get_list(date="2026-12-09")
        self.assertEqual([row["id"] for row in response.data], [self.yesterday.id])

    def test_default_is_today(self):
        today = self.make_correction(
            self.make_event(timezone.now() - timedelta(minutes=5), Decision.OK),
            timezone.now(),
            ReviewDecision.OK,
            ReviewDecision.NG,
        )
        response = self.get_list()
        self.assertEqual([row["id"] for row in response.data], [today.id])

    def test_bad_date_rejected(self):
        response = self.get_list(date="2026-13-01")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("date", response.data)

    def test_read_only(self):
        # 정정 저장은 POST /api/v1/inspections/{id}/corrections/ 로만
        self.client.force_authenticate(self.admin)
        response = self.client.post(self.url, {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    def test_one_query(self):
        # 정정자 · 검사 결과를 한 번에 읽음 (행마다 다시 묻지 않음)
        self.client.force_authenticate(self.admin)
        with self.assertNumQueries(1):
            self.client.get(self.url, {"date": "2026-12-10"})


class CorrectionAPITest(APITestCase):
    """
    U-05 판정 정정 (SCR-03-2, 관리자)
    """

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.admin = User.objects.create_user(
            "admin1",
            password="kimchi-line-01",
            full_name="박관리",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        cls.camera = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        cls.model = AIModel.objects.create(
            model_key="yolo-kimchi-v1.0",
            model_name="YOLO 이물 검출",
            model_version="v1.0",
            weight_path="weights/best.pt",
        )
        cls.session = InspectionSession.objects.create(started_by=cls.worker)
        cls.ok_job = cls.make_job(14, Decision.OK)
        cls.unknown_job = cls.make_job(15, Decision.UNKNOWN)
        cls.reviewed_job = cls.make_job(16, Decision.UNKNOWN)
        ManualReview.objects.create(
            inference_event=cls.reviewed_job.event,
            reviewer=cls.worker,
            review_decision=ReviewDecision.OK,
        )
        cls.failed_job = cls.make_job(17, None, status=JobStatus.FAILED)

    @classmethod
    def make_job(cls, minute, decision, status=JobStatus.SUCCESS):
        scheduled_at = timezone.make_aware(datetime(2026, 12, 10, 10, minute))
        job = InspectionJob.objects.create(
            session=cls.session,
            device=cls.camera,
            request_key=uuid.uuid4(),
            scheduled_at=scheduled_at,
            frame_ref=f"frames/2026/12/10/10{minute}00.jpg",
            captured_at=scheduled_at,
            status=status,
            started_at=None if status == JobStatus.PENDING else scheduled_at,
        )
        if decision:
            InferenceEvent.objects.create(
                job=job,
                ai_model=cls.model,
                frame_ref=f"frames/2026/12/10/10{minute}00.jpg",
                predicted_label="clean",
                decision=decision,
                rule_version="R1.0",
                detect_count=0,
                captured_at=scheduled_at,
            )
        return job

    def post(self, job, user=None, **data):
        self.client.force_authenticate(user or self.admin)
        url = reverse("inspection-corrections", args=[job.id])
        return self.client.post(url, data, format="json")

    def test_admin_only(self):
        data = {"after_decision": "NG", "correction_reason": "비닐 확인"}
        response = self.post(self.ok_job, user=self.worker, **data)
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.client.force_authenticate(None)
        url = reverse("inspection-corrections", args=[self.ok_job.id])
        response = self.client.post(url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    @mock.patch("apps.inspections.services.broadcast")
    def test_correct_ok_to_ng(self, broadcast):
        # TC-03: 10:30 관리자가 OK → NG 정정, 원래 AI 판정은 남음
        with self.captureOnCommitCallbacks(execute=True):
            response = self.post(
                self.ok_job,
                after_decision="NG",
                correction_reason="사진 우측 하단 비닐 확인",
            )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["before_decision"], "OK")
        self.assertEqual(response.data["after_decision"], "NG")
        self.assertEqual(response.data["corrected_by_name"], "박관리")
        self.assertEqual(response.data["inference_event"], self.ok_job.event.id)
        self.ok_job.event.refresh_from_db()
        self.assertEqual(self.ok_job.event.decision, Decision.OK)
        self.assertEqual(broadcast.call_args.args[0], "correction.created")
        url = reverse("inspection-detail", args=[self.ok_job.id])
        self.assertEqual(self.client.get(url).data["final_decision"], Decision.NG)

    def test_before_is_review_decision(self):
        response = self.post(
            self.reviewed_job, after_decision="NG", correction_reason="재확인 결과 이물"
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["before_decision"], "OK")

    def test_second_correction_starts_from_latest(self):
        self.post(self.ok_job, after_decision="NG", correction_reason="비닐 확인")
        response = self.post(
            self.ok_job, after_decision="OK", correction_reason="비닐이 아니라 배추잎"
        )
        self.assertEqual(response.data["before_decision"], "NG")
        url = reverse("inspection-detail", args=[self.ok_job.id])
        data = self.client.get(url).data
        self.assertEqual(data["final_decision"], Decision.OK)
        self.assertEqual(len(data["corrections"]), 2)

    def test_same_decision_rejected(self):
        response = self.post(self.ok_job, after_decision="OK", correction_reason="확인")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["detail"], "정정 전과 같은 판정입니다.")

    def test_unknown_without_review_rejected(self):
        response = self.post(
            self.unknown_job, after_decision="NG", correction_reason="확인"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["detail"],
            "판정불가 결과는 먼저 재검수해야 정정할 수 있습니다.",
        )

    def test_reason_required(self):
        response = self.post(self.ok_job, after_decision="NG", correction_reason=" ")
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("correction_reason", response.data)
        self.assertFalse(DecisionCorrection.objects.exists())

    def test_failed_job_rejected(self):
        response = self.post(
            self.failed_job, after_decision="NG", correction_reason="확인"
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(
            response.data["detail"],
            "검사 결과가 없는 요청(검사 실패)은 정정할 수 없습니다.",
        )


class LiveStateTest(APITestCase):
    """
    실시간 현황 (SCR-02): 오늘 KPI는 05 문서 4장 예와 같은 값
    결과 4건(AI OK 2, NG 1, UNKNOWN 1), 요청 5건(FAILED 1) → 불량률 33.3, 판정불가율 25.0, 실패율 20.0
    """

    url = reverse("inspection-live")

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.camera = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        cls.monitor = Device.objects.create(
            device_code="MON-01",
            device_name="감시 카메라",
            device_role=DeviceRole.MONITOR,
            device_type=DeviceType.MOCK,
            is_active=True,
            last_motion_at=cls.at(10, 29, 40),
        )
        cls.model = AIModel.objects.create(
            model_key="yolo-kimchi-v1.0",
            model_name="YOLO 이물 검출",
            model_version="v1.0",
            weight_path="weights/best.pt",
            is_active=True,
        )
        cls.session = InspectionSession.objects.create(
            started_by=cls.worker, started_at=cls.at(8, 0)
        )
        cls.make_job(9, 50, Decision.NG, ai_http=200)
        cls.make_job(10, 1, Decision.OK, ai_http=100)
        cls.make_job(10, 2, Decision.OK, ai_http=300)
        cls.unknown = cls.make_job(10, 4, Decision.UNKNOWN, ai_http=200)
        cls.make_job(10, 5, None, status=JobStatus.FAILED)
        # 어제 결과는 오늘 KPI에 안 들어감
        cls.make_job(15, 0, Decision.OK, ai_http=900, day=9)
        Alert.objects.create(
            device=cls.camera,
            inference_event=cls.unknown.event,
            alert_type=AlertType.UNKNOWN,
            message="판정불가: 육안 재검수 필요",
        )
        Alert.objects.create(
            device=cls.camera,
            alert_type=AlertType.INSPECTION_GAP,
            message="검사 공백: 검사 카메라를 확인하세요",
            gap_started_at=cls.at(10, 6),
        )

    @staticmethod
    def at(hour, minute, second=0, day=10):
        return timezone.make_aware(datetime(2026, 12, day, hour, minute, second))

    @classmethod
    def make_job(
        cls, hour, minute, decision, status=JobStatus.SUCCESS, ai_http=None, day=10
    ):
        scheduled_at = cls.at(hour, minute, day=day)
        durations = {"total": ai_http + 50} if ai_http else {"total": 7000}
        if ai_http:
            durations["ai_http"] = ai_http
        job = InspectionJob.objects.create(
            session=cls.session,
            device=cls.camera,
            request_key=uuid.uuid4(),
            scheduled_at=scheduled_at,
            frame_ref=f"frames/2026/12/{day:02d}/{hour:02d}{minute:02d}00.jpg",
            captured_at=scheduled_at,
            status=status,
            started_at=None if status == JobStatus.PENDING else scheduled_at,
            durations_ms=durations,
        )
        if decision:
            InferenceEvent.objects.create(
                job=job,
                ai_model=cls.model,
                frame_ref=f"frames/2026/12/{day:02d}/{hour:02d}{minute:02d}00.jpg",
                predicted_label="clean",
                decision=decision,
                rule_version="R1.0",
                detect_count=0,
                captured_at=scheduled_at,
            )
        return job

    def test_today_kpi(self):
        kpi = services.today_kpi(self.at(10, 30))
        self.assertEqual(
            (kpi["total"], kpi["ok"], kpi["ng"], kpi["unknown"]), (4, 2, 1, 1)
        )
        self.assertEqual(kpi["defect_rate"], 33.3)
        # 최근 30분(10:00~10:30)에는 NG가 없음
        self.assertEqual(kpi["defect_rate_30m"], 0.0)
        self.assertEqual(kpi["unknown_rate"], 25.0)
        self.assertEqual(kpi["failure_rate"], 20.0)
        self.assertEqual(kpi["avg_ai_ms"], 200)
        self.assertEqual(kpi["review_waiting"], 1)
        self.assertTrue(kpi["gap_open"])
        # G6: 10:06에 시작해 아직 열린 검사 공백은 지금(10:30)까지 24분 (KPI-13)
        self.assertEqual(kpi["gap_minutes"], 24)
        # 재검수 · 정정이 없으면 최종 불량률은 AI 기준과 같음 (KPI-14), 정정 0건 (KPI-15)
        self.assertEqual((kpi["final_ok"], kpi["final_ng"]), (2, 1))
        self.assertEqual(kpi["final_defect_rate"], 33.3)
        self.assertEqual(kpi["correction_count"], 0)
        self.assertEqual(
            kpi["hourly"],
            [
                {"hour": 9, "ok": 0, "ng": 1, "unknown": 0},
                {"hour": 10, "ok": 2, "ng": 0, "unknown": 1},
            ],
        )

    def test_empty_day_is_na(self):
        kpi = services.today_kpi(self.at(10, 30, day=11))
        self.assertEqual(kpi["total"], 0)
        for key in (
            "defect_rate",
            "defect_rate_30m",
            "unknown_rate",
            "failure_rate",
            "avg_ai_ms",
            "final_defect_rate",
        ):
            self.assertIsNone(kpi[key], key)
        self.assertEqual(kpi["hourly"], [])
        # 어제 시작한 열린 공백은 다음 날 공백 시간에 안 들어감 (BR-13 공백 시작 날짜)
        self.assertEqual(
            (kpi["gap_minutes"], kpi["final_ok"], kpi["final_ng"]), (0, 0, 0)
        )
        self.assertEqual(kpi["correction_count"], 0)
        # 재검수 대기는 날짜와 상관없이 지금 남은 수
        self.assertEqual(kpi["review_waiting"], 1)

    def test_gap_final_and_correction_kpi(self):
        # G6 (SCR-05-E03): 검사 공백 시간 · 최종 불량률 · 정정 건수
        admin = User.objects.create_user(
            "admin1",
            password="kimchi-line-01",
            full_name="박관리",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        # 경보마다 분 단위로 올려 더함 (09 문서 3.7, 10 문서 검증 쿼리):
        # 09:00:00~09:05:30 → 6분, 09:20:00~09:21:20 → 2분, 열린 공백 10:06~지금 10:30 → 24분 = 32분
        # (합계 30분 50초를 한 번에 올리면 31분이라 순서가 다르면 여기서 걸림)
        for start, end in (
            (self.at(9, 0), self.at(9, 5, 30)),
            (self.at(9, 20), self.at(9, 21, 20)),
        ):
            Alert.objects.create(
                device=self.camera,
                alert_type=AlertType.INSPECTION_GAP,
                message="검사 공백: 검사 카메라를 확인하세요",
                status=AlertStatus.RESOLVED,
                gap_started_at=start,
                gap_ended_at=end,
                resolved_at=end,
            )
        # 어제 23:50에 시작해 오늘 00:20에 끝난 공백은 시작한 날(어제)에 들어감
        Alert.objects.create(
            device=self.camera,
            alert_type=AlertType.INSPECTION_GAP,
            message="검사 공백: 검사 카메라를 확인하세요",
            status=AlertStatus.RESOLVED,
            gap_started_at=self.at(23, 50, day=9),
            gap_ended_at=self.at(0, 20),
            resolved_at=self.at(0, 20),
        )
        # 판정불가 10:04 → 재검수 NG. AI OK 10:01 → NG → 다시 OK (정정 2건), AI OK 10:02 → NG
        ManualReview.objects.create(
            inference_event=self.unknown.event,
            reviewer=self.worker,
            review_decision=ReviewDecision.NG,
        )
        changes = [
            (self.at(10, 1), self.at(10, 10), ReviewDecision.OK, ReviewDecision.NG),
            (self.at(10, 1), self.at(10, 20), ReviewDecision.NG, ReviewDecision.OK),
            (self.at(10, 2), self.at(10, 25), ReviewDecision.OK, ReviewDecision.NG),
            # 어제 결과를 오늘 정정: 정정 건수에는 들어가고 오늘 최종 불량률은 그대로
            (
                self.at(15, 0, day=9),
                self.at(10, 15),
                ReviewDecision.OK,
                ReviewDecision.NG,
            ),
        ]
        for captured_at, corrected_at, before, after in changes:
            DecisionCorrection.objects.create(
                inference_event=InferenceEvent.objects.get(captured_at=captured_at),
                corrected_by=admin,
                before_decision=before,
                after_decision=after,
                correction_reason="사진 재확인",
                corrected_at=corrected_at,
            )
        kpi = services.today_kpi(self.at(10, 30))
        self.assertEqual(kpi["gap_minutes"], 32)
        # 최종 NG 9:50 · 10:02 · 10:04, 최종 OK 10:01 → 3 ÷ 4 = 75.0, AI 기준은 그대로 33.3
        self.assertEqual((kpi["final_ok"], kpi["final_ng"]), (1, 3))
        self.assertEqual(kpi["final_defect_rate"], 75.0)
        self.assertEqual(kpi["defect_rate"], 33.3)
        self.assertEqual(kpi["correction_count"], 4)

    def test_review_clears_waiting(self):
        ManualReview.objects.create(
            inference_event=self.unknown.event,
            reviewer=self.worker,
            review_decision=ReviewDecision.OK,
        )
        self.assertEqual(services.today_kpi(self.at(10, 30))["review_waiting"], 0)

    def test_line_flowing(self):
        self.assertTrue(services.build_live_state(self.at(10, 30))["line_flowing"])
        self.assertFalse(services.build_live_state(self.at(10, 31))["line_flowing"])

    def test_live_api(self):
        self.client.force_authenticate(self.worker)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data
        self.assertEqual(data["session"]["id"], self.session.id)
        self.assertEqual(
            [c["device_code"] for c in data["cameras"]], ["CAM-01", "MON-01"]
        )
        self.assertEqual(data["model_key"], "yolo-kimchi-v1.0")
        self.assertEqual(data["rule_version"], "R1.0")
        # 최신순, 검사 실패 줄 포함, 어제 결과도 최근 목록에는 들어감
        self.assertEqual(len(data["recent"]), 6)
        self.assertEqual(data["recent"][0]["status"], JobStatus.FAILED)
        # G7 · G9: 최근 판정 행에도 최종 판정 출처와 판정 근거
        self.assertEqual(
            [row["final_source"] for row in data["recent"][:2]],
            [None, FinalSource.AI],
        )
        self.assertEqual(data["recent"][1]["reasons"], [])
        self.assertEqual(
            [a["alert_type"] for a in data["open_alerts"]],
            [AlertType.INSPECTION_GAP, AlertType.UNKNOWN],
        )
        self.assertEqual(data["resolved_alerts_today"], [])
        for key in (
            "defect_rate",
            "gap_minutes",
            "final_ok",
            "final_ng",
            "final_defect_rate",
            "correction_count",
        ):
            self.assertIn(key, data["kpi"])

    def test_resolved_alerts_today(self):
        # G3: 한국시간 오늘 해소된 경보만, 최근 해소 순, 판정불가 포함
        admin = User.objects.create_user(
            "admin1",
            password="kimchi-line-01",
            full_name="박관리",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        reviewed = self.make_job(9, 51, Decision.UNKNOWN, ai_http=200)
        Alert.objects.create(
            device=self.camera,
            inference_event=reviewed.event,
            alert_type=AlertType.UNKNOWN,
            message="판정불가: 육안 재검수 필요",
            status=AlertStatus.RESOLVED,
            resolved_at=self.at(9, 58),
        )
        # 00:10 한국시간 = 어제 15:10 UTC. 날짜를 한국시간으로 봐야 들어감
        Alert.objects.create(
            device=self.camera,
            alert_type=AlertType.INSPECTION_GAP,
            message="검사 공백: 검사 카메라를 확인하세요",
            status=AlertStatus.RESOLVED,
            gap_started_at=self.at(0, 5),
            gap_ended_at=self.at(0, 9),
            resolved_at=self.at(0, 10),
        )
        Alert.objects.create(
            device=self.monitor,
            alert_type=AlertType.MONITOR_CHECK,
            message="감시 카메라 점검",
            status=AlertStatus.RESOLVED,
            resolved_at=self.at(10, 20),
            resolved_by=admin,
            resolve_note="렌즈 닦음",
        )
        # 어제 23:50 한국시간에 해소된 경보는 빠짐
        Alert.objects.create(
            device=self.camera,
            alert_type=AlertType.INSPECTION_GAP,
            message="검사 공백: 검사 카메라를 확인하세요",
            status=AlertStatus.RESOLVED,
            gap_started_at=self.at(23, 40, day=9),
            gap_ended_at=self.at(23, 49, day=9),
            resolved_at=self.at(23, 50, day=9),
        )
        data = LiveStateSerializer(services.build_live_state(self.at(10, 30))).data
        rows = data["resolved_alerts_today"]
        self.assertEqual(
            [a["alert_type"] for a in rows],
            [AlertType.MONITOR_CHECK, AlertType.UNKNOWN, AlertType.INSPECTION_GAP],
        )
        # 행 모양은 열린 경보와 같음. 수동 해소만 해소자 이름이 있음
        self.assertEqual(set(rows[0]), set(data["open_alerts"][0]))
        self.assertEqual(
            [(a["resolved_by_name"], a["resolve_note"]) for a in rows],
            [("박관리", "렌즈 닦음"), (None, ""), (None, "")],
        )
        # 열린 경보 2건은 그대로 열린 경보에만 있음
        self.assertEqual(len(data["open_alerts"]), 2)

    def test_no_session_and_no_model(self):
        InspectionSession.objects.filter(id=self.session.id).update(
            status=SessionStatus.STOPPED, ended_by=self.worker, ended_at=self.at(17, 20)
        )
        AIModel.objects.filter(id=self.model.id).update(is_active=False)
        self.client.force_authenticate(self.worker)
        data = self.client.get(self.url).data
        self.assertIsNone(data["session"])
        self.assertIsNone(data["model_key"])

    def test_recent_limited_to_20(self):
        for minute in range(20):
            self.make_job(11, minute, Decision.OK, ai_http=100)
        self.client.force_authenticate(self.worker)
        data = self.client.get(self.url).data
        self.assertEqual(len(data["recent"]), 20)
        self.assertEqual(data["recent"][0]["scheduled_at"][11:16], "11:19")

    def test_anonymous_unauthorized(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class AIServerContractTest(TestCase):
    """
    실제 AI 서버(POST /predict/image) 응답 1개가 호출 · 응답 검사 · 판정 · 저장을 그대로 통과하는지 (서버 없이 돎)
    응답은 kimchi-yolo11n-640-tmp1 모델로 Val 표본 1장(250410_150559581998.jpg)을 추론한 그대로
    """

    fixtures = ["mock_model", "tmp1_model"]

    REAL_RESPONSE = {
        "model_key": "kimchi-yolo11n-640-tmp1",
        "detections": [
            {
                "class_id": 6,
                "class_name": "green_onion_pepper",
                "box_confidence": 0.8703,
                "bbox": [1216.5, 978.3, 1362.7, 1119.8],
            },
            {
                "class_id": 6,
                "class_name": "green_onion_pepper",
                "box_confidence": 0.8599,
                "bbox": [3010.8, 542.0, 3180.2, 684.7],
            },
            {
                "class_id": 6,
                "class_name": "green_onion_pepper",
                "box_confidence": 0.4802,
                "bbox": [2467.0, 644.7, 2560.0, 958.9],
            },
            {
                "class_id": 6,
                "class_name": "green_onion_pepper",
                "box_confidence": 0.3957,
                "bbox": [2504.7, 633.3, 2581.2, 931.3],
            },
            {
                "class_id": 6,
                "class_name": "green_onion_pepper",
                "box_confidence": 0.3923,
                "bbox": [732.7, 499.3, 900.4, 594.4],
            },
            {
                "class_id": 6,
                "class_name": "green_onion_pepper",
                "box_confidence": 0.3281,
                "bbox": [2387.2, 671.1, 2543.2, 958.9],
            },
            {
                "class_id": 6,
                "class_name": "green_onion_pepper",
                "box_confidence": 0.2967,
                "bbox": [2519.3, 631.8, 2585.2, 857.0],
            },
        ],
        "frame_quality": "ok",
        "elapsed_ms": 197,
    }

    @classmethod
    def setUpTestData(cls):
        worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.camera = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        cls.session = InspectionSession.objects.create(started_by=worker)

    def setUp(self):
        media = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, media)
        override = override_settings(
            MEDIA_ROOT=media,
            AI_USE_MOCK=False,
            AI_SERVER_URL="http://127.0.0.1:8001",
        )
        override.enable()
        self.addCleanup(override.disable)
        frame_ref = "frames/2026/12/16/120000.jpg"
        (media / frame_ref).parent.mkdir(parents=True)
        (media / frame_ref).write_bytes(b"jpg")
        captured_at = timezone.make_aware(datetime(2026, 12, 16, 12, 0))
        self.job = InspectionJob.objects.create(
            session=self.session,
            device=self.camera,
            request_key=services.make_request_key(self.session.id, captured_at),
            scheduled_at=captured_at,
            frame_ref=frame_ref,
            captured_at=captured_at,
        )

    @mock.patch("apps.ai_gateway.services.requests.post")
    def test_real_response_goes_through(self, post):
        post.return_value = mock.Mock(status_code=200)
        post.return_value.json.return_value = self.REAL_RESPONSE
        event = services.run_inference(self.job.id)

        # 보낸 요청: 사진 파일 + 폼 4칸, request_key는 요청 행 값
        args, kwargs = post.call_args
        self.assertEqual(args[0], "http://127.0.0.1:8001/predict/image")
        self.assertIn("file", kwargs["files"])
        self.assertEqual(kwargs["data"]["request_key"], str(self.job.request_key))

        # 판정 R1.0: 0.5 이상 박스가 있어 NG, 0.3 미만 박스 1개는 저장하지 않음
        self.assertEqual(event.decision, Decision.NG)
        self.assertEqual(
            event.reasons,
            [
                "foreign_object:green_onion_pepper:0.87",
                "foreign_object:green_onion_pepper:0.86",
            ],
        )
        self.assertEqual(event.ai_model.model_key, "kimchi-yolo11n-640-tmp1")
        self.assertEqual(event.predicted_label, "foreign_object")
        self.assertEqual(event.max_confidence, 0.8703)
        self.assertEqual(event.detect_count, 6)
        self.assertEqual(
            list(event.detections.order_by("id").values_list("bbox", flat=True)),
            [d["bbox"] for d in self.REAL_RESPONSE["detections"][:6]],
        )

        # 원천에는 응답 그대로 (박스 7개), 요청은 SUCCESS
        raw_log = RawInferenceLog.objects.get(job=self.job)
        self.assertEqual(raw_log.http_status, 200)
        self.assertEqual(raw_log.response_payload, self.REAL_RESPONSE)
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobStatus.SUCCESS)

        # fixture를 mock 다음에 넣으면 사용 중 모델은 tmp1 하나
        self.assertEqual(
            list(
                AIModel.objects.filter(is_active=True).values_list(
                    "model_key", flat=True
                )
            ),
            ["kimchi-yolo11n-640-tmp1"],
        )

    @mock.patch("apps.ai_gateway.services.requests.post")
    def test_unstorable_response_fails_with_raw_log(self, post):
        # R1-01: DB(jsonb)에 넣을 수 없는 값이 든 응답도 원천 1줄(글자)을 남기고
        # 정제에서 invalid response로 FAILED. 검사(시뮬레이터)로 오류가 올라가지 않음
        text = json.dumps(self.REAL_RESPONSE)
        cases = {
            "NaN": (text.replace("0.8703", "NaN"), None),
            "NUL 글자": (text.replace('"ok"', '"ok\\u0000"'), None),
            "짝 없는 서로게이트": (text.replace('"ok"', '"ok\\ud800"'), None),
            "NUL 바이트": ("<html>\x00</html>", "<html>\\u0000</html>"),
        }
        for minute, (name, (body, stored)) in enumerate(cases.items(), start=1):
            with self.subTest(name=name):
                captured_at = self.job.captured_at + timedelta(minutes=minute)
                job = InspectionJob.objects.create(
                    session=self.session,
                    device=self.camera,
                    request_key=services.make_request_key(self.session.id, captured_at),
                    scheduled_at=captured_at,
                    frame_ref=self.job.frame_ref,
                    captured_at=captured_at,
                )
                response = requests.Response()
                response.status_code = 200
                response.raw = BytesIO(body.encode())
                response.encoding = "utf-8"
                post.return_value = response
                self.assertIsNone(services.run_inference(job.id))

                raw_log = RawInferenceLog.objects.get(job=job)
                self.assertEqual(raw_log.http_status, 200)
                self.assertEqual(raw_log.response_payload, stored or body)
                job.refresh_from_db()
                self.assertEqual(job.status, JobStatus.FAILED)
                self.assertEqual(job.error_message, "invalid response")
        self.assertFalse(InferenceEvent.objects.exists())


class ClassNamesMatchAIServerTest(SimpleTestCase):
    """
    이물 종류 대응표가 AI 서버(ai-server/models/yolo_model.py)와 글자까지 같은지
    AI 서버 파일을 import하지 않고 ast로 읽음 (torch 없이 돎)
    """

    def test_same_as_ai_server(self):
        path = settings.BASE_DIR.parent / "ai-server" / "models" / "yolo_model.py"
        tree = ast.parse(path.read_text(encoding="utf-8"))
        tables = [
            ast.literal_eval(node.value)
            for node in tree.body
            if isinstance(node, ast.Assign)
            and any(
                isinstance(t, ast.Name) and t.id == "CLASS_NAMES" for t in node.targets
            )
        ]
        self.assertEqual(tables, [services.CLASS_NAMES])


class RejudgeCommandTest(TestCase):
    """
    PL-07 재판정 (manage.py rejudge, 12 문서 5.7 · TC-13)
    12-21 하루를 R1.0으로 정제 · 마감해 둠: 09:00 OK(정정 OK → NG) · 09:01 NG 0.75 · 09:02 UNKNOWN 0.4(재검수 OK)
    · 09:03 NG 0.75 · 09:04 UNKNOWN 흐림(재검수 NG). R1.1(NG_CONF 0.8)이면 NG 0.75 두 건이 UNKNOWN
    """

    fixtures = ["mock_model"]
    day = date(2026, 12, 21)

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.admin = User.objects.create_user(
            "admin1",
            password="kimchi-line-01",
            full_name="박관리",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        cls.camera = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        cls.session = InspectionSession.objects.create(
            started_by=cls.worker,
            status=SessionStatus.STOPPED,
            ended_by=cls.worker,
            ended_at=cls.at(10),
        )
        cls.ok, cls.ng1, cls.unknown, cls.ng2, cls.blur = [
            cls.make_event(minute, detections, quality)
            for minute, detections, quality in [
                (0, [], "ok"),
                (1, [0.75], "ok"),
                (2, [0.4], "ok"),
                (3, [0.75], "ok"),
                (4, [], "blur"),
            ]
        ]
        services.create_correction(cls.admin, cls.ok.job, "NG", "사진 재확인")
        services.create_review(cls.worker, cls.unknown, ReviewDecision.OK)
        services.create_review(cls.worker, cls.blur, ReviewDecision.NG)
        close_day(cls.admin, cls.day)

    @staticmethod
    def at(minute, day=21):
        return timezone.make_aware(datetime(2026, 12, day, 9, minute))

    @classmethod
    def make_event(cls, minute, confidences, quality, day=21):
        # 실제 흐름대로 요청 RUNNING → 성공 원천 → 정제(R1.0)
        captured_at = cls.at(minute, day)
        job = InspectionJob.objects.create(
            session=cls.session,
            device=cls.camera,
            request_key=uuid.uuid4(),
            scheduled_at=captured_at,
            frame_ref=f"frames/2026/12/{day}/09{minute:02d}00.jpg",
            captured_at=captured_at,
            status=JobStatus.RUNNING,
            started_at=captured_at,
        )
        payload = {
            "model_key": "mock",
            "detections": [
                {
                    "class_id": 1,
                    "class_name": "plastic_stone_metal",
                    "box_confidence": confidence,
                    "bbox": [120, 80, 220, 160],
                }
                for confidence in confidences
            ],
            "frame_quality": quality,
            "elapsed_ms": 0,
        }
        raw_log = RawInferenceLog.objects.create(
            job=job,
            attempt_no=1,
            request_payload={"frame_ref": job.frame_ref},
            response_payload=payload,
            http_status=200,
            requested_at=captured_at,
            received_at=captured_at + timedelta(milliseconds=150),
        )
        return services.refine_inference(job, raw_log)

    def rejudge(self, *extra, day_from="2026-12-21", day_to="2026-12-21"):
        out = StringIO()
        call_command("rejudge", "--from", day_from, "--to", day_to, *extra, stdout=out)
        return out.getvalue()

    def decisions(self):
        return dict(InferenceEvent.objects.values_list("job_id", "decision"))

    def human_counts(self):
        return (
            RawInferenceLog.objects.count(),
            ManualReview.objects.count(),
            DecisionCorrection.objects.count(),
            InspectionJob.objects.filter(status=JobStatus.SUCCESS).count(),
            Alert.objects.filter(status=AlertStatus.RESOLVED).count(),
        )

    def test_rule_must_match_setting(self):
        # 결정 8: --rule이 설정 RULE_VERSION과 다르면 아무것도 안 함
        before = self.decisions()
        with self.assertRaisesMessage(
            CommandError, "설정 RULE_VERSION R1.0과 다릅니다"
        ):
            self.rejudge("--rule", "R1.1")
        self.assertEqual(self.decisions(), before)

    def test_same_rule_changes_nothing(self):
        out = self.rejudge("--rule", "R1.0")
        self.assertIn(
            "2026-12-21: 결과 5건 · 고침 0 · 판정 바뀜 0 · 검출 다시 만듦 0 · 원천 없음 0",
            out,
        )
        self.assertIn("판정 · 검출이 바뀐 결과 없음", out)

    @override_settings(NG_CONF=0.8, RULE_VERSION="R1.1")
    def test_dry_run_saves_nothing(self):
        before = (self.decisions(), self.human_counts(), Alert.objects.count())
        out = self.rejudge("--rule", "R1.1", "--dry-run")
        self.assertIn("dry-run: 저장하지 않음", out)
        self.assertIn(
            "2026-12-21: 결과 5건 · 고침 5 · 판정 바뀜 2 · 검출 다시 만듦 0 · 원천 없음 0"
            " · 판정불가 경보 열림 2 · 해소 0 · 재검수 대기 2",
            out,
        )
        self.assertIn(
            f"요청 #{self.ng1.job_id} 09:01:00 NG → UNKNOWN (low_confidence:0.75)", out
        )
        self.assertEqual(
            (self.decisions(), self.human_counts(), Alert.objects.count()), before
        )
        self.assertFalse(InferenceEvent.objects.exclude(rule_version="R1.0").exists())

    @override_settings(NG_CONF=0.8, RULE_VERSION="R1.1")
    def test_new_unknown_opens_alert_and_keeps_human_records(self):
        # TC-13: 원천 · 재검수 · 정정 · 요청 상태 · 해소된 경보는 그대로, 새 UNKNOWN 2건에 판정불가 경보
        before = self.human_counts()
        out = self.rejudge("--rule", "R1.1")
        self.assertIn(
            "2026-12-21: 마감한 날 → 재검수 대기 2건을 처리한 뒤 다시 마감", out
        )
        decisions = self.decisions()
        self.assertEqual(decisions[self.ng1.job_id], Decision.UNKNOWN)
        self.assertEqual(decisions[self.ng2.job_id], Decision.UNKNOWN)
        self.assertEqual(decisions[self.ok.job_id], Decision.OK)
        self.ng1.refresh_from_db()
        self.assertEqual(self.ng1.reasons, ["low_confidence:0.75"])
        self.assertEqual(self.ng1.detect_count, 1)
        self.assertEqual(
            set(InferenceEvent.objects.values_list("rule_version", flat=True)), {"R1.1"}
        )
        opened = Alert.objects.filter(status=AlertStatus.OPEN)
        self.assertEqual(
            set(opened.values_list("inference_event_id", flat=True)),
            {self.ng1.id, self.ng2.id},
        )
        self.assertEqual(self.human_counts(), before)
        # 같은 규칙으로 다시 돌리면 바뀌는 것 없음
        out = self.rejudge("--rule", "R1.1")
        self.assertIn("고침 0 · 판정 바뀜 0", out)
        self.assertEqual(opened.count(), 2)

    @override_settings(NG_CONF=0.35, RULE_VERSION="R1.1")
    def test_unknown_to_ng_resolves_open_alert_by_system(self):
        # 12-20 재검수 전 UNKNOWN 0.4 (경보 열림) → NG 기준 0.35면 NG, 경보는 시스템이 해소
        with override_settings(NG_CONF=0.5, RULE_VERSION="R1.0"):
            waiting = self.make_event(0, [0.4], "ok", day=20)
        alert = Alert.objects.get(inference_event=waiting)
        out = self.rejudge("--rule", "R1.1", day_from="2026-12-20")
        self.assertIn("2026-12-20: 결과 1건 · 고침 1 · 판정 바뀜 1", out)
        self.assertIn("해소 1 · 재검수 대기 0", out)
        alert.refresh_from_db()
        self.assertEqual(alert.status, AlertStatus.RESOLVED)
        self.assertIsNone(alert.resolved_by)
        self.assertIsNotNone(alert.resolved_at)
        self.assertEqual(alert.resolve_note, "재판정으로 판정 변경")
        waiting.refresh_from_db()
        self.assertEqual(waiting.decision, Decision.NG)

    def test_reviewed_result_gets_no_new_alert(self):
        # 재검수한 UNKNOWN 0.4: NG로 바뀌었다가 다시 UNKNOWN이 돼도 경보를 열지 않음 (해소된 경보도 그대로)
        resolved = Alert.objects.get(inference_event=self.unknown)
        with override_settings(NG_CONF=0.35, RULE_VERSION="R1.1"):
            self.rejudge("--rule", "R1.1")
        with override_settings(NG_CONF=0.5, RULE_VERSION="R1.2"):
            out = self.rejudge("--rule", "R1.2")
        self.unknown.refresh_from_db()
        self.assertEqual(self.unknown.decision, Decision.UNKNOWN)
        self.assertIn("판정불가 경보 열림 0", out)
        self.assertEqual(Alert.objects.filter(inference_event=self.unknown).count(), 1)
        self.assertEqual(
            Alert.objects.get(pk=resolved.pk).resolved_at, resolved.resolved_at
        )

    @override_settings(DETECT_MIN_CONF=0.5, RULE_VERSION="R1.1")
    def test_detect_threshold_change_recreates_detections(self):
        # 저장 기준 0.5: 0.4 박스는 원천에만 남고 검출을 다시 만듦 → 검출 없음 · OK
        out = self.rejudge("--rule", "R1.1")
        self.assertIn(
            f"요청 #{self.unknown.job_id} 09:02:00 UNKNOWN → OK · 검출 1 → 0 (근거 없음)",
            out,
        )
        self.unknown.refresh_from_db()
        self.assertEqual(self.unknown.detect_count, 0)
        self.assertEqual(self.unknown.predicted_label, "clean")
        self.assertEqual(self.unknown.max_confidence, 0.4)
        self.assertFalse(self.unknown.detections.exists())
        self.assertEqual(self.ng1.detections.count(), 1)

    def test_missing_raw_is_skipped(self):
        RawInferenceLog.objects.filter(job=self.ng1.job).update(http_status=500)
        with override_settings(NG_CONF=0.8, RULE_VERSION="R1.1"):
            out = self.rejudge("--rule", "R1.1")
        self.assertIn("원천 없음 1", out)
        self.assertIn(f"요청 #{self.ng1.job_id}: 성공 원천이 없거나 깨져 건너뜀", out)
        self.ng1.refresh_from_db()
        self.assertEqual((self.ng1.decision, self.ng1.rule_version), ("NG", "R1.0"))

    @override_settings(NG_CONF=0.8, RULE_VERSION="R1.1")
    def test_failed_day_keeps_other_days(self):
        # 날짜마다 한 트랜잭션: 12-20이 실패해도 12-21은 저장
        with override_settings(NG_CONF=0.5, RULE_VERSION="R1.0"):
            other = self.make_event(0, [0.75], "ok", day=20)
        original = services.rejudge_event

        def broken(event, *args):
            if event.pk == other.pk:
                raise RuntimeError("연결 끊김")
            return original(event, *args)

        with mock.patch.object(services, "rejudge_event", side_effect=broken):
            with self.assertRaisesMessage(CommandError, "실패한 날짜 1개: 2026-12-20"):
                self.rejudge("--rule", "R1.1", day_from="2026-12-20")
        other.refresh_from_db()
        self.assertEqual((other.decision, other.rule_version), ("NG", "R1.0"))
        self.assertEqual(self.decisions()[self.ng1.job_id], Decision.UNKNOWN)


class PipelineLogTest(TestCase):
    """
    로그 공통 형식 (12 문서 473행): 지금 동기 흐름의 로그 자리, 저장 충돌 경고
    같은 요청의 줄은 같은 request_key를 가짐 (AI 서버 로그와 이어 찾는 값)
    """

    fixtures = ["mock_model"]

    @classmethod
    def setUpTestData(cls):
        worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.camera = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        cls.session = InspectionSession.objects.create(
            started_by=worker,
            started_at=timezone.make_aware(datetime(2026, 12, 10, 8, 0)),
        )

    def setUp(self):
        media = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, media)
        override = override_settings(
            MEDIA_ROOT=media,
            FRAME_DIR=media / "frames",
            AI_USE_MOCK=True,
            AI_MOCK_SCHEDULE="",
        )
        override.enable()
        self.addCleanup(override.disable)
        day_dir = media / "frames" / "2026" / "12" / "10"
        day_dir.mkdir(parents=True)
        (day_dir / "101600.jpg").write_bytes(b"jpg")
        self.now = timezone.make_aware(datetime(2026, 12, 10, 10, 16, 5))

    def create_job(self):
        return services.create_inspection_job(now=self.now).job

    def test_success_flow_lines(self):
        with self.assertLogs("apps.inspections.services", "INFO") as logs:
            job = self.create_job()
            services.run_inference(job.id)
        records = logs.records
        self.assertEqual(
            [r.event for r in records],
            ["job.created", "job.started", "ai.call", "result.saved", "job.done"],
        )
        self.assertEqual({r.fields["request_key"] for r in records}, {job.request_key})
        self.assertEqual({r.fields["job_id"] for r in records}, {job.id})
        self.assertTrue(all(r.levelname == "INFO" for r in records))
        call = records[2].fields
        self.assertEqual((call["attempt"], call["http_status"]), (1, 200))
        self.assertNotIn("error", call)
        saved, done = records[3].fields, records[4].fields
        self.assertEqual((saved["decision"], saved["detect_count"]), (Decision.OK, 0))
        job.refresh_from_db()
        self.assertEqual(done["status"], JobStatus.SUCCESS)
        self.assertEqual(done["duration_ms"], job.durations_ms["total"])

    @mock.patch("apps.inspections.services.time.sleep")
    @mock.patch("apps.inspections.services.call_predict", return_value=TIMEOUT)
    def test_failed_flow_lines(self, call_predict, sleep):
        job = self.create_job()
        with self.assertLogs("apps.inspections.services", "INFO") as logs:
            services.run_inference(job.id)
        self.assertEqual(
            [(r.event, r.levelname) for r in logs.records],
            [("job.started", "INFO")]
            + [("ai.call", "WARNING")] * 4
            + [("job.failed", "ERROR")],
        )
        self.assertEqual([r.fields["attempt"] for r in logs.records[1:5]], [1, 2, 3, 4])
        self.assertEqual(logs.records[1].fields["error"], "timeout")
        failed = logs.records[-1].fields
        self.assertEqual(failed["status"], JobStatus.FAILED)
        self.assertEqual(failed["error"], "FastAPI timeout x4")

    def test_no_camera_skips_without_log(self):
        # Beat가 몇 초마다 부르므로 요청 생성은 조용히 건너뜀 (경고는 경보 점검이 1분에 1번)
        Device.objects.filter(pk=self.camera.pk).update(is_active=False)
        with self.assertNoLogs("apps.inspections.services", "WARNING"):
            self.assertIsNone(self.create_job())

    def test_save_conflicts_warn(self):
        # 8번에서 미룬 저장 충돌 3곳: 동작은 그대로(조용히 건너뜀) 두고 경고 1줄만 더함
        job = self.create_job()
        with self.subTest(case="TC-05 같은 회차"):
            with mock.patch.object(
                services, "next_round_start", return_value=job.scheduled_at
            ), self.assertLogs("apps.inspections.services", "WARNING") as logs:
                self.assertIsNone(self.create_job())
            [record] = logs.records
            self.assertEqual(record.event, "job.duplicate")
            self.assertEqual(record.fields["scheduled_at"], job.scheduled_at)
        with self.subTest(case="CK-08 같은 시도"):
            # 다른 실행이 같은 시도 번호의 원천을 먼저 저장한 경우
            RawInferenceLog.objects.create(
                job=job,
                attempt_no=1,
                request_payload={},
                response_payload=MOCK_RESPONSE,
                http_status=200,
                requested_at=self.now,
                received_at=self.now,
            )
            with self.assertLogs("apps.inspections.services", "WARNING") as logs:
                self.assertIsNone(services.run_inference(job.id))
            [record] = logs.records
            self.assertEqual(record.event, "raw.duplicate")
            self.assertEqual(record.fields["attempt"], 1)
        with self.subTest(case="TC-06 같은 결과"):
            # 정제가 끝난 뒤 요청이 다시 RUNNING으로 보이는 경우 (결과는 요청당 1건)
            raw_log = RawInferenceLog.objects.get(job=job)
            self.assertIsNotNone(services.refine_inference(job, raw_log))
            InspectionJob.objects.filter(pk=job.pk).update(status=JobStatus.RUNNING)
            with self.assertLogs("apps.inspections.services", "WARNING") as logs:
                self.assertIsNone(services.refine_inference(job, raw_log))
            [record] = logs.records
            self.assertEqual(record.event, "result.duplicate")
            self.assertEqual(InferenceEvent.objects.filter(job=job).count(), 1)
        with self.subTest(case="끝난 요청은 실패 줄 없음"):
            # 늦게 온 실패 처리(멈춘 요청 정리 등)는 끝난 요청을 바꾸지 않으므로 로그도 없음
            InspectionJob.objects.filter(pk=job.pk).update(status=JobStatus.SUCCESS)
            with self.assertNoLogs("apps.inspections.services", "INFO"):
                services.fail_job(job, "stale job (worker lost)")


class InferenceTaskTest(TestCase):
    """
    Celery 작업 run_inference_task (12 문서 5.2): Worker가 받은 작업 1번 = task 줄 2개,
    검사 일은 run_inference 그대로. 여기서는 Worker 없이 작업을 바로 실행(apply)해서 확인
    """

    fixtures = ["mock_model"]

    @classmethod
    def setUpTestData(cls):
        worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        InspectionSession.objects.create(
            started_by=worker,
            started_at=timezone.make_aware(datetime(2026, 12, 10, 8, 0)),
        )

    def setUp(self):
        media = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, media)
        override = override_settings(
            MEDIA_ROOT=media,
            FRAME_DIR=media / "frames",
            AI_USE_MOCK=True,
            AI_MOCK_SCHEDULE="",
        )
        override.enable()
        self.addCleanup(override.disable)
        day_dir = media / "frames" / "2026" / "12" / "10"
        day_dir.mkdir(parents=True)
        (day_dir / "101600.jpg").write_bytes(b"jpg")
        now = timezone.make_aware(datetime(2026, 12, 10, 10, 16, 5))
        self.job = services.create_inspection_job(now=now).job

    def run_task(self):
        tasks.run_inference_task.apply(args=[self.job.id])
        self.job.refresh_from_db()

    def test_task_runs_inference_with_task_lines(self):
        with self.assertLogs("apps.inspections", "INFO") as logs:
            self.run_task()
        self.assertEqual(self.job.status, JobStatus.SUCCESS)
        self.assertEqual(
            [r.event for r in logs.records],
            [
                "task.started",
                "job.started",
                "ai.call",
                "result.saved",
                "job.done",
                "task.done",
            ],
        )
        started, done = logs.records[0].fields, logs.records[-1].fields
        self.assertEqual(started["task_id"], done["task_id"])
        self.assertEqual(
            (done["job_id"], done["status"]), (self.job.id, JobStatus.SUCCESS)
        )
        self.assertIn("duration_ms", done)

    def test_second_delivery_does_not_run_again(self):
        # acks_late: Worker가 죽으면 같은 작업이 다시 옴 → 조건부 UPDATE로 바로 끝 (12 문서 5.2 1번)
        self.run_task()
        with self.assertLogs("apps.inspections", "INFO") as logs:
            self.run_task()
        self.assertEqual([r.event for r in logs.records], ["task.started", "task.done"])
        self.assertEqual(logs.records[-1].fields["status"], JobStatus.SUCCESS)
        self.assertEqual(RawInferenceLog.objects.filter(job=self.job).count(), 1)
        self.assertEqual(InferenceEvent.objects.filter(job=self.job).count(), 1)

    def test_soft_time_limit_fails_job(self):
        with mock.patch.object(
            services, "call_predict", side_effect=SoftTimeLimitExceeded()
        ):
            self.run_task()
        self.assertEqual(
            (self.job.status, self.job.error_message), (JobStatus.FAILED, "time limit")
        )
        self.assertFalse(InferenceEvent.objects.filter(job=self.job).exists())

    def test_worker_settings(self):
        # Worker가 run_inference_task를 찾고 12 문서 5.2 설정으로 도는지
        self.assertIn("apps.inspections.tasks.run_inference_task", celery_app.tasks)
        conf = celery_app.conf
        self.assertEqual(
            (
                conf.task_acks_late,
                conf.task_reject_on_worker_lost,
                conf.worker_prefetch_multiplier,
                conf.task_soft_time_limit,
                conf.task_time_limit,
                conf.task_ignore_result,
            ),
            (True, True, 1, 40, 45, True),
        )

    def test_enqueue_logs_queued_with_task_id(self):
        # 접수 = 요청 id를 큐에 넣음. 테스트에서는 작업이 그 자리에서 실행돼 job.queued가 맨 뒤
        with self.assertLogs("apps.inspections", "INFO") as logs:
            task_id = tasks.enqueue_inference(self.job)
        self.job.refresh_from_db()
        self.assertEqual(self.job.status, JobStatus.SUCCESS)
        started, queued = logs.records[0], logs.records[-1]
        self.assertEqual((started.event, queued.event), ("task.started", "job.queued"))
        self.assertEqual(started.fields["task_id"], task_id)
        self.assertEqual(
            (queued.fields["job_id"], queued.fields["request_key"]),
            (self.job.id, self.job.request_key),
        )
        self.assertEqual(queued.fields["task_id"], task_id)
        self.assertIn("duration_ms", queued.fields)

    def test_beat_task_creates_and_enqueues(self):
        # Beat 작업 1번 = 새 회차 사진으로 요청 생성 → 큐 (테스트에서는 작업이 그 자리에서 실행)
        now = timezone.localtime()
        frame_dir = settings.FRAME_DIR / now.strftime("%Y/%m/%d")
        frame_dir.mkdir(parents=True, exist_ok=True)
        (frame_dir / f"{now:%H%M%S}.jpg").write_bytes(b"jpg")
        tasks.create_inspection_job_task.apply()
        job = InspectionJob.objects.latest("scheduled_at")
        self.assertNotEqual(job, self.job)
        self.assertEqual(job.status, JobStatus.SUCCESS)
        # 새 사진이 없으면 아무것도 하지 않음
        tasks.create_inspection_job_task.apply()
        self.assertEqual(InspectionJob.objects.count(), 2)

    def test_queue_unavailable_fails_job(self):
        # 5-1 큐 등록 실패: Redis가 꺼져 있으면 delay가 OperationalError
        # → 접수 성공으로 치지 않고 FAILED "queue unavailable", AI 호출 · 결과 없음
        with mock.patch.object(
            tasks.run_inference_task,
            "delay",
            side_effect=OperationalError("Connection refused"),
        ), self.assertLogs("apps.inspections", "INFO") as logs:
            self.assertIsNone(tasks.enqueue_inference(self.job))
        self.job.refresh_from_db()
        self.assertEqual(
            (self.job.status, self.job.error_message),
            (JobStatus.FAILED, "queue unavailable"),
        )
        self.assertEqual([r.event for r in logs.records], ["job.failed"])
        self.assertFalse(RawInferenceLog.objects.filter(job=self.job).exists())
        self.assertFalse(InferenceEvent.objects.filter(job=self.job).exists())


class BeatScheduleTest(SimpleTestCase):
    """
    Celery Beat 일정 (12 문서 9장)과 검사 간격 설정값 확인 (켤 때)
    """

    def test_beat_schedule_points_to_registered_tasks(self):
        # Worker가 켜질 때처럼 각 앱의 tasks.py를 찾아 등록한 뒤, 일정 3개가 그 작업을 가리키는지
        celery_app.loader.import_default_modules()
        schedule = celery_app.conf.beat_schedule
        self.assertEqual(
            {entry["task"]: entry["schedule"] for entry in schedule.values()},
            {
                "apps.inspections.tasks.create_inspection_job_task": 5,
                "apps.alerts.tasks.check_alerts_task": 60,
                "apps.alerts.tasks.watch_monitor_camera_task": 10,
            },
        )
        for entry in schedule.values():
            self.assertIn(entry["task"], celery_app.tasks)
            # Worker가 늦게 받으면 밀린 것은 버림
            self.assertEqual(entry["options"]["expires"], entry["schedule"])

    def test_interval_check(self):
        # 0 이하는 오류(켜지 않음), 30초 미만은 주의, 그 밖은 조용히
        for interval, expected in (
            (60, []),
            (30, []),
            (29, ["inspections.W001"]),
            (0, ["inspections.E001"]),
            (-5, ["inspections.E001"]),
        ):
            with self.subTest(interval=interval), override_settings(
                INSPECTION_INTERVAL_SEC=interval
            ):
                self.assertEqual(
                    [message.id for message in check_inspection_interval(None)],
                    expected,
                )

    @override_settings(INSPECTION_INTERVAL_SEC=0)
    def test_bad_interval_stops_startup(self):
        # runserver · 관리 명령이 켤 때 도는 점검에 등록돼 있음
        with self.assertRaises(SystemCheckError):
            call_command("check", stdout=StringIO(), stderr=StringIO())


class PipelineMetricsTest(TestCase):
    """
    12번 모니터링 지표 (metrics.py): Worker가 세는 M01 · M02 · M04 · M06, /pipeline-metrics의 M03, Worker 9101
    값은 Prometheus 기본 모음(REGISTRY)에서 테스트 전후 차이로 봄 (다른 테스트가 먼저 센 값이 있어도 됨)
    """

    fixtures = ["mock_model"]

    @classmethod
    def setUpTestData(cls):
        worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.MOCK,
            is_active=True,
        )
        InspectionSession.objects.create(
            started_by=worker,
            started_at=timezone.make_aware(datetime(2026, 12, 10, 8, 0)),
        )

    def setUp(self):
        media = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, media)
        override = override_settings(
            MEDIA_ROOT=media,
            FRAME_DIR=media / "frames",
            AI_USE_MOCK=True,
            AI_MOCK_SCHEDULE="",
        )
        override.enable()
        self.addCleanup(override.disable)
        day_dir = media / "frames" / "2026" / "12" / "10"
        day_dir.mkdir(parents=True)
        (day_dir / "101600.jpg").write_bytes(b"jpg")
        now = timezone.make_aware(datetime(2026, 12, 10, 10, 16, 5))
        self.job = services.create_inspection_job(now=now).job

    def snapshot(self):
        def value(name, **labels):
            return REGISTRY.get_sample_value(name, labels) or 0.0

        finished = "kimchi_jobs_finished_total"
        seconds = "kimchi_stage_duration_seconds_count"
        return {
            "queued": value("kimchi_jobs_queued_total"),
            "success": value(finished, status="SUCCESS", reason="none"),
            "time_limit": value(finished, status="FAILED", reason="time_limit"),
            "queue": value(finished, status="FAILED", reason="queue"),
            "queue_wait": value(seconds, stage="queue_wait"),
            "end_to_end": value(seconds, stage="end_to_end"),
        }

    def changes(self, before):
        # 전후로 달라진 지표만 {이름: 늘어난 수}
        after = self.snapshot()
        return {
            key: after[key] - before[key] for key in after if after[key] != before[key]
        }

    def test_enqueue_counts_queued_and_finished(self):
        # 접수 1 → 실행 → SUCCESS 1, 대기 · 전체 시간 1건씩 (테스트에서는 작업이 그 자리에서 실행)
        before = self.snapshot()
        tasks.enqueue_inference(self.job)
        self.assertEqual(
            self.changes(before),
            {"queued": 1, "success": 1, "queue_wait": 1, "end_to_end": 1},
        )

    def test_second_delivery_counts_once(self):
        # 같은 작업이 다시 와도(acks_late) 실행하지 않으므로 지표도 그대로
        tasks.run_inference_task.apply(args=[self.job.id])
        before = self.snapshot()
        tasks.run_inference_task.apply(args=[self.job.id])
        self.assertEqual(self.changes(before), {})

    def test_time_limit_counts_failed_reason(self):
        before = self.snapshot()
        with mock.patch.object(
            services, "call_predict", side_effect=SoftTimeLimitExceeded()
        ):
            tasks.run_inference_task.apply(args=[self.job.id])
        self.assertEqual(
            self.changes(before), {"time_limit": 1, "queue_wait": 1, "end_to_end": 1}
        )

    def test_queue_unavailable_counts_failed_without_wait(self):
        # 큐에 못 넣은 요청: 접수로 치지 않고 FAILED queue, Worker가 시작하지 않아 대기 시간 없음
        before = self.snapshot()
        with mock.patch.object(
            tasks.run_inference_task,
            "delay",
            side_effect=OperationalError("Connection refused"),
        ):
            tasks.enqueue_inference(self.job)
        self.assertEqual(self.changes(before), {"queue": 1, "end_to_end": 1})

    def test_fail_reason_groups(self):
        # services · tasks의 오류 글 → 사유 5개, 목록에 없는 글은 other
        for message, reason in (
            ("queue unavailable", "queue"),
            ("FastAPI timeout x4", "ai"),
            ("FastAPI timeout x3, HTTP 500 x1", "ai"),
            ("time limit", "time_limit"),
            ("frame not found", "frame"),
            ("invalid response", "response"),
            ("unknown model_key", "response"),
            ("unexpected error", "other"),
        ):
            with self.subTest(message=message):
                self.assertEqual(metrics.fail_reason(message), reason)

    def test_pipeline_metrics_reports_queue_depth(self):
        client = mock.MagicMock()
        client.__enter__.return_value.llen.return_value = 3
        with mock.patch.object(metrics.Redis, "from_url", return_value=client):
            response = self.client.get("/pipeline-metrics")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"kimchi_redis_queue_depth 3.0", response.content)
        client.__enter__.return_value.llen.assert_called_once_with("celery")

    def test_pipeline_metrics_503_when_redis_down(self):
        client = mock.MagicMock()
        client.__enter__.return_value.llen.side_effect = RedisConnectionError("refused")
        with mock.patch.object(metrics.Redis, "from_url", return_value=client):
            response = self.client.get("/pipeline-metrics")
        self.assertEqual(response.status_code, 503)

    def test_exporter_needs_multiproc_dir(self):
        # PC 터미널에서 celery를 직접 켤 때(폴더 설정 없음)는 9101을 열지 않음
        env = {k: v for k, v in os.environ.items() if k != "PROMETHEUS_MULTIPROC_DIR"}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(
            metrics, "start_http_server"
        ) as start:
            metrics.start_worker_exporter()
        start.assert_not_called()

    def test_exporter_starts_on_9101_with_log(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        with mock.patch.dict(
            os.environ, {"PROMETHEUS_MULTIPROC_DIR": folder}
        ), mock.patch.object(metrics, "start_http_server") as start, self.assertLogs(
            "apps.inspections", "INFO"
        ) as logs:
            metrics.start_worker_exporter()
        start.assert_called_once()
        self.assertEqual(start.call_args.args[0], 9101)
        self.assertEqual([r.event for r in logs.records], ["metrics.exporter.started"])

    def test_worker_ready_starts_exporter(self):
        # config/celery.py: Worker가 준비되면(worker_ready) 지표 주소를 여는 함수를 부름
        with mock.patch.object(metrics, "start_worker_exporter") as start:
            expose_worker_metrics()
        start.assert_called_once()


def jpeg_bytes(size=(64, 48), image_format="JPEG"):
    """
    시험 사진 1장 (카메라 API 테스트)
    """
    buffer = BytesIO()
    Image.new("RGB", size, (120, 140, 90)).save(buffer, image_format)
    return buffer.getvalue()


@override_settings(CAMERA_KEY="test-camera-key")
class CameraAPITest(APITestCase):
    """
    카메라 API: 카메라 키 · 촬영 요청(GET capture-request) · 사진 받기(POST frames)
    시각은 timezone.now를 고정 (2026-12-10 10:16:05, 세션은 08:00:37 시작 → 회차는 매 분 00초)
    """

    capture_url = "/api/v1/camera/capture-request/"
    frames_url = "/api/v1/camera/frames/"

    @classmethod
    def setUpTestData(cls):
        cls.worker = User.objects.create_user(
            "worker1", password="kimchi-line-01", full_name="김작업"
        )
        cls.admin = User.objects.create_user(
            "admin1",
            password="kimchi-line-01",
            full_name="관리자",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        cls.camera = Device.objects.create(
            device_code="CAM-01",
            device_name="검사 카메라",
            device_role=DeviceRole.INSPECTION,
            device_type=DeviceType.USB,
            is_active=True,
        )

    def setUp(self):
        self.media = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.media)
        override = override_settings(
            MEDIA_ROOT=self.media, FRAME_DIR=self.media / "frames"
        )
        override.enable()
        self.addCleanup(override.disable)
        self.day_dir = self.media / "frames" / "2026" / "12" / "10"
        self.now = self.at(10, 16, 5)
        self.client.credentials(HTTP_X_CAMERA_KEY="test-camera-key")

    def at(self, hour, minute, second=0):
        return timezone.make_aware(datetime(2026, 12, 10, hour, minute, second))

    def start_session(self, interval_sec=60):
        return InspectionSession.objects.create(
            started_by=self.worker,
            started_at=self.at(8, 0, 37),
            interval_sec=interval_sec,
        )

    def call(self, method, url, now=None, **kwargs):
        with mock.patch("django.utils.timezone.now", return_value=now or self.now):
            return getattr(self.client, method)(url, **kwargs)

    def post_frame(self, data=None, name="capture.jpg", now=None):
        upload = SimpleUploadedFile(name, jpeg_bytes() if data is None else data)
        return self.call("post", self.frames_url, now=now, data={"file": upload})

    # ---------- 카메라 키 ----------

    def test_key_required(self):
        self.start_session()
        for key in (None, "wrong-key"):
            if key is None:
                self.client.credentials()
            else:
                self.client.credentials(HTTP_X_CAMERA_KEY=key)
            with self.subTest(key=key):
                self.assertEqual(self.call("get", self.capture_url).status_code, 403)
                self.assertEqual(self.post_frame().status_code, 403)
        self.assertFalse(self.day_dir.exists())

    def test_login_token_is_not_a_camera_key(self):
        # 사람 로그인(JWT)은 카메라 API에 쓰이지 않음: 관리자라도 키가 없으면 403
        self.client.credentials()
        self.client.force_authenticate(self.admin)
        self.assertEqual(self.call("get", self.capture_url).status_code, 403)

    @override_settings(CAMERA_KEY="")
    def test_empty_setting_refuses_all(self):
        # .env에 키가 없으면 빈 머리글도 통과하지 않음
        self.client.credentials(HTTP_X_CAMERA_KEY="")
        self.assertEqual(self.call("get", self.capture_url).status_code, 403)

    # ---------- 촬영 요청 ----------

    def test_no_capture_without_session_or_camera(self):
        self.assertEqual(self.call("get", self.capture_url).status_code, 204)
        self.start_session()
        Device.objects.filter(pk=self.camera.pk).update(is_active=False)
        self.assertEqual(self.call("get", self.capture_url).status_code, 204)

    def test_first_round_right_after_start(self):
        self.start_session()
        response = self.call("get", self.capture_url, now=self.at(8, 0, 40))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data,
            {"round_at": "2026-12-10T08:00:00+09:00", "interval_sec": 60},
        )

    def test_one_photo_per_round(self):
        # 사진을 받으면 그 회차는 204, Beat가 요청을 만든 뒤에도 204, 다음 회차에 다시 200
        self.start_session()
        self.assertEqual(self.post_frame(now=self.at(8, 0, 41)).status_code, 201)
        self.assertEqual(
            self.call("get", self.capture_url, now=self.at(8, 0, 42)).status_code, 204
        )
        services.create_inspection_job(now=self.at(8, 0, 45))
        (self.day_dir / "080041.jpg").unlink()
        self.assertEqual(
            self.call("get", self.capture_url, now=self.at(8, 0, 50)).status_code, 204
        )
        response = self.call("get", self.capture_url, now=self.at(8, 1, 1))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["round_at"], "2026-12-10T08:01:00+09:00")

    def test_old_photo_does_not_block_next_round(self):
        # 앞 회차 사진이 아직 요청이 안 됐어도(Beat가 멈춤) 이번 회차는 새로 찍음
        self.start_session()
        self.post_frame(now=self.at(8, 0, 41))
        response = self.call("get", self.capture_url, now=self.at(8, 1, 2))
        self.assertEqual(response.data["round_at"], "2026-12-10T08:01:00+09:00")

    def test_round_follows_session_interval(self):
        self.start_session(interval_sec=30)
        response = self.call("get", self.capture_url, now=self.at(8, 5, 45))
        self.assertEqual(
            response.data,
            {"round_at": "2026-12-10T08:05:30+09:00", "interval_sec": 30},
        )

    # ---------- 사진 받기 ----------

    def test_frame_saved_and_picked_by_beat(self):
        self.start_session()
        data = jpeg_bytes()
        with self.assertLogs("apps.inspections.services", "INFO") as logs:
            response = self.post_frame(data, name="../../other.jpg")
        self.assertEqual(response.status_code, 201)
        # 보낸 파일 이름은 쓰지 않고 Django가 받은 시각(한국 시간)으로 저장, .part는 남지 않음
        self.assertEqual(
            response.data,
            {
                "frame_ref": "frames/2026/12/10/101605.jpg",
                "bytes": len(data),
                "sha256": hashlib.sha256(data).hexdigest(),
            },
        )
        self.assertEqual([p.name for p in self.day_dir.iterdir()], ["101605.jpg"])
        self.assertEqual((self.day_dir / "101605.jpg").read_bytes(), data)
        self.assertEqual([r.event for r in logs.records], ["frame.saved"])
        self.assertEqual(
            logs.records[0].fields["frame_ref"], response.data["frame_ref"]
        )
        # 그 뒤는 지금 흐름: Beat 검사 접수가 이 사진으로 요청을 만듦
        job = services.create_inspection_job(now=self.at(10, 16, 10)).job
        self.assertEqual(job.frame_ref, response.data["frame_ref"])
        self.assertEqual(job.captured_at, self.now)

    def test_rejected_without_running_session(self):
        with self.assertLogs("apps.inspections.services", "WARNING") as logs:
            response = self.post_frame()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["detail"], "가동 중인 검사가 없습니다.")
        self.assertFalse(self.day_dir.exists())
        self.assertEqual(
            [(r.event, r.fields["status"]) for r in logs.records],
            [("frame.rejected", 409)],
        )

    @override_settings(CAMERA_MAX_BYTES=100)
    def test_rejected_when_too_large(self):
        self.start_session()
        with self.assertLogs("apps.inspections.services", "WARNING") as logs:
            response = self.post_frame()
        self.assertEqual(response.status_code, 413)
        self.assertFalse(self.day_dir.exists())
        self.assertEqual(logs.records[0].fields["status"], 413)

    def test_rejected_when_not_jpeg(self):
        self.start_session()
        for data in (jpeg_bytes(image_format="PNG"), b"not an image"):
            with self.subTest(data=data[:8]), self.assertLogs(
                "apps.inspections.services", "WARNING"
            ) as logs:
                response = self.post_frame(data)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.data["detail"], "JPEG 사진이 아닙니다.")
            self.assertEqual(logs.records[0].fields["status"], 400)
        self.assertFalse(self.day_dir.exists())

    def test_file_field_required(self):
        self.start_session()
        response = self.call("post", self.frames_url, data={})
        self.assertEqual(response.status_code, 400)
        self.assertIn("file", response.data)
        response = self.call("post", self.frames_url, data={"file": "x"}, format="json")
        self.assertEqual(response.status_code, 415)

    def test_frame_path_is_korea_time(self):
        utc = datetime(2026, 12, 9, 15, 30, 0, tzinfo=UTC)
        self.assertEqual(
            services.frame_path_at(utc).relative_to(self.media).as_posix(),
            "frames/2026/12/10/003000.jpg",
        )
