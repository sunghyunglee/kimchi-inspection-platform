# 07. API 연결 명세서

| 항목 | 내용 |
|---|---|
| 용도 | 화면이 어느 API를 언제(처음 · 10초 · 버튼 · 줄 선택) 부르고 응답의 어느 칸을 쓰는지 본다 |
| 시스템 | 김치 배추 검사 플랫폼 (kimchi-inspection-platform) |
| 기준 | 구현 코드 main `b902256` · 설계 기준선 v1.9 |
| 작성자 | Sung Hyung Lee |
| 작성일 | 2026-12-15 |

| 구분 | ID | 이름 |
|---|---|---|
| 화면 | SCR-02 | 작업자 메인 (실시간) |
| 화면 | SCR-03-1 | 검사 이력 |
| 화면 | SCR-03-2 | 판정 정정 |
| 화면 | SCR-03-3 | 검사 실패 상세 |
| 화면 | SCR-04 | 재검수 |
| 화면 | SCR-05 | 관리자 대시보드 |
| 화면 | SCR-06 | 카메라 관리 |
| API | API-03 | POST /api/v1/sessions/start/ |
| API | API-04 | POST /api/v1/sessions/stop/ |
| API | API-05 | GET /api/v1/inspection/live/ |
| API | API-06 | GET /api/v1/inspections/ |
| API | API-07 | POST /api/v1/reviews/ |
| API | API-08 | POST /api/v1/inspections/{id}/corrections/ |
| API | API-09 | POST /api/v1/alerts/{id}/resolve/ |
| API | API-10 | GET /api/v1/statistics/close-check/ |
| API | API-11 | POST /api/v1/statistics/close/ |
| API | API-12 | GET /api/v1/statistics/daily/ |
| API | API-13 | GET /api/v1/devices/ |
| API | API-14 | POST /api/v1/devices/ |
| API | API-15 | PATCH /api/v1/devices/{id}/ |
| API | API-16 | GET /api/v1/devices/{id}/alerts/ |
| API | API-17 | POST /api/v1/accounts/token/refresh/ |
| API | API-18 | GET /api/v1/accounts/me/ |
| API | API-19 | GET /api/v1/reviews/ |
| API | API-20 | GET /api/v1/corrections/ |
| API | WS-01 | WebSocket /ws/inspection/ |

| 항목 | 내용 |
|---|---|
| 원본 | 화면 JS의 `apiFetch` · `loadJson` 주소 (api개발 01과 같은 빌더 데이터로 API ID를 찾음) |
| 부르는 때 | 처음 (화면 열 때) · 10초 갱신 · 화면이 다시 보일 때 · 버튼 · 입력 · 줄 선택 |
| 요청 · 응답 | 칸 정의는 api개발 02 같은 API ID. 3장은 화면 JS가 실제로 읽는 칸 |

## 1. 화면 × API

| 화면 ID | 화면 요소 ID | 동작 ID | API ID | Method | URL | 부르는 때 | JS 함수 |
|---|---|---|---|---|---|---|---|
| SCR-02 | - | SCR-02-B01 | API-18 | GET | `/api/v1/accounts/me/` | 처음 (화면 열 때) | `loadCurrentUser` |
| SCR-02 | - | SCR-02-B01 | API-05 | GET | `/api/v1/inspection/live/` | 처음 (화면 열 때) | `fetchLive` |
| SCR-02 | - | SCR-02-B01 | API-06 | GET | `/api/v1/inspections/{id}/` | 처음 (화면 열 때) | `loadDetail` |
| SCR-02 | SCR-02-E05 | SCR-02-B02 | API-03 | POST | `/api/v1/sessions/start/` | 버튼 · 입력 (click) | `startSession` |
| SCR-02 | SCR-02-E05 | SCR-02-B03 | API-04 | POST | `/api/v1/sessions/stop/` | 버튼 · 입력 (click) | `stopSession` |
| SCR-02 | SCR-02-E08 | SCR-02-B05 | API-06 | GET | `/api/v1/inspections/{id}/` | 줄 선택 · 줄 안 버튼 | `loadDetail` |
| SCR-02 | SCR-02-E07 | SCR-02-B06 | API-06 | GET | `/api/v1/inspections/{id}/` | 버튼 · 입력 (click) | `loadDetail` |
| SCR-02 | - | SCR-02-B10 | API-05 | GET | `/api/v1/inspection/live/` | 10초 갱신 | `fetchLive` |
| SCR-02 | - | SCR-02-B10 | API-06 | GET | `/api/v1/inspections/{id}/` | 10초 갱신 | `loadDetail` |
| SCR-03-1 | - | SCR-03-1-B01 | API-18 | GET | `/api/v1/accounts/me/` | 처음 (화면 열 때) | `loadCurrentUser` |
| SCR-03-1 | - | SCR-03-1-B01 | API-06 | GET | `/api/v1/inspections/{id}/` | 처음 (화면 열 때) | `openDetail` |
| SCR-03-1 | SCR-03-1-E03 | SCR-03-1-B03 | API-06 | GET | `/api/v1/inspections/{id}/` | 줄 선택 · 줄 안 버튼 | `openDetail` |
| SCR-03-1 | SCR-03-1-X01 | SCR-03-1-B05 | API-06 | GET | `/api/v1/inspections/{id}/` | 버튼 · 입력 (click) | `openDetail` |
| SCR-03-2 | SCR-03-2-E02 | SCR-03-2-B02 | API-08 | POST | `/api/v1/inspections/{id}/corrections/` | 버튼 · 입력 (submit) | `submitCorrection` |
| SCR-03-2 | SCR-03-2-E02 | SCR-03-2-B02 | API-06 | GET | `/api/v1/inspections/{id}/` | 버튼 · 입력 (submit) | `openDetail` |
| SCR-03-1 | SCR-03-1-E03 | SCR-03-1-B08 | API-06 | GET | `/api/v1/inspections/` | 줄 선택 · 줄 안 버튼 | `fetchAndRenderHistory` |
| SCR-04 | - | SCR-04-B01 | API-18 | GET | `/api/v1/accounts/me/` | 처음 (화면 열 때) | `loadCurrentUser` |
| SCR-04 | - | SCR-04-B01 | API-05 | GET | `/api/v1/inspection/live/` | 처음 (화면 열 때) | `loadLive` |
| SCR-04 | - | SCR-04-B01 | API-06 | GET | `/api/v1/inspections/` | 처음 (화면 열 때) | `fetchQueue` |
| SCR-04 | - | SCR-04-B01 | API-19 | GET | `/api/v1/reviews/` | 처음 (화면 열 때) | `loadToday` |
| SCR-04 | CMN-E08 | SCR-04-B03 | API-05 | GET | `/api/v1/inspection/live/` | 버튼 · 입력 (click) | `loadLive` |
| SCR-04 | CMN-E08 | SCR-04-B03 | API-06 | GET | `/api/v1/inspections/` | 버튼 · 입력 (click) | `fetchQueue` |
| SCR-04 | SCR-04-E02 | SCR-04-B04 | API-06 | GET | `/api/v1/inspections/{id}/` | 줄 선택 · 줄 안 버튼 | `openResult` |
| SCR-04 | SCR-04-E03 | SCR-04-B07 | API-06 | GET | `/api/v1/inspections/{id}/` | 버튼 · 입력 (click) | `openResult` |
| SCR-04 | SCR-04-E05 | SCR-04-B10 | API-07 | POST | `/api/v1/reviews/` | 버튼 · 입력 (submit) | `submitReview` |
| SCR-04 | SCR-04-E05 | SCR-04-B10 | API-05 | GET | `/api/v1/inspection/live/` | 버튼 · 입력 (submit) | `loadLive` |
| SCR-04 | SCR-04-E05 | SCR-04-B10 | API-06 | GET | `/api/v1/inspections/` | 버튼 · 입력 (submit) | `fetchQueue` |
| SCR-04 | SCR-04-E02 | SCR-04-B12 | API-06 | GET | `/api/v1/inspections/` | 줄 선택 · 줄 안 버튼 | `fetchQueue` |
| SCR-04 | SCR-04-E08 | SCR-04-B13 | API-19 | GET | `/api/v1/reviews/` | 줄 선택 · 줄 안 버튼 | `loadToday` |
| SCR-05 | - | SCR-05-B01 | API-18 | GET | `/api/v1/accounts/me/` | 처음 (화면 열 때) | `loadCurrentUser` |
| SCR-05 | - | SCR-05-B01 | API-05 | GET | `/api/v1/inspection/live/` | 처음 (화면 열 때) | `refreshAll` |
| SCR-05 | - | SCR-05-B01 | API-19 | GET | `/api/v1/reviews/` | 처음 (화면 열 때) | `refreshAll` |
| SCR-05 | - | SCR-05-B01 | API-20 | GET | `/api/v1/corrections/` | 처음 (화면 열 때) | `refreshAll` |
| SCR-05 | - | SCR-05-B01 | API-06 | GET | `/api/v1/inspections/` | 처음 (화면 열 때) | `refreshAll` |
| SCR-05 | SCR-05-E04 | SCR-05-B04 | API-09 | POST | `/api/v1/alerts/{id}/resolve/` | 줄 안 버튼 (submit) | `onResolveSubmit` |
| SCR-05 | SCR-05-E07 | SCR-05-B07 | API-06 | GET | `/api/v1/inspections/{id}/` | 줄 선택 · 줄 안 버튼 | `openFailure` |
| SCR-05 | - | SCR-05-B09 | API-05 | GET | `/api/v1/inspection/live/` | 10초 갱신 | `refreshAll` |
| SCR-05 | - | SCR-05-B09 | API-19 | GET | `/api/v1/reviews/` | 10초 갱신 | `refreshAll` |
| SCR-05 | - | SCR-05-B09 | API-20 | GET | `/api/v1/corrections/` | 10초 갱신 | `refreshAll` |
| SCR-05 | - | SCR-05-B09 | API-06 | GET | `/api/v1/inspections/` | 10초 갱신 | `refreshAll` |
| SCR-06 | - | SCR-06-B01 | API-18 | GET | `/api/v1/accounts/me/` | 처음 (화면 열 때) | `loadCurrentUser` |
| SCR-06 | - | SCR-06-B01 | API-13 | GET | `/api/v1/devices/` | 처음 (화면 열 때) | `loadDevices` |
| SCR-06 | - | SCR-06-B01 | API-05 | GET | `/api/v1/inspection/live/` | 처음 (화면 열 때) | `loadModel` |
| SCR-06 | - | SCR-06-B01 | API-16 | GET | `/api/v1/devices/{id}/alerts/` | 처음 (화면 열 때) | `fetchDeviceAlerts` |
| SCR-06 | SCR-06-E07 | SCR-06-B03 | API-14 | POST | `/api/v1/devices/` | 버튼 · 입력 (submit) | `registerDevice` |
| SCR-06 | SCR-06-E02 | SCR-06-B04 | API-15 | PATCH | `/api/v1/devices/{id}/` | 줄 선택 · 줄 안 버튼 | `setActive` |

## 2. 아직 부르지 않는 API (화면 자리만 · 다음 단계)

| 화면 ID | 화면 요소 ID | API ID | Method | URL | 지금 | 맞출 단계 |
|---|---|---|---|---|---|---|
| SCR-05 | SCR-05-E09 | API-10 | GET | `/api/v1/statistics/close-check/` | 마감 조건은 API-05 값으로 확인만 (03 7장) | 마감 집계 단계 |
| SCR-05 | SCR-05-E10 | API-11 | POST | `/api/v1/statistics/close/` | [마감] 늘 꺼짐 | 마감 집계 단계 (PL-06) |
| SCR-05 | SCR-05-E08 | API-12 | GET | `/api/v1/statistics/daily/` | 일별 통계 자리 글자만 | 마감 집계 단계 (PL-06) |
| SCR-02 | SCR-02-E08 | WS-01 | WebSocket | `/ws/inspection/` | API-05를 10초마다 다시 부름 | WebSocket 단계 (PL-04) |
| SCR-05 | SCR-05-E02 | WS-01 | WebSocket | `/ws/inspection/` | API-05를 10초마다 다시 부름 | WebSocket 단계 (PL-04) |

| 공통 | 내용 |
|---|---|
| API-17 | 모든 API 요청이 401이면 `apiFetch`가 `POST /api/v1/accounts/token/refresh/`로 1번 재발급 (인증개발 05) |
| API-18 | 모든 화면이 열 때 `loadCurrentUser`가 `GET /api/v1/accounts/me/` (이름표 · 역할 메뉴) |

## 3. 화면이 읽는 응답 칸

칸 이름은 api개발 02 응답 표 그대로. 「안 읽는 칸」은 응답에는 있고 그 화면 JS가 읽지 않는 칸.

| 화면 ID | API ID | Method | URL | 읽는 칸 | 안 읽는 칸 |
|---|---|---|---|---|---|
| SCR-02 | API-03 | POST | `/api/v1/sessions/start/` | `id`, `status`, `interval_sec`, `started_by_name`, `started_at` | `started_by`, `ended_by`, `ended_by_name`, `ended_at`, `end_note` |
| SCR-02 | API-04 | POST | `/api/v1/sessions/stop/` | `id`, `status`, `interval_sec`, `started_by_name`, `started_at` | `started_by`, `ended_by`, `ended_by_name`, `ended_at`, `end_note` |
| SCR-02 | API-05 | GET | `/api/v1/inspection/live/` | `session`, `cameras[]`, `cameras[].id`, `cameras[].device_code`, `cameras[].device_role`, `cameras[].last_seen_at`, `cameras[].motion_started_at`, `line_flowing`, `model_key`, `rule_version`, `recent[]`, `open_alerts[]`, `resolved_alerts_today[]`, `kpi`, `kpi.date`, `kpi.total`, `kpi.ok`, `kpi.ng`, `kpi.unknown`, `kpi.defect_rate`, `kpi.defect_rate_30m`, `kpi.unknown_rate`, `kpi.failure_rate`, `kpi.avg_ai_ms`, `kpi.review_waiting`, `kpi.gap_open`, `kpi.hourly[]`, `kpi.hourly[].hour`, `kpi.hourly[].ok`, `kpi.hourly[].ng`, `kpi.hourly[].unknown` | `cameras[].last_motion_at`, `kpi.gap_minutes`, `kpi.final_ok`, `kpi.final_ng`, `kpi.final_defect_rate`, `kpi.correction_count` |
| SCR-02 | API-06 | GET | `/api/v1/inspections/{id}/` | `id`, `status`, `scheduled_at`, `device_code`, `captured_at`, `decision`, `final_decision`, `max_confidence`, `detect_count`, `reasons`, `model_version`, `error_message`, `retry_count`, `request_key`, `frame_ref`, `predicted_label`, `rule_version`, `recorded_at`, `detections[]`, `detections[].id`, `detections[].class_name`, `detections[].box_confidence`, `detections[].bbox`, `review`, `corrections[]` | `event_id`, `final_source`, `detections[].class_id`, `finished_at`, `attempts[]`, `attempts[].attempt_no`, `attempts[].http_status`, `attempts[].requested_at`, `attempts[].received_at` |
| SCR-02 | API-18 | GET | `/api/v1/accounts/me/` | `id`, `full_name`, `role` | `username`, `email` |
| SCR-03-1 | API-06 | GET | `/api/v1/inspections/` | `count`, `results[].id`, `results[].status`, `results[].scheduled_at`, `results[].device_code`, `results[].event_id`, `results[].captured_at`, `results[].decision`, `results[].final_decision`, `results[].final_source`, `results[].max_confidence`, `results[].detect_count`, `results[].reasons`, `results[].model_version`, `results[].error_message`, `results[].retry_count` | `next`, `previous` |
| SCR-03-1 | API-06 | GET | `/api/v1/inspections/{id}/` | `id`, `status`, `scheduled_at`, `device_code`, `event_id`, `captured_at`, `decision`, `final_decision`, `final_source`, `max_confidence`, `detect_count`, `reasons`, `model_version`, `error_message`, `retry_count`, `request_key`, `frame_ref`, `predicted_label`, `rule_version`, `recorded_at`, `detections[]`, `detections[].id`, `detections[].class_id`, `detections[].class_name`, `detections[].box_confidence`, `detections[].bbox`, `review`, `corrections[]`, `finished_at` | `attempts[]`, `attempts[].attempt_no`, `attempts[].http_status`, `attempts[].requested_at`, `attempts[].received_at` |
| SCR-03-1 | API-08 | POST | `/api/v1/inspections/{id}/corrections/` | `id`, `before_decision`, `after_decision`, `correction_reason`, `corrected_by_name`, `corrected_at` | `inference_event`, `corrected_by` |
| SCR-03-1 | API-18 | GET | `/api/v1/accounts/me/` | `id`, `username`, `full_name`, `role` | `email` |
| SCR-04 | API-05 | GET | `/api/v1/inspection/live/` | `cameras[].id`, `cameras[].device_code`, `rule_version`, `open_alerts[]`, `kpi`, `kpi.date`, `kpi.ok`, `kpi.review_waiting`, `kpi.hourly[].ok` | `session`, `cameras[]`, `cameras[].device_role`, `cameras[].last_seen_at`, `cameras[].last_motion_at`, `cameras[].motion_started_at`, `line_flowing`, `model_key`, `recent[]`, `resolved_alerts_today[]`, `kpi.total`, `kpi.ng`, `kpi.unknown`, `kpi.defect_rate`, `kpi.defect_rate_30m`, `kpi.unknown_rate`, `kpi.failure_rate`, `kpi.avg_ai_ms`, `kpi.gap_open`, `kpi.gap_minutes`, `kpi.final_ok`, `kpi.final_ng`, `kpi.final_defect_rate`, `kpi.correction_count`, `kpi.hourly[]`, `kpi.hourly[].hour`, `kpi.hourly[].ng`, `kpi.hourly[].unknown` |
| SCR-04 | API-06 | GET | `/api/v1/inspections/` | `count`, `results[].id`, `results[].status`, `results[].device_code`, `results[].event_id`, `results[].captured_at`, `results[].decision`, `results[].final_decision`, `results[].final_source`, `results[].max_confidence`, `results[].reasons`, `results[].model_version` | `next`, `previous`, `results[].scheduled_at`, `results[].detect_count`, `results[].error_message`, `results[].retry_count` |
| SCR-04 | API-06 | GET | `/api/v1/inspections/{id}/` | `id`, `status`, `device_code`, `event_id`, `captured_at`, `decision`, `final_decision`, `final_source`, `max_confidence`, `reasons`, `model_version`, `frame_ref`, `predicted_label`, `rule_version`, `detections[]`, `detections[].id`, `detections[].class_id`, `detections[].class_name`, `detections[].box_confidence`, `detections[].bbox` | `scheduled_at`, `detect_count`, `error_message`, `retry_count`, `request_key`, `recorded_at`, `review`, `corrections[]`, `finished_at`, `attempts[]`, `attempts[].attempt_no`, `attempts[].http_status`, `attempts[].requested_at`, `attempts[].received_at` |
| SCR-04 | API-07 | POST | `/api/v1/reviews/` | `id`, `inference_event`, `review_decision`, `note`, `reviewer_name`, `reviewed_at` | `reviewer` |
| SCR-04 | API-18 | GET | `/api/v1/accounts/me/` | `id`, `username`, `full_name`, `role` | `email` |
| SCR-04 | API-19 | GET | `/api/v1/reviews/` | `[].id`, `[].job_id`, `[].event_id`, `[].captured_at`, `[].device_code`, `[].review_decision`, `[].note`, `[].reviewer_name`, `[].reviewed_at`, `[].final_decision`, `[].final_source` | - |
| SCR-05 | API-05 | GET | `/api/v1/inspection/live/` | `session`, `cameras[]`, `cameras[].id`, `cameras[].device_code`, `cameras[].device_role`, `cameras[].last_seen_at`, `cameras[].last_motion_at`, `cameras[].motion_started_at`, `line_flowing`, `model_key`, `rule_version`, `open_alerts[]`, `resolved_alerts_today[]`, `kpi`, `kpi.date`, `kpi.total`, `kpi.ok`, `kpi.ng`, `kpi.unknown`, `kpi.defect_rate`, `kpi.unknown_rate`, `kpi.failure_rate`, `kpi.avg_ai_ms`, `kpi.review_waiting`, `kpi.gap_open`, `kpi.gap_minutes`, `kpi.final_ok`, `kpi.final_ng`, `kpi.final_defect_rate`, `kpi.correction_count`, `kpi.hourly[].hour`, `kpi.hourly[].ok`, `kpi.hourly[].ng`, `kpi.hourly[].unknown` | `recent[]`, `kpi.defect_rate_30m`, `kpi.hourly[]` |
| SCR-05 | API-06 | GET | `/api/v1/inspections/` | `count`, `results[].id`, `results[].status`, `results[].scheduled_at`, `results[].device_code`, `results[].captured_at`, `results[].final_decision`, `results[].final_source`, `results[].error_message`, `results[].retry_count` | `next`, `previous`, `results[].event_id`, `results[].decision`, `results[].max_confidence`, `results[].detect_count`, `results[].reasons`, `results[].model_version` |
| SCR-05 | API-06 | GET | `/api/v1/inspections/{id}/` | `id`, `status`, `scheduled_at`, `device_code`, `captured_at`, `final_decision`, `final_source`, `error_message`, `retry_count`, `rule_version`, `detections[]`, `detections[].id`, `detections[].class_name`, `detections[].box_confidence`, `detections[].bbox`, `corrections[]`, `attempts[]`, `attempts[].attempt_no`, `attempts[].http_status`, `attempts[].requested_at`, `attempts[].received_at` | `event_id`, `decision`, `max_confidence`, `detect_count`, `reasons`, `model_version`, `request_key`, `frame_ref`, `predicted_label`, `recorded_at`, `detections[].class_id`, `review`, `finished_at` |
| SCR-05 | API-09 | POST | `/api/v1/alerts/{id}/resolve/` | `id`, `alert_type`, `status`, `device_code`, `message`, `gap_started_at`, `created_at`, `resolved_at`, `resolved_by_name`, `resolve_note` | `inference_event`, `gap_ended_at` |
| SCR-05 | API-18 | GET | `/api/v1/accounts/me/` | `id`, `full_name`, `role` | `username`, `email` |
| SCR-05 | API-19 | GET | `/api/v1/reviews/` | `[].id`, `[].job_id`, `[].captured_at`, `[].device_code`, `[].review_decision`, `[].reviewer_name`, `[].final_decision`, `[].final_source` | `[].event_id`, `[].note`, `[].reviewed_at` |
| SCR-05 | API-20 | GET | `/api/v1/corrections/` | `[].id`, `[].job_id`, `[].captured_at`, `[].before_decision`, `[].after_decision`, `[].correction_reason`, `[].corrected_by_name`, `[].corrected_at` | `[].event_id` |
| SCR-06 | API-05 | GET | `/api/v1/inspection/live/` | `cameras[].id`, `cameras[].device_code`, `cameras[].device_role`, `cameras[].last_seen_at`, `cameras[].last_motion_at`, `cameras[].motion_started_at`, `model_key`, `rule_version`, `kpi.ok`, `kpi.hourly[].ok` | `session`, `cameras[]`, `line_flowing`, `recent[]`, `open_alerts[]`, `resolved_alerts_today[]`, `kpi`, `kpi.date`, `kpi.total`, `kpi.ng`, `kpi.unknown`, `kpi.defect_rate`, `kpi.defect_rate_30m`, `kpi.unknown_rate`, `kpi.failure_rate`, `kpi.avg_ai_ms`, `kpi.review_waiting`, `kpi.gap_open`, `kpi.gap_minutes`, `kpi.final_ok`, `kpi.final_ng`, `kpi.final_defect_rate`, `kpi.correction_count`, `kpi.hourly[]`, `kpi.hourly[].hour`, `kpi.hourly[].ng`, `kpi.hourly[].unknown` |
| SCR-06 | API-13 | GET | `/api/v1/devices/` | `[].id`, `[].device_code`, `[].device_name`, `[].device_role`, `[].device_type`, `[].is_active`, `[].last_seen_at`, `[].last_motion_at`, `[].motion_started_at`, `[].created_at` | `[].updated_at` |
| SCR-06 | API-14 | POST | `/api/v1/devices/` | `[].id`, `[].device_code`, `[].device_name`, `[].device_role`, `[].device_type`, `[].is_active`, `[].last_seen_at`, `[].last_motion_at`, `[].motion_started_at`, `[].created_at` | `[].updated_at` |
| SCR-06 | API-15 | PATCH | `/api/v1/devices/{id}/` | `[].id`, `[].device_code`, `[].device_name`, `[].device_role`, `[].device_type`, `[].is_active`, `[].last_seen_at`, `[].last_motion_at`, `[].motion_started_at`, `[].created_at` | `[].updated_at` |
| SCR-06 | API-16 | GET | `/api/v1/devices/{id}/alerts/` | `[].id`, `[].alert_type`, `[].status`, `[].message`, `[].gap_started_at`, `[].gap_ended_at`, `[].created_at`, `[].resolved_at`, `[].resolved_by_name`, `[].resolve_note` | - |
| SCR-06 | API-18 | GET | `/api/v1/accounts/me/` | `id`, `full_name`, `role` | `username`, `email` |

## 4. 자동 대조

| 대조 | 결과 |
|---|---|
| 화면 JS API 주소 ↔ api개발 01 (Method · URL) | 28쌍 (화면 × API), 01에 없는 주소 0 |
| 응답 칸 이름 ↔ api개발 02 응답 표 | 02에 없는 칸 0 |
