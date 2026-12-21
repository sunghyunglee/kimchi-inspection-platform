"""
일별 통계(Data Mart) 테이블 3개: 집계 실행 이력, 일별 검사 통계, 이물 종류별 일별 통계
지금은 테이블만 있고, 집계를 실행하는 코드는 마감 집계 단계(PL-06)에서 만듦
"""

from django.conf import settings
from django.db import models


class MartSnapshot(models.Model):
    """
    집계 실행 이력
    """

    executed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="executed_snapshots",
        verbose_name="집계실행자",
    )
    target_date = models.DateField("대상일자")
    source_count = models.IntegerField("원본건수")
    output_dir = models.CharField("출력경로", max_length=255, blank=True, default="")
    generated_at = models.DateTimeField("실행일시", auto_now_add=True)

    class Meta:
        db_table = "mart_snapshot"
        verbose_name = "집계 실행 이력"
        verbose_name_plural = "집계 실행 이력"
        constraints = [
            # CK-15
            models.CheckConstraint(
                condition=models.Q(source_count__gte=0),
                name="ck_mart_snapshot_source_count",
            ),
        ]

    def __str__(self):
        return f"{self.target_date} 집계 {self.pk}"


class MartDaily(models.Model):
    """
    일별 검사 통계
    """

    snapshot = models.ForeignKey(
        MartSnapshot,
        on_delete=models.PROTECT,
        related_name="daily_stats",
        verbose_name="집계실행",
    )
    stat_date = models.DateField("통계일자", unique=True)
    total_count = models.IntegerField("전체검사수")
    ok_count = models.IntegerField("정상수")
    ng_count = models.IntegerField("불량수")
    unknown_count = models.IntegerField("판정불가수")
    final_ok_count = models.IntegerField("최종정상수")
    final_ng_count = models.IntegerField("최종불량수")
    failed_job_count = models.IntegerField("실패요청수")
    gap_minutes = models.IntegerField("검사공백(분)")
    avg_ai_ms = models.FloatField("평균AI응답(ms)", null=True, blank=True)
    updated_at = models.DateTimeField("수정일시", auto_now=True)

    class Meta:
        db_table = "mart_daily"
        verbose_name = "일별 검사 통계"
        verbose_name_plural = "일별 검사 통계"
        constraints = [
            # CK-16
            models.CheckConstraint(
                condition=models.Q(
                    total_count__gte=0,
                    ok_count__gte=0,
                    ng_count__gte=0,
                    unknown_count__gte=0,
                    final_ok_count__gte=0,
                    final_ng_count__gte=0,
                    failed_job_count__gte=0,
                    gap_minutes__gte=0,
                )
                & models.Q(
                    total_count=models.F("ok_count")
                    + models.F("ng_count")
                    + models.F("unknown_count")
                )
                & models.Q(
                    total_count=models.F("final_ok_count") + models.F("final_ng_count")
                ),
                name="ck_mart_daily_counts",
            ),
        ]

    def __str__(self):
        return str(self.stat_date)


class MartDefectDaily(models.Model):
    """
    이물 종류별 일별 통계
    """

    snapshot = models.ForeignKey(
        MartSnapshot,
        on_delete=models.PROTECT,
        related_name="defect_stats",
        verbose_name="집계실행",
    )
    stat_date = models.DateField("통계일자")
    class_id = models.IntegerField("클래스ID")
    class_name = models.CharField("이물종류", max_length=50)
    detect_count = models.IntegerField("검출수")
    event_count = models.IntegerField("검출결과수")
    updated_at = models.DateTimeField("수정일시", auto_now=True)

    class Meta:
        db_table = "mart_defect_daily"
        verbose_name = "이물 종류별 일별 통계"
        verbose_name_plural = "이물 종류별 일별 통계"
        constraints = [
            # CK-22
            models.UniqueConstraint(
                fields=["stat_date", "class_id"],
                name="uq_mart_defect_daily_date_class",
            ),
            # CK-22
            models.CheckConstraint(
                condition=models.Q(class_id__range=(0, 6))
                & models.Q(detect_count__gte=1)
                & models.Q(
                    event_count__gte=1, event_count__lte=models.F("detect_count")
                ),
                name="ck_mart_defect_daily_counts",
            ),
        ]

    def __str__(self):
        return f"{self.stat_date}-{self.class_name}"
