# 04. API 실행 검증

| 항목 | 내용 |
|---|---|
| 용도 | 검증 DB에서 같은 순서로 API를 다시 돌려 상태 코드 · 응답이 이 표와 같은지 확인한다 |
| 시스템 | 김치 배추 검사 플랫폼 (kimchi-inspection-platform) |
| 기준 | 구현 코드 main `b902256` · 설계 기준선 v1.9 |
| 작성자 | Sung Hyung Lee |
| 작성일 | 2026-12-15 |

## 1. 실행 환경

| 항목 | 내용 |
|---|---|
| 코드 | 저장소 main `b902256` 새로 클론 |
| 서버 | `python manage.py runserver 127.0.0.1:8077` |
| DB | SQLite `db.sqlite3` (새로 `migrate`) |
| AI 서버 | 검증용 응답 서버 `127.0.0.1:8079`: FastAPI `POST /predict/image` 응답 약속 모양으로 OK · 흐림 · 이물 · HTTP 500 응답 |
| 설정 | `.env.example` 복사, `AI_USE_MOCK=False`, `AI_SERVER_URL=http://127.0.0.1:8079` (`AI_MOCK_SCHEDULE`은 Mock을 쓰지 않아 비움) |
| 계정 | `admin1` 최고관리자 (role ADMIN, `createsuperuser`), `worker1` 작업자 (API-01 가입 → 승인) |
| 요청자 칸 | 최고관리자 = `admin1`, 작업자 = `worker1`, 토큰 없음 = `Authorization` 헤더 없음 |
| 실행 시각 | 2026-12-15 19:04:02 ~ 19:09:24 (한국시간) |
| 표의 시각 | DB는 UTC로 저장. 이 문서의 표는 한국시간 `HH:MM:SS` |
| 표의 id | 요청 · 결과 · 경보 · 카메라 id는 이 검증 DB 값. 사용자 PC에서는 02 각 API 「먼저 필요한 것」대로 API-06 · API-05 · API-13 응답에서 찾음 (5장) |
| 결과 | 검증 71건, 기대 상태 코드와 다른 건 0건 |

## 2. 검증 데이터 준비

| 명령 | 결과 |
|---|---|
| .env (.env.example 복사) | AI_USE_MOCK=False, AI_SERVER_URL=http://127.0.0.1:8079 (검증용 AI 응답 서버) |
| `python manage.py migrate` | Applying sessions.0001_initial... OK (마이그레이션 전부 적용) |
| `python manage.py loaddata mock_model` | Installed 1 object(s) from 1 fixture(s) |
| `python manage.py createsuperuser --noinput` | Superuser created successfully. |
| `python manage.py shell -c "…"` | `worker1` `is_active` = TRUE (Django 관리자 화면 승인 대신) |
| 로그인 `POST /api/v1/accounts/token/` (admin1, worker1) | access 토큰 2개 |
| `python manage.py shell -c "…"` | `update_monitor_motion(MON-01, 지금, True)`: 감시 카메라 움직임 19:04:03 |
| `python manage.py run_inspection_once (AI 응답: OK)` | 요청 1 생성: 회차 19:04, 사진 frames/2026/12/15/190403.jpg / 판정 OK: 검출 0개 |
| `python manage.py run_inspection_once (AI 응답: 흐림)` | 요청 2 생성: 회차 19:05, 사진 frames/2026/12/15/190502.jpg / 판정 UNKNOWN: 검출 0개, 근거 frame_quality:blur |
| `python manage.py run_inspection_once (AI 응답: 이물)` | 요청 3 생성: 회차 19:06, 사진 frames/2026/12/15/190602.jpg / 판정 NG: 검출 1개, 근거 foreign_object:plastic_stone_metal:0.91 |
| `python manage.py run_inspection_once (AI 응답: HTTP 500)` | 요청 4 생성: 회차 19:07, 사진 frames/2026/12/15/190702.jpg / 검사 실패: FastAPI HTTP 500 x4 |
| `python manage.py run_inspection_once (AI 응답: OK)` | 요청 5 생성: 회차 19:09, 사진 frames/2026/12/15/190923.jpg / 판정 OK: 검출 0개 |
| `python manage.py check_alerts_once` | 경보 2 생성: 감시 카메라 점검 (MON-01) |

위 표에서 줄여 쓴 `python manage.py shell -c "…"` 명령 전체

```bash
python manage.py shell -c "from apps.accounts.models import User; User.objects.filter(username='worker1').update(is_active=True); print('worker1 승인')"
python manage.py shell -c "from django.utils import timezone; from apps.devices.models import Device; from apps.devices.services import update_monitor_motion; m=update_monitor_motion(Device.objects.get(device_code='MON-01'), timezone.now(), True); print('감시 카메라 움직임', timezone.localtime(m.last_motion_at).strftime('%H:%M:%S'))"
```

| 요청 id | 회차시각 | 상태 | AI 판정 | 검출 수 | 판정 근거 | 원천 시도 HTTP |
|---|---|---|---|---|---|---|
| 1 | 19:04:00 | SUCCESS | OK | 0 | - | 200 |
| 2 | 19:05:00 | SUCCESS | UNKNOWN | 0 | frame_quality:blur | 200 |
| 3 | 19:06:00 | SUCCESS | NG | 1 | foreign_object:plastic_stone_metal:0.91 | 200 |
| 4 | 19:07:00 | FAILED | - | - | FastAPI HTTP 500 x4 | 500 · 500 · 500 · 500 |
| 5 | 19:09:00 | SUCCESS | OK | 0 | - | 200 |

## 3. API 검증

### API-03 `POST /api/v1/sessions/start/`

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-005 | 검사 시작·종료·종료 보고 |
| 테이블 | TBL-04 | `inspection_session` |

| 검증 ID | 확인 내용 | 요청자 | 요청 | 기대 | 결과 | PC 실행 |
|---|---|---|---|---|---|---|
| API-03-V01 | 검사 시작 (작업자) | 작업자 | `POST /api/v1/sessions/start/` | 201 | 201 | C3 |
| API-03-V02 | 가동 중인데 다시 시작 (최고관리자) | 최고관리자 | `POST /api/v1/sessions/start/` | 409 | 409 | C4 |
| API-03-V03 | 토큰 없음 | 토큰 없음 | `POST /api/v1/sessions/start/` | 401 | 401 | C5 |

DB 확인 쿼리

```
select id, status, interval_sec, started_by_id, started_at, ended_by_id, ended_at, end_note
  from inspection_session
  order by id;
```

| 검증 ID | 응답 (요지) | DB 확인 |
|---|---|---|
| API-03-V01 | `{"id": 1, "status": "RUNNING", "started_by_name": "작업자1", "started_at": "19:04:02"}` | 1 · RUNNING · 60 · 2 · 19:04:02 · NULL · NULL · '' |
| API-03-V02 | `{"detail": "이미 가동 중인 검사가 있습니다.", "session": {…}}` | 1 · RUNNING · 60 · 2 · 19:04:02 · NULL · NULL · '' |
| API-03-V03 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | - |

### API-04 `POST /api/v1/sessions/stop/`

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-005 | 검사 시작·종료·종료 보고 |
| 테이블 | TBL-04 | `inspection_session` |

| 검증 ID | 확인 내용 | 요청자 | 요청 | 기대 | 결과 | PC 실행 |
|---|---|---|---|---|---|---|
| API-04-V01 | 검사 종료 · 종료 보고 | 작업자 | `POST /api/v1/sessions/stop/` `{"end_note": "17시대 검사 실패 1건, 육안 확인 정상"}` | 200 | 200 | E1 |
| API-04-V02 | 가동 중 검사 없음 | 작업자 | `POST /api/v1/sessions/stop/` `{}` | 409 | 409 | E2 |
| API-04-V03 | 토큰 없음 | 토큰 없음 | `POST /api/v1/sessions/stop/` `{}` | 401 | 401 | E3 |

DB 확인 쿼리

```
select id, status, interval_sec, started_by_id, started_at, ended_by_id, ended_at, end_note
  from inspection_session
  order by id;
```

| 검증 ID | 응답 (요지) | DB 확인 |
|---|---|---|
| API-04-V01 | `{"id": 1, "status": "STOPPED", "ended_by_name": "작업자1", "ended_at": "19:09:24", "end_note": "17시대 검사 실패 1건, 육안 확인 정상"}` | 1 · STOPPED · 60 · 2 · 19:04:02 · 2 · 19:09:24 · 17시대 검사 실패 1건, 육안 확인 정상 |
| API-04-V02 | `{"detail": "가동 중인 검사가 없습니다."}` | 1 · STOPPED · 60 · 2 · 19:04:02 · 2 · 19:09:24 · 17시대 검사 실패 1건, 육안 확인 정상 |
| API-04-V03 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | - |

### API-05 `GET /api/v1/inspection/live/`

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-003 | 카메라 관리·연결 확인 |
| 기능 | F-004 | AI 모델 등록·표시 |
| 기능 | F-010 | 실시간 판정 표시 |
| 기능 | F-011 | UNKNOWN 경보 |
| 기능 | F-012 | 검사 공백 감지 |
| 기능 | F-013 | 경보 해소 |
| 기능 | F-018 | 오늘 KPI 표시 |
| 기능 | F-021 | 감시 카메라 흐름 판단 |
| 기능 | F-022 | 감시 카메라 경보 |

| 검증 ID | 확인 내용 | 요청자 | 요청 | 기대 | 결과 | PC 실행 |
|---|---|---|---|---|---|---|
| API-05-V01 | 실시간 현황 (작업자) | 작업자 | `GET /api/v1/inspection/live/` | 200 | 200 | C1 |
| API-05-V02 | 토큰 없음 | 토큰 없음 | `GET /api/v1/inspection/live/` | 401 | 401 | C2 |

| 검증 ID | 응답 (요지) | DB 확인 |
|---|---|---|
| API-05-V01 | `session.status` RUNNING, `cameras` 2, `line_flowing` false, `model_key` null, `recent` 4, `open_alerts` 1, `resolved_alerts_today` 0, `kpi` total 3 · ok 1 · ng 1 · unknown 1 · defect_rate 50.0 · failure_rate 25.0 · review_waiting 1 · final_ok 1 · final_ng 1 · final_defect_rate 50.0 · gap_minutes 0 · correction_count 0 | - |
| API-05-V02 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | - |

### API-06 `GET /api/v1/inspections/`

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-010 | 실시간 판정 표시 |
| 기능 | F-014 | 육안 재검수 기록 |
| 기능 | F-015 | 실패 분리·재시도 |
| 기능 | F-017 | 검사 이력 조회 |

| 검증 ID | 확인 내용 | 요청자 | 요청 | 기대 | 결과 | PC 실행 |
|---|---|---|---|---|---|---|
| API-06-V01 | 검사 이력 목록 | 작업자 | `GET /api/v1/inspections/` | 200 | 200 | C6 |
| API-06-V02 | 검사 실패 줄만 (decision=FAILED) | 작업자 | `GET /api/v1/inspections/?decision=FAILED` | 200 | 200 | - |
| API-06-V03 | 재검수 대기 (decision=UNKNOWN&final=UNKNOWN) | 작업자 | `GET /api/v1/inspections/?decision=UNKNOWN&final=UNKNOWN` | 200 | 200 | C7 |
| API-06-V04 | 시작일이 종료일보다 늦음 | 작업자 | `GET /api/v1/inspections/?from=2026-12-16&to=2026-12-15` | 400 | 400 | C8 |
| API-06-V05 | 없는 판정 값 | 작업자 | `GET /api/v1/inspections/?decision=BAD` | 400 | 400 | - |
| API-06-V06 | 없는 페이지 | 작업자 | `GET /api/v1/inspections/?page=2` | 404 | 404 | C9 |
| API-06-V09 | 토큰 없음 | 토큰 없음 | `GET /api/v1/inspections/` | 401 | 401 | C10 |
| API-06-V12 | Basic 인증 헤더 (Bearer 아님) | 작업자 | `GET /api/v1/inspections/` 헤더 `Authorization: Basic (worker1 아이디 · 비밀번호)` | 401 | 401 | - |
| API-06-V13 | 주소 끝 "/" 빠짐 (GET) | 작업자 | `GET /api/v1/inspections` | 301 | 301 | - |

| 검증 ID | 응답 (요지) | DB 확인 |
|---|---|---|
| API-06-V01 | `count` 4: 4(FAILED · null · 최종 null), 3(SUCCESS · NG · 최종 NG), 2(SUCCESS · UNKNOWN · 최종 UNKNOWN), 1(SUCCESS · OK · 최종 OK) | - |
| API-06-V02 | `count` 1: 4(FAILED · null · 최종 null) | - |
| API-06-V03 | `count` 1: 2(SUCCESS · UNKNOWN · 최종 UNKNOWN) | - |
| API-06-V04 | `{"non_field_errors": ["시작일이 종료일보다 늦습니다."]}` | - |
| API-06-V05 | `{"decision": ["\"BAD\"은 유효하지 않은 선택입니다."]}` | - |
| API-06-V06 | `{"detail": "페이지가 유효하지 않습니다."}` | - |
| API-06-V09 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | - |
| API-06-V12 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | - |
| API-06-V13 | 본문 없음 (끝에 "/"를 붙인 주소로 다시 요청하라는 응답) | - |

### API-06 `GET /api/v1/inspections/{id}/`

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-010 | 실시간 판정 표시 |
| 기능 | F-014 | 육안 재검수 기록 |
| 기능 | F-015 | 실패 분리·재시도 |
| 기능 | F-017 | 검사 이력 조회 |

| 검증 ID | 확인 내용 | 요청자 | 요청 | 기대 | 결과 | PC 실행 |
|---|---|---|---|---|---|---|
| API-06-V07 | 상세 (NG 결과) | 작업자 | `GET /api/v1/inspections/3/` | 200 | 200 | - |
| API-06-V08 | 없는 검사 요청 | 작업자 | `GET /api/v1/inspections/99999/` | 404 | 404 | C12 |
| API-06-V10 | 정정 뒤 상세 (최종 판정) | 작업자 | `GET /api/v1/inspections/1/` | 200 | 200 | - |
| API-06-V11 | 상세 (검사 실패, AI 호출 시도) | 작업자 | `GET /api/v1/inspections/4/` | 200 | 200 | C11 |

| 검증 ID | 응답 (요지) | DB 확인 |
|---|---|---|
| API-06-V07 | `id` 3, `status` SUCCESS, `decision` NG, `final_decision` NG, `final_source` "AI", `detect_count` 1, `detections` 1 (plastic_stone_metal 0.91), `review` null, `corrections` 0, `retry_count` 0, `attempts` 1 (HTTP 200) | - |
| API-06-V08 | `{"detail": "No InspectionJob matches the given query."}` | - |
| API-06-V10 | `id` 1, `status` SUCCESS, `decision` OK, `final_decision` NG, `final_source` "CORRECTION", `detect_count` 0, `detections` 0, `review` null, `corrections` 1 (OK → NG), `retry_count` 0, `attempts` 1 (HTTP 200) | - |
| API-06-V11 | `id` 4, `status` FAILED, `decision` None, `final_decision` None, `final_source` null, `detect_count` None, `detections` 0, `review` null, `corrections` 0, `retry_count` 3, `attempts` 4 (HTTP 500 · 500 · 500 · 500) | - |

### API-07 `POST /api/v1/reviews/`

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-014 | 육안 재검수 기록 |
| 테이블 | TBL-09 | `manual_review` |
| 테이블 | TBL-11 | `alert` |

| 검증 ID | 확인 내용 | 요청자 | 요청 | 기대 | 결과 | PC 실행 |
|---|---|---|---|---|---|---|
| API-07-V01 | UNKNOWN이 아닌 결과 재검수 | 작업자 | `POST /api/v1/reviews/` `{"inference_event": 1, "review_decision": "OK"}` | 400 | 400 | C13 |
| API-07-V02 | 재검수 판정 빠짐 | 작업자 | `POST /api/v1/reviews/` `{"inference_event": 2}` | 400 | 400 | - |
| API-07-V03 | 없는 결과 | 작업자 | `POST /api/v1/reviews/` `{"inference_event": 99999, "review_decision": "OK"}` | 400 | 400 | - |
| API-07-V04 | UNKNOWN 결과 재검수 (같은 결과의 UNKNOWN 경보 자동 해소) | 작업자 | `POST /api/v1/reviews/` `{"inference_event": 2, "review_decision": "OK", "note": "흐림, 육안 정상"}` | 201 | 201 | C14 |
| API-07-V05 | 같은 결과 다시 재검수 | 작업자 | `POST /api/v1/reviews/` `{"inference_event": 2, "review_decision": "NG"}` | 409 | 409 | C15 |
| API-07-V06 | 토큰 없음 | 토큰 없음 | `POST /api/v1/reviews/` `{"inference_event": 2, "review_decision": "OK"}` | 401 | 401 | C16 |
| API-07-V07 | JSON 아닌 본문 (text/plain) | 작업자 | `POST /api/v1/reviews/` 본문 `inference_event=2 (Content-Type: text/plain)` | 415 | 415 | - |

DB 확인 쿼리

```
select id, inference_event_id, reviewer_id, review_decision, note
  from manual_review
  order by id;
select id, alert_type, status, inference_event_id, resolved_by_id, resolved_at is not null as resolved
  from alert
  where alert_type='UNKNOWN';
```

| 검증 ID | 응답 (요지) | DB 확인 |
|---|---|---|
| API-07-V01 | `{"inference_event": ["판정불가(UNKNOWN) 결과만 재검수할 수 있습니다."]}` | 0행 |
| API-07-V02 | `{"review_decision": ["이 필드는 필수 항목입니다."]}` | 0행 |
| API-07-V03 | `{"inference_event": ["유효하지 않은 pk \"99999\" - 객체가 존재하지 않습니다."]}` | 0행 |
| API-07-V04 | `{"id": 1, "inference_event": 2, "review_decision": "OK", "note": "흐림, 육안 정상", "reviewer_name": "작업자1"}` | 1 · 2 · 2 · OK · 흐림, 육안 정상<br>1 · UNKNOWN · RESOLVED · 2 · NULL · 1 |
| API-07-V05 | `{"detail": "이미 재검수한 결과입니다."}` | 1 · 2 · 2 · OK · 흐림, 육안 정상 |
| API-07-V06 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | - |
| API-07-V07 | `{"detail": "요청된 \"text/plain\"가 지원되지 않는 미디어 형태입니다."}` | - |

### API-08 `POST /api/v1/inspections/{id}/corrections/`

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-023 | 판정 정정 |
| 테이블 | TBL-10 | `decision_correction` |

| 검증 ID | 확인 내용 | 요청자 | 요청 | 기대 | 결과 | PC 실행 |
|---|---|---|---|---|---|---|
| API-08-V01 | 재검수 전 UNKNOWN 결과 정정 | 최고관리자 | `POST /api/v1/inspections/2/corrections/` `{"after_decision": "OK", "correction_reason": "육안 정상"}` | 400 | 400 | - |
| API-08-V02 | OK 결과를 NG로 정정 | 최고관리자 | `POST /api/v1/inspections/1/corrections/` `{"after_decision": "NG", "correction_reason": "사진에 비닐 조각 보임"}` | 201 | 201 | D1 |
| API-08-V03 | 정정 전과 같은 판정 | 최고관리자 | `POST /api/v1/inspections/1/corrections/` `{"after_decision": "NG", "correction_reason": "다시"}` | 400 | 400 | D2 |
| API-08-V04 | 검사 실패 요청 정정 | 최고관리자 | `POST /api/v1/inspections/4/corrections/` `{"after_decision": "OK", "correction_reason": "육안 정상"}` | 400 | 400 | - |
| API-08-V05 | 사유 빠짐 | 최고관리자 | `POST /api/v1/inspections/3/corrections/` `{"after_decision": "OK"}` | 400 | 400 | D3 |
| API-08-V06 | 작업자 요청 | 작업자 | `POST /api/v1/inspections/3/corrections/` `{"after_decision": "OK", "correction_reason": "x"}` | 403 | 403 | D4 |
| API-08-V07 | 없는 검사 요청 | 최고관리자 | `POST /api/v1/inspections/99999/corrections/` `{"after_decision": "OK", "correction_reason": "x"}` | 404 | 404 | D5 |
| API-08-V08 | 토큰 없음 | 토큰 없음 | `POST /api/v1/inspections/3/corrections/` `{"after_decision": "OK", "correction_reason": "x"}` | 401 | 401 | - |

DB 확인 쿼리

```
select id, inference_event_id, corrected_by_id, before_decision, after_decision, correction_reason
  from decision_correction
  order by id;
```

| 검증 ID | 응답 (요지) | DB 확인 |
|---|---|---|
| API-08-V01 | `{"detail": "판정불가 결과는 먼저 재검수해야 정정할 수 있습니다."}` | 0행 |
| API-08-V02 | `{"id": 1, "inference_event": 1, "before_decision": "OK", "after_decision": "NG", "corrected_by_name": "관리자1"}` | 1 · 1 · 1 · OK · NG · 사진에 비닐 조각 보임 |
| API-08-V03 | `{"detail": "정정 전과 같은 판정입니다."}` | 1 · 1 · 1 · OK · NG · 사진에 비닐 조각 보임 |
| API-08-V04 | `{"detail": "검사 결과가 없는 요청(검사 실패)은 정정할 수 없습니다."}` | 1 · 1 · 1 · OK · NG · 사진에 비닐 조각 보임 |
| API-08-V05 | `{"correction_reason": ["이 필드는 필수 항목입니다."]}` | 1 · 1 · 1 · OK · NG · 사진에 비닐 조각 보임 |
| API-08-V06 | `{"detail": "관리자만 사용할 수 있습니다."}` | - |
| API-08-V07 | `{"detail": "No InspectionJob matches the given query."}` | - |
| API-08-V08 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | - |

### API-09 `POST /api/v1/alerts/{id}/resolve/`

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-013 | 경보 해소 |
| 테이블 | TBL-11 | `alert` |

| 검증 ID | 확인 내용 | 요청자 | 요청 | 기대 | 결과 | PC 실행 |
|---|---|---|---|---|---|---|
| API-09-V01 | 사유 빠짐 | 최고관리자 | `POST /api/v1/alerts/2/resolve/` `{}` | 400 | 400 | D9 |
| API-09-V02 | 감시 카메라 점검 경보 해소 | 최고관리자 | `POST /api/v1/alerts/2/resolve/` `{"resolve_note": "렌즈 가림 치움"}` | 200 | 200 | D10 |
| API-09-V03 | 이미 해소된 경보 다시 해소 | 최고관리자 | `POST /api/v1/alerts/2/resolve/` `{"resolve_note": "다시"}` | 200 | 200 | - |
| API-09-V04 | UNKNOWN 경보 수동 해소 | 최고관리자 | `POST /api/v1/alerts/1/resolve/` `{"resolve_note": "x"}` | 400 | 400 | D11 |
| API-09-V05 | 작업자 요청 | 작업자 | `POST /api/v1/alerts/2/resolve/` `{"resolve_note": "x"}` | 403 | 403 | D12 |
| API-09-V06 | 없는 경보 | 최고관리자 | `POST /api/v1/alerts/99999/resolve/` `{"resolve_note": "x"}` | 404 | 404 | D13 |
| API-09-V07 | 토큰 없음 | 토큰 없음 | `POST /api/v1/alerts/2/resolve/` `{"resolve_note": "x"}` | 401 | 401 | - |

DB 확인 쿼리

```
select id, alert_type, status, device_id, resolved_by_id, resolve_note, resolved_at is not null as resolved
  from alert
  where alert_type='MONITOR_CHECK';
```

| 검증 ID | 응답 (요지) | DB 확인 |
|---|---|---|
| API-09-V01 | `{"resolve_note": ["해소 사유를 입력하세요."]}` | 2 · MONITOR_CHECK · OPEN · 3 · NULL · '' · 0 |
| API-09-V02 | `{"id": 2, "alert_type": "MONITOR_CHECK", "status": "RESOLVED", "resolved_by_name": "관리자1", "resolve_note": "렌즈 가림 치움"}` | 2 · MONITOR_CHECK · RESOLVED · 3 · 1 · 렌즈 가림 치움 · 1 |
| API-09-V03 | `{"id": 2, "alert_type": "MONITOR_CHECK", "status": "RESOLVED", "resolved_by_name": "관리자1", "resolve_note": "렌즈 가림 치움"}` | 2 · MONITOR_CHECK · RESOLVED · 3 · 1 · 렌즈 가림 치움 · 1 |
| API-09-V04 | `{"detail": "판정불가 경보는 재검수로만 해소할 수 있습니다."}` | - |
| API-09-V05 | `{"detail": "관리자만 사용할 수 있습니다."}` | - |
| API-09-V06 | `{"detail": "No Alert matches the given query."}` | - |
| API-09-V07 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | - |

### API-13 `GET /api/v1/devices/`

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-003 | 카메라 관리·연결 확인 |
| 기능 | F-021 | 감시 카메라 흐름 판단 |

| 검증 ID | 확인 내용 | 요청자 | 요청 | 기대 | 결과 | PC 실행 |
|---|---|---|---|---|---|---|
| API-13-V01 | 카메라 목록 | 최고관리자 | `GET /api/v1/devices/` | 200 | 200 | - |
| API-13-V02 | 작업자 요청 | 작업자 | `GET /api/v1/devices/` | 403 | 403 | - |
| API-13-V03 | 토큰 없음 | 토큰 없음 | `GET /api/v1/devices/` | 401 | 401 | - |

| 검증 ID | 응답 (요지) | DB 확인 |
|---|---|---|
| API-13-V01 | 3건: CAM-01(사용 중), CAM-02(사용 중지), MON-01(사용 중) | - |
| API-13-V02 | `{"detail": "관리자만 사용할 수 있습니다."}` | - |
| API-13-V03 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | - |

### API-14 `POST /api/v1/devices/`

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-003 | 카메라 관리·연결 확인 |
| 테이블 | TBL-02 | `device` |

| 검증 ID | 확인 내용 | 요청자 | 요청 | 기대 | 결과 | PC 실행 |
|---|---|---|---|---|---|---|
| API-14-V01 | 검사 카메라 사용 중으로 등록 | 최고관리자 | `POST /api/v1/devices/` `{"device_code": "CAM-01", "device_name": "검사 카메라 1", "device_role": "INSPECTION", "device_type": "MOCK", "is_active": true}` | 201 | 201 | - |
| API-14-V02 | 장치코드 중복 | 최고관리자 | `POST /api/v1/devices/` `{"device_code": "CAM-01", "device_name": "검사 카메라 중복", "device_role": "INSPECTION", "device_type": "MOCK", "is_active": false}` | 400 | 400 | - |
| API-14-V03 | 같은 역할 사용 중 카메라가 있는데 사용 중으로 등록 | 최고관리자 | `POST /api/v1/devices/` `{"device_code": "CAM-02", "device_name": "검사 카메라 2", "device_role": "INSPECTION", "device_type": "MOCK", "is_active": true}` | 409 | 409 | - |
| API-14-V04 | 같은 역할 예비 카메라를 사용 중지로 등록 | 최고관리자 | `POST /api/v1/devices/` `{"device_code": "CAM-02", "device_name": "검사 카메라 2", "device_role": "INSPECTION", "device_type": "MOCK", "is_active": false}` | 201 | 201 | - |
| API-14-V05 | 감시 카메라 사용 중으로 등록 | 최고관리자 | `POST /api/v1/devices/` `{"device_code": "MON-01", "device_name": "감시 카메라 1", "device_role": "MONITOR", "device_type": "MOCK", "is_active": true}` | 201 | 201 | - |
| API-14-V06 | 작업자 요청 | 작업자 | `POST /api/v1/devices/` `{"device_code": "CAM-09", "device_name": "x", "device_role": "INSPECTION", "device_type": "MOCK", "is_active": false}` | 403 | 403 | - |
| API-14-V07 | 토큰 없음 | 토큰 없음 | `POST /api/v1/devices/` `{"device_code": "CAM-09", "device_name": "x", "device_role": "INSPECTION", "device_type": "MOCK", "is_active": false}` | 401 | 401 | - |

DB 확인 쿼리

```
select id, device_code, device_name, device_role, is_active
  from device
  order by id;
```

| 검증 ID | 응답 (요지) | DB 확인 |
|---|---|---|
| API-14-V01 | `{"id": 1, "device_code": "CAM-01", "device_role": "INSPECTION", "is_active": true}` | 1 · CAM-01 · 검사 카메라 1 · INSPECTION · 1 |
| API-14-V02 | `{"device_code": ["카메라 장치의 장치코드은/는 이미 존재합니다."]}` | 1 · CAM-01 · 검사 카메라 1 · INSPECTION · 1 |
| API-14-V03 | `{"detail": "사용 중인 카메라(CAM-01)가 있습니다. 먼저 기존 카메라를 사용 중지하세요."}` | 1 · CAM-01 · 검사 카메라 1 · INSPECTION · 1 |
| API-14-V04 | `{"id": 2, "device_code": "CAM-02", "device_role": "INSPECTION", "is_active": false}` | 1 · CAM-01 · 검사 카메라 1 · INSPECTION · 1 / 2 · CAM-02 · 검사 카메라 2 · INSPECTION · 0 |
| API-14-V05 | `{"id": 3, "device_code": "MON-01", "device_role": "MONITOR", "is_active": true}` | 1 · CAM-01 · 검사 카메라 1 · INSPECTION · 1 / 2 · CAM-02 · 검사 카메라 2 · INSPECTION · 0 / 3 · MON-01 · 감시 카메라 1 · MONITOR · 1 |
| API-14-V06 | `{"detail": "관리자만 사용할 수 있습니다."}` | - |
| API-14-V07 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | - |

### API-15 `PATCH /api/v1/devices/{id}/`

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-003 | 카메라 관리·연결 확인 |
| 테이블 | TBL-02 | `device` |

| 검증 ID | 확인 내용 | 요청자 | 요청 | 기대 | 결과 | PC 실행 |
|---|---|---|---|---|---|---|
| API-15-V01 | 이름 변경 | 최고관리자 | `PATCH /api/v1/devices/2/` `{"device_name": "검사 카메라 예비"}` | 200 | 200 | - |
| API-15-V02 | 사용 중 카메라가 있는데 예비 카메라를 사용 중으로 | 최고관리자 | `PATCH /api/v1/devices/2/` `{"is_active": true}` | 409 | 409 | - |
| API-15-V03 | 역할 변경 시도 (바꾸지 않는 칸) | 최고관리자 | `PATCH /api/v1/devices/2/` `{"device_role": "MONITOR"}` | 200 | 200 | - |
| API-15-V04 | 없는 카메라 | 최고관리자 | `PATCH /api/v1/devices/999/` `{"device_name": "x"}` | 404 | 404 | - |
| API-15-V05 | 작업자 요청 | 작업자 | `PATCH /api/v1/devices/2/` `{"device_name": "x"}` | 403 | 403 | - |

DB 확인 쿼리

```
select id, device_code, device_name, device_role, is_active
  from device
  order by id;
```

| 검증 ID | 응답 (요지) | DB 확인 |
|---|---|---|
| API-15-V01 | `{"id": 2, "device_code": "CAM-02", "device_name": "검사 카메라 예비", "device_role": "INSPECTION", "is_active": false}` | 1 · CAM-01 · 검사 카메라 1 · INSPECTION · 1 / 2 · CAM-02 · 검사 카메라 예비 · INSPECTION · 0 / 3 · MON-01 · 감시 카메라 1 · MONITOR · 1 |
| API-15-V02 | `{"detail": "사용 중인 카메라(CAM-01)가 있습니다. 먼저 기존 카메라를 사용 중지하세요."}` | 1 · CAM-01 · 검사 카메라 1 · INSPECTION · 1 / 2 · CAM-02 · 검사 카메라 예비 · INSPECTION · 0 / 3 · MON-01 · 감시 카메라 1 · MONITOR · 1 |
| API-15-V03 | `{"id": 2, "device_code": "CAM-02", "device_name": "검사 카메라 예비", "device_role": "INSPECTION", "is_active": false}` | 1 · CAM-01 · 검사 카메라 1 · INSPECTION · 1 / 2 · CAM-02 · 검사 카메라 예비 · INSPECTION · 0 / 3 · MON-01 · 감시 카메라 1 · MONITOR · 1 |
| API-15-V04 | `{"detail": "No Device matches the given query."}` | - |
| API-15-V05 | `{"detail": "관리자만 사용할 수 있습니다."}` | - |

### API-16 `GET /api/v1/devices/{id}/alerts/`

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-003 | 카메라 관리·연결 확인 |

| 검증 ID | 확인 내용 | 요청자 | 요청 | 기대 | 결과 | PC 실행 |
|---|---|---|---|---|---|---|
| API-16-V01 | 감시 카메라 경보 이력 | 최고관리자 | `GET /api/v1/devices/3/alerts/` | 200 | 200 | B10 |
| API-16-V02 | days 범위 밖 | 최고관리자 | `GET /api/v1/devices/3/alerts/?days=31` | 400 | 400 | - |
| API-16-V03 | 없는 카메라 | 최고관리자 | `GET /api/v1/devices/999/alerts/` | 404 | 404 | - |
| API-16-V04 | 작업자 요청 | 작업자 | `GET /api/v1/devices/3/alerts/` | 403 | 403 | - |
| API-16-V05 | 없는 Method (POST) | 최고관리자 | `POST /api/v1/devices/3/alerts/` `{}` | 405 | 405 | - |

| 검증 ID | 응답 (요지) | DB 확인 |
|---|---|---|
| API-16-V01 | 1건: MONITOR_CHECK RESOLVED | - |
| API-16-V02 | `{"days": ["이 값이 30보다 작거나 같은지 확인하세요."]}` | - |
| API-16-V03 | `{"detail": "No Device matches the given query."}` | - |
| API-16-V04 | `{"detail": "관리자만 사용할 수 있습니다."}` | - |
| API-16-V05 | `{"detail": "메서드 \"POST\"는 허용되지 않습니다."}` | - |

### API-19 `GET /api/v1/reviews/`

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-014 | 육안 재검수 기록 |

| 검증 ID | 확인 내용 | 요청자 | 요청 | 기대 | 결과 | PC 실행 |
|---|---|---|---|---|---|---|
| API-19-V01 | 오늘 재검수 목록 (작업자) | 작업자 | `GET /api/v1/reviews/` | 200 | 200 | C17 |
| API-19-V02 | 날짜 지정 (어제, 재검수 없음) | 작업자 | `GET /api/v1/reviews/?date=2026-12-14` | 200 | 200 | - |
| API-19-V03 | 날짜 형식 오류 | 작업자 | `GET /api/v1/reviews/?date=2026-13-40` | 400 | 400 | C18 |
| API-19-V04 | 토큰 없음 | 토큰 없음 | `GET /api/v1/reviews/` | 401 | 401 | C19 |

| 검증 ID | 응답 (요지) | DB 확인 |
|---|---|---|
| API-19-V01 | 1건: `{"job_id": 2, "review_decision": "OK", "reviewer_name": "작업자1", "final_decision": "OK", "final_source": "REVIEW"}` | - |
| API-19-V02 | 0건 | - |
| API-19-V03 | `{"date": ["Date의 포멧이 잘못되었습니다. 이 형식들 중 한가지를 사용하세요: YYYY-MM-DD."]}` | - |
| API-19-V04 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | - |

### API-20 `GET /api/v1/corrections/`

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-023 | 판정 정정 |

| 검증 ID | 확인 내용 | 요청자 | 요청 | 기대 | 결과 | PC 실행 |
|---|---|---|---|---|---|---|
| API-20-V01 | 오늘 정정 이력 (최고관리자) | 최고관리자 | `GET /api/v1/corrections/` | 200 | 200 | D6 |
| API-20-V02 | 날짜 형식 오류 | 최고관리자 | `GET /api/v1/corrections/?date=2026-13-40` | 400 | 400 | D7 |
| API-20-V03 | 작업자 요청 | 작업자 | `GET /api/v1/corrections/` | 403 | 403 | D8 |
| API-20-V04 | 토큰 없음 | 토큰 없음 | `GET /api/v1/corrections/` | 401 | 401 | - |

| 검증 ID | 응답 (요지) | DB 확인 |
|---|---|---|
| API-20-V01 | 1건: `{"job_id": 1, "before_decision": "OK", "after_decision": "NG", "corrected_by_name": "관리자1"}` | - |
| API-20-V02 | `{"date": ["Date의 포멧이 잘못되었습니다. 이 형식들 중 한가지를 사용하세요: YYYY-MM-DD."]}` | - |
| API-20-V03 | `{"detail": "관리자만 사용할 수 있습니다."}` | - |
| API-20-V04 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | - |

## 4. 테스트

| 항목 | 내용 |
|---|---|
| 명령 | `python manage.py test` (같은 클론) |
| 결과 | Ran 257 tests, OK |

| API ID | 테스트 파일 | 테스트 | 결과 |
|---|---|---|---|
| API-03 | `apps/inspections/tests.py` | `SessionAPITest.test_get_not_allowed` | ok |
| API-03 | `apps/inspections/tests.py` | `SessionAPITest.test_rejected_start_or_stop_sends_nothing` | ok |
| API-03 | `apps/inspections/tests.py` | `SessionAPITest.test_restart_after_stop_makes_new_session` | ok |
| API-03 | `apps/inspections/tests.py` | `SessionAPITest.test_start_and_stop_send_session_changed` | ok |
| API-03 | `apps/inspections/tests.py` | `SessionAPITest.test_start_twice_returns_running_session` | ok |
| API-03 | `apps/inspections/tests.py` | `SessionAPITest.test_start` | ok |
| API-03 | `apps/inspections/tests.py` | `SessionAPITest.test_without_token_rejected` | ok |
| API-04 | `apps/inspections/tests.py` | `SessionAPITest.test_rejected_start_or_stop_sends_nothing` | ok |
| API-04 | `apps/inspections/tests.py` | `SessionAPITest.test_restart_after_stop_makes_new_session` | ok |
| API-04 | `apps/inspections/tests.py` | `SessionAPITest.test_start_and_stop_send_session_changed` | ok |
| API-04 | `apps/inspections/tests.py` | `SessionAPITest.test_stop_with_end_note` | ok |
| API-04 | `apps/inspections/tests.py` | `SessionAPITest.test_stop_without_end_note` | ok |
| API-04 | `apps/inspections/tests.py` | `SessionAPITest.test_stop_without_running_session` | ok |
| API-05 | `apps/inspections/tests.py` | `LiveStateTest.test_anonymous_unauthorized` | ok |
| API-05 | `apps/inspections/tests.py` | `LiveStateTest.test_empty_day_is_na` | ok |
| API-05 | `apps/inspections/tests.py` | `LiveStateTest.test_gap_final_and_correction_kpi` | ok |
| API-05 | `apps/inspections/tests.py` | `LiveStateTest.test_line_flowing` | ok |
| API-05 | `apps/inspections/tests.py` | `LiveStateTest.test_live_api` | ok |
| API-05 | `apps/inspections/tests.py` | `LiveStateTest.test_no_session_and_no_model` | ok |
| API-05 | `apps/inspections/tests.py` | `LiveStateTest.test_recent_limited_to_20` | ok |
| API-05 | `apps/inspections/tests.py` | `LiveStateTest.test_resolved_alerts_today` | ok |
| API-05 | `apps/inspections/tests.py` | `LiveStateTest.test_review_clears_waiting` | ok |
| API-05 | `apps/inspections/tests.py` | `LiveStateTest.test_today_kpi` | ok |
| API-06 | `apps/inspections/tests.py` | `InspectionHistoryAPITest.test_bad_filter_rejected` | ok |
| API-06 | `apps/inspections/tests.py` | `InspectionHistoryAPITest.test_detail_attempts` | ok |
| API-06 | `apps/inspections/tests.py` | `InspectionHistoryAPITest.test_detail_failed_row` | ok |
| API-06 | `apps/inspections/tests.py` | `InspectionHistoryAPITest.test_detail_has_detections_review_corrections` | ok |
| API-06 | `apps/inspections/tests.py` | `InspectionHistoryAPITest.test_detail_without_raw_logs_has_empty_attempts` | ok |
| API-06 | `apps/inspections/tests.py` | `InspectionHistoryAPITest.test_filter_failed` | ok |
| API-06 | `apps/inspections/tests.py` | `InspectionHistoryAPITest.test_filter_period` | ok |
| API-06 | `apps/inspections/tests.py` | `InspectionHistoryAPITest.test_filter_review_waiting` | ok |
| API-06 | `apps/inspections/tests.py` | `InspectionHistoryAPITest.test_final_decision_correction_then_review_then_ai` | ok |
| API-06 | `apps/inspections/tests.py` | `InspectionHistoryAPITest.test_final_source` | ok |
| API-06 | `apps/inspections/tests.py` | `InspectionHistoryAPITest.test_list_mixes_failed_rows_newest_first` | ok |
| API-06 | `apps/inspections/tests.py` | `InspectionHistoryAPITest.test_list_rows_have_reasons` | ok |
| API-06 | `apps/inspections/tests.py` | `InspectionHistoryAPITest.test_list_rows_have_retry_count` | ok |
| API-06 | `apps/inspections/tests.py` | `InspectionHistoryAPITest.test_login_required` | ok |
| API-06 | `apps/inspections/tests.py` | `InspectionHistoryAPITest.test_page_has_50_rows` | ok |
| API-07 | `apps/inspections/tests.py` | `ReviewAPITest.test_admin_can_review` | ok |
| API-07 | `apps/inspections/tests.py` | `ReviewAPITest.test_history_final_decision_follows_review` | ok |
| API-07 | `apps/inspections/tests.py` | `ReviewAPITest.test_login_required` | ok |
| API-07 | `apps/inspections/tests.py` | `ReviewAPITest.test_not_unknown_rejected` | ok |
| API-07 | `apps/inspections/tests.py` | `ReviewAPITest.test_review_decision_must_be_ok_or_ng` | ok |
| API-07 | `apps/inspections/tests.py` | `ReviewAPITest.test_review_resolves_unknown_alert` | ok |
| API-07 | `apps/inspections/tests.py` | `ReviewAPITest.test_second_review_conflict` | ok |
| API-08 | `apps/inspections/tests.py` | `CorrectionAPITest.test_admin_only` | ok |
| API-08 | `apps/inspections/tests.py` | `CorrectionAPITest.test_before_is_review_decision` | ok |
| API-08 | `apps/inspections/tests.py` | `CorrectionAPITest.test_correct_ok_to_ng` | ok |
| API-08 | `apps/inspections/tests.py` | `CorrectionAPITest.test_failed_job_rejected` | ok |
| API-08 | `apps/inspections/tests.py` | `CorrectionAPITest.test_reason_required` | ok |
| API-08 | `apps/inspections/tests.py` | `CorrectionAPITest.test_same_decision_rejected` | ok |
| API-08 | `apps/inspections/tests.py` | `CorrectionAPITest.test_second_correction_starts_from_latest` | ok |
| API-08 | `apps/inspections/tests.py` | `CorrectionAPITest.test_unknown_without_review_rejected` | ok |
| API-09 | `apps/alerts/tests.py` | `AlertResolveAPITest.test_already_resolved_returns_same` | ok |
| API-09 | `apps/alerts/tests.py` | `AlertResolveAPITest.test_blank_note_rejected` | ok |
| API-09 | `apps/alerts/tests.py` | `AlertResolveAPITest.test_gap_end_not_before_gap_start` | ok |
| API-09 | `apps/alerts/tests.py` | `AlertResolveAPITest.test_gap_ends_at_last_motion` | ok |
| API-09 | `apps/alerts/tests.py` | `AlertResolveAPITest.test_gap_without_motion_ends_at_resolved_at` | ok |
| API-09 | `apps/alerts/tests.py` | `AlertResolveAPITest.test_monitor_check_resolved` | ok |
| API-09 | `apps/alerts/tests.py` | `AlertResolveAPITest.test_unknown_alert_rejected` | ok |
| API-09 | `apps/alerts/tests.py` | `AlertResolveAPITest.test_worker_forbidden_and_anonymous_unauthorized` | ok |
| API-13 | `apps/devices/tests.py` | `DeviceAPITest.test_list` | ok |
| API-13 | `apps/devices/tests.py` | `DeviceAPITest.test_without_token_rejected` | ok |
| API-13 | `apps/devices/tests.py` | `DeviceAPITest.test_worker_forbidden` | ok |
| API-14 | `apps/devices/tests.py` | `DeviceAPITest.test_create_active_other_role` | ok |
| API-14 | `apps/devices/tests.py` | `DeviceAPITest.test_create_active_same_role_conflict` | ok |
| API-14 | `apps/devices/tests.py` | `DeviceAPITest.test_create_duplicate_code_rejected` | ok |
| API-14 | `apps/devices/tests.py` | `DeviceAPITest.test_create_inactive` | ok |
| API-14 | `apps/devices/tests.py` | `DeviceAPITest.test_last_seen_at_read_only` | ok |
| API-15 | `apps/devices/tests.py` | `DeviceAPITest.test_activate_same_role_conflict` | ok |
| API-15 | `apps/devices/tests.py` | `DeviceAPITest.test_put_and_delete_not_allowed` | ok |
| API-15 | `apps/devices/tests.py` | `DeviceAPITest.test_role_and_code_not_changed_by_patch` | ok |
| API-15 | `apps/devices/tests.py` | `DeviceAPITest.test_swap_after_deactivate` | ok |
| API-16 | `apps/devices/tests.py` | `DeviceAPITest.test_alerts_days_out_of_range` | ok |
| API-16 | `apps/devices/tests.py` | `DeviceAPITest.test_alerts_recent_days_without_unknown` | ok |
| API-19 | `apps/inspections/tests.py` | `ReviewListAPITest.test_admin_can_list` | ok |
| API-19 | `apps/inspections/tests.py` | `ReviewListAPITest.test_bad_date_rejected` | ok |
| API-19 | `apps/inspections/tests.py` | `ReviewListAPITest.test_corrected_back_is_still_correction` | ok |
| API-19 | `apps/inspections/tests.py` | `ReviewListAPITest.test_default_is_today` | ok |
| API-19 | `apps/inspections/tests.py` | `ReviewListAPITest.test_list_of_day_newest_first` | ok |
| API-19 | `apps/inspections/tests.py` | `ReviewListAPITest.test_login_required` | ok |
| API-19 | `apps/inspections/tests.py` | `ReviewListAPITest.test_one_query` | ok |
| API-20 | `apps/inspections/tests.py` | `CorrectionListAPITest.test_admin_only` | ok |
| API-20 | `apps/inspections/tests.py` | `CorrectionListAPITest.test_bad_date_rejected` | ok |
| API-20 | `apps/inspections/tests.py` | `CorrectionListAPITest.test_default_is_today` | ok |
| API-20 | `apps/inspections/tests.py` | `CorrectionListAPITest.test_list_of_day_newest_first` | ok |
| API-20 | `apps/inspections/tests.py` | `CorrectionListAPITest.test_one_query` | ok |
| API-20 | `apps/inspections/tests.py` | `CorrectionListAPITest.test_other_day` | ok |
| API-20 | `apps/inspections/tests.py` | `CorrectionListAPITest.test_read_only` | ok |

## 5. 사용자 PC 실행 (Insomnia) · AI 추론 흐름

### 5.1 실행 환경

| 항목 | 내용 |
|---|---|
| 도구 | Insomnia 13.5.0 (Windows) |
| 서버 | WSL `python manage.py runserver`, `http://127.0.0.1:8000` (02 「1. 공통」 서버 주소) |
| 코드 | main `b902256` |
| DB | 사용자 PC `backend/db.sqlite3` (실행 전 백업) |
| 계정 | 관리자 `shl`, 작업자 `worker2` (비밀번호 · 토큰은 기록하지 않음) |
| Auth | Bearer Token (Insomnia Auth 탭), 토큰은 API-02 응답 `access` |
| AI 추론 | Mock AI 응답: `AI_USE_MOCK=True`, `AI_MOCK_SCHEDULE="15:10=unknown,15:11=ng,15:12=timeout"` (api개발 03 PL-02-S04 `mock_predict()` · PL-02-S05 `mock_kind()`) |
| 한계 | 실제 YOLO 모델 추론은 AI 서빙 단계에서 확인 (이 실행은 Mock 응답) |
| 데이터 만든 명령 | `python manage.py simulate_line --gap 15:13-15:21 --minutes 20`, 2번째 `python manage.py simulate_line --gap 15:28-15:45 --minutes 25` |
| 표의 id | 요청 · 결과 · 경보 id는 사용자 PC DB 값이라 3장(검증 DB) 숫자와 다름 |
| 실행 시각 | 2026-12-15 14:1x ~ 16:27 (한국시간) |
| 결과 | 계획 41건 실행 · 41건 통과, 실패 0건. 같은 검증 ID를 다시 한 줄(C1-2 · B10-2 · B10-3) 포함 표 44줄 |

### 5.2 AI 추론 흐름

요청 생성 PL-01 → AI 호출 · 원천 저장 PL-02 → 정제 PL-03 (03 3장). AI 응답 JSON 칸 → 컬럼은 db설계 09.

| 시각 (KST) | Mock 응답 | 생긴 결과 | 처리 단계 ID | 클래스 · 함수 | 순서 | 검증 ID |
|---|---|---|---|---|---|---|
| 15:10 | unknown | 요청 76 · 결과 67 UNKNOWN (`low_confidence:0.40`) | PL-03-S09 | `judge()` | C7 | API-06-V03 |
| 15:10 | unknown | 판정불가 경보 24 OPEN | PL-03-S12 | `Alert` | D11 | API-09-V04 |
| 15:14 | - | 재검수 OK, 경보 24 자동 해소 | API-07-S08 | `create_review()` | C14 | API-07-V04 |
| 15:11 | ng | 요청 77 · 결과 68 NG | PL-03-S09 | `judge()` | C1-2 | API-05-V01 |
| 15:11 | ng | 이물 박스 저장 (`plastic_stone_metal` 0.75) | PL-03-S11 | `DetectionResult` | C6 | API-06-V01 |
| 15:21 | - | 정정 NG → OK | API-08-S06 | `create_correction()` | D1 | API-08-V02 |
| 15:12 | timeout | AI 호출 시도 4줄 저장 (`http_status` null) | PL-02-S08 | `RawInferenceLog` | C11 | API-06-V11 |
| 15:12 | timeout | 요청 78 FAILED "FastAPI timeout x4" | PL-02-S11 | `fail_job()` | C6 | API-06-V01 |
| 15:18 | 사진 없음 (`--gap 15:13-15:21`) | 검사 공백 경보 25 OPEN | PL-05-S05 | `check_inspection_gap()` | B10 | API-16-V01 |
| 15:21 | 사진 다시 들어옴 | 경보 25 자동 해소 | PL-01-S09 | `Alert` | B10 | API-16-V01 |
| 15:33 | 사진 없음 (`--gap 15:28-15:45`) | 검사 공백 경보 26 OPEN | PL-05-S05 | `check_inspection_gap()` | B10-2 | API-16-V01 |
| 15:38 | - | 경보 26 관리자 해소 | API-09-S07 | `resolve_alert()` | D10 | API-09-V02 |
| 15:02 | - | 세션 12 STOPPED | API-04-S06 | `stop_session()` | E1 | API-04-V01 |
| 15:04 | - | 세션 13 RUNNING | API-03-S05 | `start_session()` | C3 | API-03-V01 |

### 5.3 실행 결과

순서 = Insomnia 요청 이름 앞 번호. 같은 검증 ID의 3장 줄 「PC 실행」 칸은 첫 순서.

| 순서 | 검증 ID | API ID | 화면 ID | 요청자 | 요청 | 기대 | 실제 | 응답 요지 | 캡처 | 차이 |
|---|---|---|---|---|---|---|---|---|---|---|
| B10 | API-16-V01 | API-16 | SCR-06 | 관리자 | `GET /api/v1/devices/1/alerts/` | 200 | 200 | 경보 25 검사 공백 RESOLVED: 공백 15:13 ~ 15:21, 생성 15:18:30, 15:21:05 자동 해소 (`resolved_by_name` null) | `B10_API-16-V01_CAM-01.png` | - |
| B10-2 | API-16-V01 | API-16 | SCR-06 | 관리자 | `GET /api/v1/devices/1/alerts/` | 200 | 200 | 경보 26 검사 공백 OPEN: 공백 15:28 ~, 생성 15:33:30 | `B10-2_API-16-V01_open-alert26.png` | 2번째 공백 뒤 다시 |
| B10-3 | API-16-V01 | API-16 | SCR-06 | 관리자 | `GET /api/v1/devices/2/alerts/` | 200 | 200 | `[]` (감시 카메라 최근 7일 경보 없음, UNKNOWN 경보는 이 API에서 뺌) | `B10-3_API-16-V01_CAM-02-empty.png` | 감시 카메라로 |
| C1 | API-05-V01 | API-05 | SCR-02 | 작업자 | `GET /api/v1/inspection/live/` | 200 | 200 | session 12 RUNNING, `cameras` CAM-01 · CAM-02, `line_flowing` false, `model_key` mock, `rule_version` R1.0 | `C1_API-05-V01.png` | - |
| C1-2 | API-05-V01 | API-05 | SCR-02 | 작업자 | `GET /api/v1/inspection/live/` | 200 | 200 | session 13 RUNNING, `line_flowing` true, `recent` 맨 위 요청 77 (15:11 NG) | `C1-2_API-05-V01_after_sim.png` | 시뮬레이터 뒤 다시 |
| C2 | API-05-V02 | API-05 | SCR-02 | 토큰 없음 | `GET /api/v1/inspection/live/` | 401 | 401 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | `C2_API-05-V02_no-token-401.png` | - |
| C3 | API-03-V01 | API-03 | SCR-02 | 작업자 | `POST /api/v1/sessions/start/` | 201 | 201 | session 13 RUNNING, `started_by` 4 (worker2), `started_at` 15:04:32 | `C3_API-03-V01.png` | - |
| C4 | API-03-V02 | API-03 | SCR-02 | 관리자 | `POST /api/v1/sessions/start/` | 409 | 409 | `"detail": "이미 가동 중인 검사가 있습니다."`, session 12 RUNNING 함께 | `C4_API-03-V02.png` | - |
| C5 | API-03-V03 | API-03 | SCR-02 | 토큰 없음 | `POST /api/v1/sessions/start/` `{}` | 401 | 401 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | `C5_API-03-V03.png` | - |
| C6 | API-06-V01 | API-06 | SCR-02 | 작업자 | `GET /api/v1/inspections/` | 200 | 200 | `count` 78, 맨 위 요청 78 FAILED "FastAPI timeout x4" (`retry_count` 3), 요청 77 NG (`plastic_stone_metal` 0.75) | `C6_API-06-V01.png` | - |
| C7 | API-06-V03 | API-06 | SCR-02 | 작업자 | `GET /api/v1/inspections/?decision=UNKNOWN&final=UNKNOWN` | 200 | 200 | `count` 2: 요청 76 · 결과 67 (15:10, `low_confidence:0.40`), 요청 66 · 결과 59 | `C7_API-06-V03.png` | - |
| C8 | API-06-V04 | API-06 | SCR-02 | 작업자 | `GET /api/v1/inspections/?from=2026-12-16&to=2026-12-15` | 400 | 400 | `{"non_field_errors": ["시작일이 종료일보다 늦습니다."]}` | `C8_API-06-V04.png` | - |
| C9 | API-06-V06 | API-06 | SCR-02 | 작업자 | `GET /api/v1/inspections/?page=9999` | 404 | 404 | `{"detail": "페이지가 유효하지 않습니다."}` | `C9_API-06-V06.png` | - |
| C10 | API-06-V09 | API-06 | SCR-02 | 토큰 없음 | `GET /api/v1/inspections/` | 401 | 401 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | - | - |
| C11 | API-06-V11 | API-06 | SCR-02 | 작업자 | `GET /api/v1/inspections/78/` | 200 | 200 | FAILED, `retry_count` 3, `error_message` "FastAPI timeout x4", `attempts` 4줄 (`http_status` null = 타임아웃), `frame_ref` · `captured_at` null | `C11_API-06-V11.png` | - |
| C12 | API-06-V08 | API-06 | SCR-02 | 작업자 | `GET /api/v1/inspections/999999/` | 404 | 404 | `{"detail": "No InspectionJob matches the given query."}` | `C12_API-06-V08.png` | - |
| C13 | API-07-V01 | API-07 | SCR-04 | 작업자 | `POST /api/v1/reviews/` `{"inference_event": 68, "review_decision": "OK"}` | 400 | 400 | `{"inference_event": ["판정불가(UNKNOWN) 결과만 재검수할 수 있습니다."]}` | `C13_API-07-V01.png` | 결과 68 = NG |
| C14 | API-07-V04 | API-07 | SCR-04 | 작업자 | `POST /api/v1/reviews/` `{"inference_event": 67, "review_decision": "OK", "note": "흐림 없음, 육안 정상"}` | 201 | 201 | review 12, `reviewer` 4 (worker2), `reviewed_at` 15:14:23 | `C14_API-07-V04.png` | - |
| C15 | API-07-V05 | API-07 | SCR-04 | 작업자 | `POST /api/v1/reviews/` `{"inference_event": 67, "review_decision": "NG", "note": "흐림 없음, 육안 정상"}` | 409 | 409 | `{"detail": "이미 재검수한 결과입니다."}` | `C15_API-07-V05.png` | - |
| C16 | API-07-V06 | API-07 | SCR-04 | 토큰 없음 | `POST /api/v1/reviews/` `{}` | 401 | 401 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | `C16_API-07-V06.png` | - |
| C17 | API-19-V01 | API-19 | SCR-04 | 작업자 | `GET /api/v1/reviews/` | 200 | 200 | 1건: review 12, 요청 76, 결과 67, OK, 최종 OK · REVIEW | `C17_API-19-V01.png` | - |
| C18 | API-19-V03 | API-19 | SCR-04 | 작업자 | `GET /api/v1/reviews/?date=2026-13-40` | 400 | 400 | `{"date": ["Date의 포멧이 잘못되었습니다. 이 형식들 중 한가지를 사용하세요: YYYY-MM-DD."]}` | `C18_API-19-V03.png` | - |
| C19 | API-19-V04 | API-19 | SCR-04 | 토큰 없음 | `GET /api/v1/reviews/` | 401 | 401 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | `C19_API-19-V04.png` | - |
| D1 | API-08-V02 | API-08 | SCR-03-2 | 관리자 | `POST /api/v1/inspections/77/corrections/` `{"after_decision": "OK", "correction_reason": "사진 확인 결과 이물 아님"}` | 201 | 201 | correction 10, 결과 68, NG → OK, `corrected_at` 15:21:20 | `D1_API-08-V02.png` | 3장은 OK → NG, PC 실행은 NG → OK |
| D2 | API-08-V03 | API-08 | SCR-03-2 | 관리자 | `POST /api/v1/inspections/77/corrections/` `{"after_decision": "OK", "correction_reason": "사진 확인 결과 이물 아님"}` | 400 | 400 | `{"detail": "정정 전과 같은 판정입니다."}` | `D2_API-08-V03.png` | D1 다시 (OK → OK) |
| D3 | API-08-V05 | API-08 | SCR-03-2 | 관리자 | `POST /api/v1/inspections/77/corrections/` `{"after_decision": "NG"}` | 400 | 400 | `{"correction_reason": ["이 필드는 필수 항목입니다."]}` | `D3_API-08-V05.png` | - |
| D4 | API-08-V06 | API-08 | SCR-03-2 | 작업자 | `POST /api/v1/inspections/77/corrections/` `{"after_decision": "NG", "correction_reason": "x"}` | 403 | 403 | `{"detail": "관리자만 사용할 수 있습니다."}` | `D4_API-08-V06.png` | - |
| D5 | API-08-V07 | API-08 | SCR-03-2 | 관리자 | `POST /api/v1/inspections/999999/corrections/` | 404 | 404 | `{"detail": "No InspectionJob matches the given query."}` | `D5_API-08-V07.png` | - |
| D6 | API-20-V01 | API-20 | SCR-05 | 관리자 | `GET /api/v1/corrections/` | 200 | 200 | 1건: correction 10, 요청 77, 결과 68, NG → OK, 15:21:20 | `D6_API-20-V01.png` | - |
| D7 | API-20-V02 | API-20 | SCR-05 | 관리자 | `GET /api/v1/corrections/?date=2026-13-40` | 400 | 400 | `{"date": ["Date의 포멧이 잘못되었습니다. 이 형식들 중 한가지를 사용하세요: YYYY-MM-DD."]}` | `D7_API-20-V02.png` | - |
| D8 | API-20-V03 | API-20 | SCR-05 | 작업자 | `GET /api/v1/corrections/` | 403 | 403 | `{"detail": "관리자만 사용할 수 있습니다."}` | `D8_API-20-V03.png` | - |
| D9 | API-09-V01 | API-09 | SCR-05 | 관리자 | `POST /api/v1/alerts/25/resolve/` `{}` | 400 | 400 | `{"resolve_note": ["해소 사유를 입력하세요."]}` | `D9_API-09-V01.png` | - |
| D10 | API-09-V02 | API-09 | SCR-05 | 관리자 | `POST /api/v1/alerts/26/resolve/` `{"resolve_note": "커넥터 확인"}` | 200 | 200 | RESOLVED, `resolve_note` 커넥터 확인, `resolved_at` 15:38:54, `gap_ended_at` 15:38:50 | `D10_API-09-V02.png` | - |
| D11 | API-09-V04 | API-09 | SCR-05 | 관리자 | `POST /api/v1/alerts/24/resolve/` `{"resolve_note": "커넥터 확인"}` | 400 | 400 | `{"detail": "판정불가 경보는 재검수로만 해소할 수 있습니다."}` | `D11_API-09-V04.png` | 경보 24 = 15:10 UNKNOWN 경보 |
| D12 | API-09-V05 | API-09 | SCR-05 | 작업자 | `POST /api/v1/alerts/25/resolve/` `{"resolve_note": "x"}` | 403 | 403 | `{"detail": "관리자만 사용할 수 있습니다."}` | `D12_API-09-V05.png` | - |
| D13 | API-09-V06 | API-09 | SCR-05 | 관리자 | `POST /api/v1/alerts/999999/resolve/` `{"resolve_note": "커넥터 확인"}` | 404 | 404 | `{"detail": "No Alert matches the given query."}` | `D13_API-09-V06.png` | - |
| E1 | API-04-V01 | API-04 | SCR-02 | 작업자 | `POST /api/v1/sessions/stop/` `{"end_note": "오전 세션 정리, Insomnia 실행 확인"}` | 200 | 200 | session 12 STOPPED, `ended_by` 4 (worker2), `ended_at` 15:02:45 | `E1_API-04-V01.png` | - |
| E2 | API-04-V02 | API-04 | SCR-02 | 작업자 | `POST /api/v1/sessions/stop/` `{"end_note": "오전 세션 정리, Insomnia 실행 확인"}` | 409 | 409 | `{"detail": "가동 중인 검사가 없습니다."}` | `E2_API-04-V02.png` | E1 다시 |
| E3 | API-04-V03 | API-04 | SCR-02 | 토큰 없음 | `POST /api/v1/sessions/stop/` `{}` | 401 | 401 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | `E3_API-04-V03.png` | - |

### 5.4 범위 밖 · 계획 밖 참고

| 구분 | 내용 | 가리키는 곳 |
|---|---|---|
| 범위 밖 | 가입 · 로그인 오류 A1 ~ A4 · A8 ~ A10 · A12 (8건) | 인증개발 07 3장 |
| 범위 밖 | 카메라 관리 B1 ~ B9 · B11 · B12 (11건) | 3장 API-13 ~ API-16 |

계획 밖 참고 (요청을 잘못 만든 경우, 서버 문제 아님)

| 요청 | 결과 | 검증 ID |
|---|---|---|
| Basic 인증 (Auth 탭 Basic) | 401 | API-06-V12 |
| 목록 주소에 POST | 405 | API-16-V05 |
| Token 칸에 따옴표까지 붙임 | 401 `token_not_valid` | AUTH-V20 |
| refresh 칸에 자리 글자 그대로 | 401 `token_not_valid` | AUTH-V27 |
| 30분 지난 access로 요청 (2번) | 401 "Token is expired" | AUTH-V21 |

### 5.5 증빙 그림

비밀번호 · 토큰은 보이지 않음 (Auth 탭 Token 칸은 점으로 가려짐, 로그인 응답 화면은 넣지 않음). 로그인 · 내 정보 그림은 인증개발 07 7장.

![B10 API-16-V01](./images/insomnia/B10_API-16-V01_CAM-01.png)

B10 · API-16-V01 · API-16 · 관리자 · 200

![B10-2 API-16-V01](./images/insomnia/B10-2_API-16-V01_open-alert26.png)

B10-2 · API-16-V01 · API-16 · 관리자 · 200

![B10-3 API-16-V01](./images/insomnia/B10-3_API-16-V01_CAM-02-empty.png)

B10-3 · API-16-V01 · API-16 · 관리자 · 200

![C1 API-05-V01](./images/insomnia/C1_API-05-V01.png)

C1 · API-05-V01 · API-05 · 작업자 · 200

![C1-2 API-05-V01](./images/insomnia/C1-2_API-05-V01_after_sim.png)

C1-2 · API-05-V01 · API-05 · 작업자 · 200

![C2 API-05-V02](./images/insomnia/C2_API-05-V02_no-token-401.png)

C2 · API-05-V02 · API-05 · 토큰 없음 · 401

![C3 API-03-V01](./images/insomnia/C3_API-03-V01.png)

C3 · API-03-V01 · API-03 · 작업자 · 201

![C4 API-03-V02](./images/insomnia/C4_API-03-V02.png)

C4 · API-03-V02 · API-03 · 관리자 · 409

![C5 API-03-V03](./images/insomnia/C5_API-03-V03.png)

C5 · API-03-V03 · API-03 · 토큰 없음 · 401

![C6 API-06-V01](./images/insomnia/C6_API-06-V01.png)

C6 · API-06-V01 · API-06 · 작업자 · 200

![C7 API-06-V03](./images/insomnia/C7_API-06-V03.png)

C7 · API-06-V03 · API-06 · 작업자 · 200

![C8 API-06-V04](./images/insomnia/C8_API-06-V04.png)

C8 · API-06-V04 · API-06 · 작업자 · 400

![C9 API-06-V06](./images/insomnia/C9_API-06-V06.png)

C9 · API-06-V06 · API-06 · 작업자 · 404

![C11 API-06-V11](./images/insomnia/C11_API-06-V11.png)

C11 · API-06-V11 · API-06 · 작업자 · 200

![C12 API-06-V08](./images/insomnia/C12_API-06-V08.png)

C12 · API-06-V08 · API-06 · 작업자 · 404

![C13 API-07-V01](./images/insomnia/C13_API-07-V01.png)

C13 · API-07-V01 · API-07 · 작업자 · 400

![C14 API-07-V04](./images/insomnia/C14_API-07-V04.png)

C14 · API-07-V04 · API-07 · 작업자 · 201

![C15 API-07-V05](./images/insomnia/C15_API-07-V05.png)

C15 · API-07-V05 · API-07 · 작업자 · 409

![C16 API-07-V06](./images/insomnia/C16_API-07-V06.png)

C16 · API-07-V06 · API-07 · 토큰 없음 · 401

![C17 API-19-V01](./images/insomnia/C17_API-19-V01.png)

C17 · API-19-V01 · API-19 · 작업자 · 200

![C18 API-19-V03](./images/insomnia/C18_API-19-V03.png)

C18 · API-19-V03 · API-19 · 작업자 · 400

![C19 API-19-V04](./images/insomnia/C19_API-19-V04.png)

C19 · API-19-V04 · API-19 · 토큰 없음 · 401

![D1 API-08-V02](./images/insomnia/D1_API-08-V02.png)

D1 · API-08-V02 · API-08 · 관리자 · 201

![D2 API-08-V03](./images/insomnia/D2_API-08-V03.png)

D2 · API-08-V03 · API-08 · 관리자 · 400

![D3 API-08-V05](./images/insomnia/D3_API-08-V05.png)

D3 · API-08-V05 · API-08 · 관리자 · 400

![D4 API-08-V06](./images/insomnia/D4_API-08-V06.png)

D4 · API-08-V06 · API-08 · 작업자 · 403

![D5 API-08-V07](./images/insomnia/D5_API-08-V07.png)

D5 · API-08-V07 · API-08 · 관리자 · 404

![D6 API-20-V01](./images/insomnia/D6_API-20-V01.png)

D6 · API-20-V01 · API-20 · 관리자 · 200

![D7 API-20-V02](./images/insomnia/D7_API-20-V02.png)

D7 · API-20-V02 · API-20 · 관리자 · 400

![D8 API-20-V03](./images/insomnia/D8_API-20-V03.png)

D8 · API-20-V03 · API-20 · 작업자 · 403

![D9 API-09-V01](./images/insomnia/D9_API-09-V01.png)

D9 · API-09-V01 · API-09 · 관리자 · 400

![D10 API-09-V02](./images/insomnia/D10_API-09-V02.png)

D10 · API-09-V02 · API-09 · 관리자 · 200

![D11 API-09-V04](./images/insomnia/D11_API-09-V04.png)

D11 · API-09-V04 · API-09 · 관리자 · 400

![D12 API-09-V05](./images/insomnia/D12_API-09-V05.png)

D12 · API-09-V05 · API-09 · 작업자 · 403

![D13 API-09-V06](./images/insomnia/D13_API-09-V06.png)

D13 · API-09-V06 · API-09 · 관리자 · 404

![E1 API-04-V01](./images/insomnia/E1_API-04-V01.png)

E1 · API-04-V01 · API-04 · 작업자 · 200

![E2 API-04-V02](./images/insomnia/E2_API-04-V02.png)

E2 · API-04-V02 · API-04 · 작업자 · 409

![E3 API-04-V03](./images/insomnia/E3_API-04-V03.png)

E3 · API-04-V03 · API-04 · 토큰 없음 · 401
