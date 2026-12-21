from datetime import date, timedelta

from apps.analytics.models import MartDaily
from apps.inspections import services
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone


class Command(BaseCommand):
    """
    PL-07 재판정 (12 문서 5.7): 판정 기준(settings DETECT_MIN_CONF · NG_CONF)을 바꾸고 RULE_VERSION을 올린 뒤
    지난 결과를 원천 응답으로 다시 판정. --rule은 RULE_VERSION과 같아야 실행 (다른 규칙으로 잘못 돌리지 않게)
    날짜마다 한 트랜잭션이라 한 날짜가 실패해도 다른 날짜는 남음. 마감한 날이 바뀌면 재검수 대기를 처리한 뒤 다시 마감
    예: python manage.py rejudge --from 2026-12-21 --to 2026-12-21 --rule R1.1 --dry-run
    """

    help = "재판정 (PL-07): 기간의 검사 결과를 원천 응답으로 지금 판정 규칙에 맞춰 다시 판정"

    def add_arguments(self, parser):
        parser.add_argument(
            "--from",
            dest="date_from",
            type=date.fromisoformat,
            required=True,
            metavar="YYYY-MM-DD",
            help="시작 날짜 (촬영 시각, 한국 시간)",
        )
        parser.add_argument(
            "--to",
            dest="date_to",
            type=date.fromisoformat,
            required=True,
            metavar="YYYY-MM-DD",
            help="끝 날짜 (그날 포함)",
        )
        parser.add_argument(
            "--rule",
            required=True,
            help="판정 규칙 버전 (설정 RULE_VERSION과 같아야 함)",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="바뀔 결과만 출력하고 저장하지 않음",
        )

    def handle(self, *args, date_from, date_to, rule, dry_run, **options):
        if rule != settings.RULE_VERSION:
            raise CommandError(
                f"--rule {rule}이 설정 RULE_VERSION {settings.RULE_VERSION}과 다릅니다. "
                "판정 기준을 바꾸고 RULE_VERSION을 올린 뒤 그 버전으로 실행하세요."
            )
        if date_from > date_to:
            raise CommandError("--from이 --to보다 늦습니다.")
        self.stdout.write(
            f"재판정 {date_from} ~ {date_to} · 규칙 {rule} "
            f"(DETECT_MIN_CONF {settings.DETECT_MIN_CONF} · NG_CONF {settings.NG_CONF})"
            + (" · dry-run: 저장하지 않음" if dry_run else "")
        )
        affected = []
        failed = []
        day = date_from
        while day <= date_to:
            try:
                result = services.rejudge_day(day, dry_run=dry_run)
            except Exception as error:  # 날짜 단위: 이 날짜는 되돌리고 다음 날짜로
                failed.append(day)
                self.stdout.write(
                    self.style.ERROR(f"{day}: 실패, 이 날짜는 그대로 둠 ({error})")
                )
            else:
                self.write_day(result)
                if result.changes:
                    affected.append(result)
            day += timedelta(days=1)
        self.write_summary(affected, dry_run)
        if failed:
            raise CommandError(
                f"실패한 날짜 {len(failed)}개: {', '.join(map(str, failed))}"
            )

    def write_day(self, result):
        if not result.total:
            self.stdout.write(f"{result.day}: 결과 없음")
            return
        self.stdout.write(
            f"{result.day}: 결과 {result.total}건 · 고침 {result.updated} · "
            f"판정 바뀜 {result.decision_changes} · 검출 다시 만듦 {result.redetected} · "
            f"원천 없음 {len(result.skipped)} · 판정불가 경보 열림 {result.opened} · "
            f"해소 {result.resolved} · 재검수 대기 {result.review_waiting}"
        )
        for change in result.changes:
            line = f"  요청 #{change.job_id} {timezone.localtime(change.captured_at):%H:%M:%S} "
            if change.decision_changed:
                line += f"{change.before} → {change.after}"
            else:
                line += f"판정 그대로 {change.after}"
            if change.detections_changed:
                line += (
                    f" · 검출 {change.detections_before} → {change.detections_after}"
                )
            line += f" ({', '.join(change.reasons) or '근거 없음'})"
            self.stdout.write(line)
        for job_id in result.skipped:
            self.stdout.write(f"  요청 #{job_id}: 성공 원천이 없거나 깨져 건너뜀")

    def write_summary(self, affected, dry_run):
        if not affected:
            self.stdout.write("판정 · 검출이 바뀐 결과 없음")
            return
        days = [result.day for result in affected]
        closed = set(
            MartDaily.objects.filter(stat_date__in=days).values_list(
                "stat_date", flat=True
            )
        )
        self.stdout.write(f"영향받은 날짜: {', '.join(map(str, days))}")
        for result in affected:
            if result.day in closed:
                self.stdout.write(
                    f"  {result.day}: 마감한 날 → 재검수 대기 {result.review_waiting}건을 처리한 뒤 다시 마감"
                )
        if dry_run:
            self.stdout.write(
                "dry-run이라 저장하지 않았습니다. 저장하려면 --dry-run 없이 다시 실행"
            )
