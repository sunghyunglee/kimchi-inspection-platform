"""
마감 · 일별 통계 API의 입력 · 응답 모양: 마감 조건 확인(API-10), 일일 마감(API-11), 일별 통계(API-12),
라즈베리파이 신호등이 읽는 확인 값
"""

from datetime import timedelta

from apps.devices.models import Device
from apps.inspections.models import InspectionJob, InspectionSession
from apps.inspections.services import percent
from django.utils import timezone
from rest_framework import serializers

from . import services
from .models import MartDaily, MartSnapshot

# ---------- 입력 ----------


class CloseSerializer(serializers.Serializer):
    """
    일일 마감 날짜 (POST 본문 {"date": "YYYY-MM-DD"}, 한국시간). 미래 날짜는 400
    """

    date = serializers.DateField()

    def validate_date(self, value):
        if value > timezone.localdate():
            raise serializers.ValidationError("미래 날짜는 마감할 수 없습니다.")
        return value


class CloseCheckQuerySerializer(CloseSerializer):
    """
    마감 조건 확인 날짜 (?date=YYYY-MM-DD). 없으면 오늘 (한국시간)
    """

    date = serializers.DateField(required=False)


class DailyQuerySerializer(serializers.Serializer):
    """
    일별 통계 기간 (?from=&to=). to가 없으면 오늘, from이 없으면 to까지 7일, 최대 31일
    """

    to = serializers.DateField(required=False)

    def get_fields(self):
        fields = super().get_fields()
        # from은 파이썬 예약어라 클래스 안에 바로 쓸 수 없어 여기서 추가
        fields["from"] = serializers.DateField(required=False)
        return fields

    def validate(self, attrs):
        date_to = attrs.get("to") or timezone.localdate()
        date_from = attrs.get("from") or date_to - timedelta(
            days=services.DAILY_DEFAULT_DAYS - 1
        )
        if date_from > date_to:
            raise serializers.ValidationError("시작일이 종료일보다 늦습니다.")
        if (date_to - date_from).days + 1 > services.DAILY_MAX_DAYS:
            raise serializers.ValidationError(
                f"기간은 {services.DAILY_MAX_DAYS}일까지 볼 수 있습니다."
            )
        return {"date_from": date_from, "date_to": date_to}


# ---------- API-10 마감 조건 확인 ----------


class CloseCheckItemSerializer(serializers.Serializer):
    """
    마감 조건 1개: key = session(가동 세션) · alerts(열린 경보) · reviews(재검수 대기), count = 남은 건수
    """

    key = serializers.CharField()
    ok = serializers.BooleanField()
    count = serializers.IntegerField()


class EndReportSerializer(serializers.ModelSerializer):
    """
    종료 보고 (SCR-05-E10, G12): 그날 끝난 세션의 종료자 · 종료 시각 · 특이사항
    """

    session_id = serializers.IntegerField(source="id", read_only=True)
    ended_by_name = serializers.CharField(source="ended_by.full_name", read_only=True)

    class Meta:
        model = InspectionSession
        fields = ["session_id", "ended_by_name", "ended_at", "end_note"]
        read_only_fields = fields


class LastCloseSerializer(serializers.ModelSerializer):
    """
    그날 마지막 마감 (없으면 null)
    """

    snapshot_id = serializers.IntegerField(source="id", read_only=True)
    executed_by_name = serializers.CharField(
        source="executed_by.full_name", read_only=True
    )

    class Meta:
        model = MartSnapshot
        fields = ["snapshot_id", "generated_at", "executed_by_name"]
        read_only_fields = fields


class CloseCheckSerializer(serializers.Serializer):
    """
    API-10 응답: 조건 3개가 모두 맞으면 can_close = true
    """

    date = serializers.DateField()
    can_close = serializers.BooleanField()
    checks = CloseCheckItemSerializer(many=True)
    end_reports = EndReportSerializer(many=True)
    last_close = LastCloseSerializer(allow_null=True)


# ---------- API-11 일일 마감 · API-12 일별 통계 ----------


class MartSnapshotSerializer(serializers.ModelSerializer):
    """
    집계 실행 이력 1줄 (마감할 때마다 1줄, source_count = 그날 결과 수)
    """

    executed_by_name = serializers.CharField(
        source="executed_by.full_name", read_only=True
    )

    class Meta:
        model = MartSnapshot
        fields = [
            "id",
            "target_date",
            "source_count",
            "executed_by_name",
            "generated_at",
        ]
        read_only_fields = fields


class MartDailySerializer(serializers.ModelSerializer):
    """
    일별 검사 통계 1줄 + 불량률 (AI 기준 KPI-05 · 최종 기준 KPI-14, 분모가 0이면 null)
    snapshot_id = 이 줄을 마지막으로 바꾼 집계 실행
    """

    snapshot_id = serializers.IntegerField(read_only=True)
    defect_rate = serializers.SerializerMethodField()
    final_defect_rate = serializers.SerializerMethodField()

    class Meta:
        model = MartDaily
        fields = [
            "stat_date",
            "snapshot_id",
            "total_count",
            "ok_count",
            "ng_count",
            "unknown_count",
            "final_ok_count",
            "final_ng_count",
            "failed_job_count",
            "gap_minutes",
            "avg_ai_ms",
            "defect_rate",
            "final_defect_rate",
            "updated_at",
        ]
        read_only_fields = fields

    def get_defect_rate(self, obj):
        return percent(obj.ng_count, obj.ok_count + obj.ng_count)

    def get_final_defect_rate(self, obj):
        return percent(obj.final_ng_count, obj.final_ok_count + obj.final_ng_count)


class MartDefectSerializer(serializers.Serializer):
    """
    이물 종류별 검출 (KPI-11, 마감 응답은 그날, 일별 통계는 기간 합계)
    """

    class_id = serializers.IntegerField()
    class_name = serializers.CharField()
    detect_count = serializers.IntegerField()
    event_count = serializers.IntegerField()


class CloseResultSerializer(serializers.Serializer):
    """
    API-11 응답: 이번 집계 실행, 그날 mart_daily 1줄, 그날 mart_defect_daily 줄 (종류 순)
    """

    snapshot = MartSnapshotSerializer()
    daily = MartDailySerializer()
    defects = MartDefectSerializer(many=True)


class DailyStatsSerializer(serializers.Serializer):
    """
    API-12 응답: 기간, 날짜 순 mart_daily 줄, 기간 합계 이물 종류별 검출
    """

    to = serializers.DateField()
    days = MartDailySerializer(many=True)
    defects = MartDefectSerializer(many=True)

    def get_fields(self):
        fields = super().get_fields()
        # from은 파이썬 예약어라 여기서 추가 (응답에서 to 앞에 둠)
        return {"from": serializers.DateField(), **fields}


# ---------- 신호등 확인 값 (라즈베리파이) ----------


class SignalQuerySerializer(serializers.Serializer):
    """
    신호등 입력: job = Pi가 붙잡은 검사 요청 번호 (켜짐 6 · 7번이 같은 요청 한 건을 따라감). 없으면 가장 최근 요청
    """

    job = serializers.IntegerField(required=False, min_value=1)


class SignalMonitorSerializer(serializers.ModelSerializer):
    """
    감시 카메라: 최종 수신 시각만 (켜짐 확인 2번)
    """

    class Meta:
        model = Device
        fields = ["last_seen_at"]


class SignalSessionSerializer(serializers.ModelSerializer):
    """
    가장 최근 세션: 상태 · 시작 · 종료 · 검사 간격 (켜짐 3번, 꺼짐 1 · 2번)
    """

    class Meta:
        model = InspectionSession
        fields = ["status", "started_at", "ended_at", "interval_sec"]


class SignalJobSerializer(serializers.ModelSerializer):
    """
    가장 최근 검사 요청: 상태와 시각만 (켜짐 5 · 6 · 7번). 오류 문구 · 사진 경로는 Pi 화면에 내보내지 않음
    """

    class Meta:
        model = InspectionJob
        fields = [
            "id",
            "status",
            "captured_at",
            "created_at",
            "started_at",
            "finished_at",
        ]


class SignalStatusSerializer(serializers.Serializer):
    """
    신호등 확인 값 응답: 서버 시각, 감시 카메라, 최근 세션, 오늘 최신 사진 시각, 최근 검사 요청,
    열린 경보 수 · 오늘 재검수 대기 수. 없는 것은 null
    """

    now = serializers.DateTimeField()
    monitor = SignalMonitorSerializer(allow_null=True)
    session = SignalSessionSerializer(allow_null=True)
    frame_at = serializers.DateTimeField(allow_null=True)
    job = SignalJobSerializer(allow_null=True)
    open_alerts = serializers.IntegerField()
    pending_reviews = serializers.IntegerField()
