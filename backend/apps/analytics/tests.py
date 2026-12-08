from datetime import date

from apps.accounts.models import User, UserRole
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from .models import MartDaily, MartDefectDaily, MartSnapshot


class MartConstraintTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        admin = User.objects.create_user(
            "admin1",
            password="pass1234!",
            full_name="관리자",
            role=UserRole.ADMIN,
            is_staff=True,
        )
        cls.stat_date = date(2026, 12, 6)
        cls.snapshot = MartSnapshot.objects.create(
            executed_by=admin, target_date=cls.stat_date, source_count=482
        )
        cls.daily = MartDaily.objects.create(
            snapshot=cls.snapshot,
            stat_date=cls.stat_date,
            total_count=482,
            ok_count=467,
            ng_count=9,
            unknown_count=6,
            final_ok_count=471,
            final_ng_count=11,
            failed_job_count=3,
            gap_minutes=15,
        )
        cls.defect = MartDefectDaily.objects.create(
            snapshot=cls.snapshot,
            stat_date=cls.stat_date,
            class_id=1,
            class_name="plastic_stone_metal",
            detect_count=6,
            event_count=5,
        )

    def test_negative_source_count_rejected(self):
        # CK-15
        with self.assertRaises(IntegrityError), transaction.atomic():
            MartSnapshot.objects.filter(pk=self.snapshot.pk).update(source_count=-1)

    def test_ai_total_mismatch_rejected(self):
        # CK-16
        with self.assertRaises(IntegrityError), transaction.atomic():
            MartDaily.objects.filter(pk=self.daily.pk).update(ok_count=466)

    def test_final_total_mismatch_rejected(self):
        # CK-16 (재검수 대기가 남은 채 마감)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MartDaily.objects.filter(pk=self.daily.pk).update(final_ok_count=465)

    def test_negative_gap_minutes_rejected(self):
        # CK-16
        with self.assertRaises(IntegrityError), transaction.atomic():
            MartDaily.objects.filter(pk=self.daily.pk).update(gap_minutes=-1)

    def test_same_stat_date_rejected(self):
        # UK (stat_date)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MartDaily.objects.create(
                snapshot=self.snapshot,
                stat_date=self.stat_date,
                total_count=0,
                ok_count=0,
                ng_count=0,
                unknown_count=0,
                final_ok_count=0,
                final_ng_count=0,
                failed_job_count=0,
                gap_minutes=0,
            )

    def test_same_date_class_rejected(self):
        # CK-22 UNIQUE
        with self.assertRaises(IntegrityError), transaction.atomic():
            MartDefectDaily.objects.create(
                snapshot=self.snapshot,
                stat_date=self.stat_date,
                class_id=1,
                class_name="plastic_stone_metal",
                detect_count=1,
                event_count=1,
            )

    def test_class_id_over_six_rejected(self):
        # CK-22
        with self.assertRaises(IntegrityError), transaction.atomic():
            MartDefectDaily.objects.filter(pk=self.defect.pk).update(class_id=7)

    def test_event_count_over_detect_count_rejected(self):
        # CK-22
        with self.assertRaises(IntegrityError), transaction.atomic():
            MartDefectDaily.objects.filter(pk=self.defect.pk).update(event_count=7)

    def test_snapshot_with_stats_protected(self):
        # PROTECT
        with self.assertRaises(ProtectedError):
            self.snapshot.delete()
