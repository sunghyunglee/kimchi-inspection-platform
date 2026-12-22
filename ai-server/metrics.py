"""
AI 서버 지표 (Prometheus, 참고 자료 12-5 STEP 5) → Prometheus job ai-server (ai-server:8001/metrics)
- M05 kimchi_stage_duration_seconds{stage}: ai_pipeline = 사진 읽기 · 추론 · 흐림 판단 (응답 elapsed_ms와 같은 구간),
  ai_delay = 시험 스위치 AI_TEST_DELAY_MS로 일부러 기다린 시간 (꺼져 있으면 0). Worker의 queue_wait · end_to_end와 같은 이름
- M07 kimchi_ai_predict_total{result}: /predict/image 결과 건수. 성공은 success, 오류는 오류 본문의 error 코드 그대로
  Django는 오류가 나면 다시 부르므로(최대 3번 더), 요청이 끝내 성공해도 여기에는 오류가 남음 → AI 오류율은 이 값으로 봄
uvicorn 프로세스 1개라 기본 모음(REGISTRY)을 /metrics(main.py)에서 그대로 보여 줌 (Worker처럼 합칠 일 없음)
"""

from prometheus_client import Counter, Histogram

# M05 구간 시간(초). 칸 나누기(buckets)는 Worker 쪽(backend/apps/inspections/metrics.py)과 같음
STAGE_SECONDS = Histogram(
    "kimchi_stage_duration_seconds",
    "검사 구간별 걸린 시간 (초)",
    ["stage"],
    buckets=(0.005, 0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60, 120, 300, 600),
)

# M07 AI 추론 요청 결과
PREDICT_RESULTS = Counter(
    "kimchi_ai_predict_total",
    "AI 추론 요청 결과 건수 (success 또는 오류 코드)",
    ["result"],
)

STAGES = ("ai_pipeline", "ai_delay")
# 결과 7가지: 성공 + 오류 본문 코드 6개 (설계 12 문서 10.1의 오류 코드 + 시험 스위치 test_error)
RESULTS = (
    "success",
    "test_error",  # 시험 스위치 AI_TEST_ERROR_RATE (503)
    "inference_error",  # 추론 중 예외 (500)
    "invalid_image",  # 사진을 못 읽음 (400)
    "image_too_large",  # 20MB 넘음 (400)
    "invalid_request",  # 폼 칸 빠짐 (422, main.py)
    "model_not_loaded",  # 모델 없음 (503)
)

# 아직 한 건도 없어도 0으로 보이게 미리 만듦 (Grafana 그래프가 비지 않게)
for stage in STAGES:
    STAGE_SECONDS.labels(stage)
for result in RESULTS:
    PREDICT_RESULTS.labels(result)


def record_stage(stage, seconds):
    """
    M05: 구간 1건 (ai_pipeline · ai_delay)
    """
    STAGE_SECONDS.labels(stage).observe(seconds)


def record_result(result):
    """
    M07: /predict/image 결과 1건 (RESULTS 중 하나)
    """
    PREDICT_RESULTS.labels(result).inc()
