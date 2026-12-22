from django.conf import settings
from django.core import checks

# 이보다 짧으면 AI 응답이 늦을 때(재시도까지 최악 약 27초) 다음 회차와 겹칠 수 있음
RECOMMENDED_MIN_INTERVAL_SEC = 30


@checks.register()
def check_inspection_interval(app_configs, **kwargs):
    """
    검사 간격(INSPECTION_INTERVAL_SEC) 확인: runserver · simulate_line · check가 시작할 때 돎
    0 이하는 오류(켜지 않음), 30초 미만은 주의 한 줄만 내고 그대로 켬
    """
    interval = settings.INSPECTION_INTERVAL_SEC
    if interval <= 0:
        return [
            checks.Error(
                f"INSPECTION_INTERVAL_SEC는 1 이상이어야 합니다 (지금 {interval}).",
                hint=".env 값을 고치고 다시 켜세요.",
                id="inspections.E001",
            )
        ]
    if interval < RECOMMENDED_MIN_INTERVAL_SEC:
        return [
            checks.Warning(
                f"INSPECTION_INTERVAL_SEC {interval}초는 권장 "
                f"{RECOMMENDED_MIN_INTERVAL_SEC}초보다 짧습니다.",
                hint="AI 응답이 늦으면 다음 회차와 겹칠 수 있습니다.",
                id="inspections.W001",
            )
        ]
    return []
