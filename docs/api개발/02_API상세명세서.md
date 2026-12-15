# 02. API 상세 명세서

| 항목 | 내용 |
|---|---|
| 용도 | 이 문서만 보고 Insomnia에 주소 · Auth · 본문을 넣어 API를 실행하고, 응답 칸이 어느 컬럼에서 오는지 확인한다 |
| 시스템 | 김치 배추 검사 플랫폼 (kimchi-inspection-platform) |
| 기준 | 구현 코드 main `b902256` · 설계 기준선 v1.9 |
| 작성자 | Sung Hyung Lee |
| 작성일 | 2026-12-15 |

## 1. 공통

| 항목 | 내용 |
|---|---|
| 서버 주소 | `http://127.0.0.1:8000` (PC에서 `python manage.py runserver`). 04 실행 검증의 8077은 검증 실행용 포트 |
| 대상 | 업무 API (인증 API-01 · 02 · 17 · 18은 인증개발 02. 인증 API 명세서) |
| 연결 | 칸 → 컬럼: `컬럼 ID` = db설계 07 테이블 명세서, `테이블.컬럼` = 물리명. KPI ID = db설계 05 KPI 정의서 |
| 인증 헤더 | `Authorization: Bearer <access 토큰>` |
| Auth 방식 | Bearer Token만 받음 (settings 인증 클래스 `JWTAuthentication` 하나). Basic은 401 (API-06-V12) |
| 주소 끝 "/" | 모든 주소는 "/"로 끝남. GET에서 빼면 301 (API-06-V13) |
| 없는 Method | 405 (API-16-V05) |
| JSON 아닌 본문 | 415 (API-07-V07) |
| 예시 id | JSON 예시의 id는 04 2장 검증 DB 값. PC에서는 API-06 목록에서 다시 확인 |
| 요청 본문 | JSON (`Content-Type: application/json`) |
| 시각 | ISO 8601, 한국시간 `+09:00` (예: `2026-12-15T19:04:02.986904+09:00`) |
| 입력 오류 본문 | `{"칸 이름": ["문구"]}` |
| 그 밖의 오류 본문 | `{"detail": "문구"}` |
| 401 | 토큰 없음: `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` |
| 403 | 관리자 API에 작업자 토큰: `{"detail": "관리자만 사용할 수 있습니다."}` |

### 처음 실행하는 순서

| 순서 | 할 일 | API ID | 내용 |
|---|---|---|---|
| 1 | 서버 켜기 | - | `cd ~/kimchi-inspection-platform/backend` → `source .venv/bin/activate` → `python manage.py runserver` |
| 2 | 로그인 | API-02 | 승인된 계정으로 `POST http://127.0.0.1:8000/api/v1/accounts/token/`, 응답 `access` 복사 (인증개발 02) |
| 3 | 토큰 넣기 | - | Insomnia Auth 탭 = Bearer Token, Token 칸 = 2의 `access` (30분 뒤 401이면 2를 다시) |
| 4 | 값 준비 | - | 검사 결과가 없으면 04 2장 명령으로 만듦 (`run_inspection_once`), PC 환경은 04 5.1 |
| 5 | 조회 | API-06 | 목록에서 요청 `id` · 결과 `event_id` 확인 |
| 6 | 쓰기 (작업자) | API-07 | 5의 `event_id`로 재검수 |
| 7 | 쓰기 (관리자) | API-08 | 관리자 계정으로 2 · 3을 다시 한 뒤, 5의 `id`로 정정 |

## 2. API 상세

### API-03 `POST /api/v1/sessions/start/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 검사를 시작한다. `inspection_session` 1행이 RUNNING으로 생기고, 이때부터 매 분 검사 요청이 만들어진다 |
| 주소 | `POST http://127.0.0.1:8000/api/v1/sessions/start/` |
| 요청자 | 로그인한 사용자 (작업자 · 관리자, 인증개발 03 3장) |
| Auth | Bearer Token = API-02 응답 `access` |
| 먼저 필요한 것 | access 토큰 = API-02 응답 `access` |
| 먼저 필요한 것 | 가동 중 세션이 없음 = API-05 응답 `session`이 null (있으면 409) |
| 정상 응답 | 201 |
| API 이름 | 검사 시작 |
| View · 함수 | `SessionViewSet.start()` |
| 요청 Serializer | - |
| 응답 Serializer | `InspectionSessionSerializer` |
| Service | `start_session()` |

#### 요청

본문 · 쿼리 없음

#### 응답

| 칸 | 타입 | null | 컬럼 · KPI ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| `id` | 정수 | - | TBL-04-C01 | `inspection_session.id` | ID |
| `status` | 문자열 | - | TBL-04-C04 | `inspection_session.status` | 상태, RUNNING · STOPPED |
| `interval_sec` | 정수 | - | TBL-04-C05 | `inspection_session.interval_sec` | 검사주기(초) |
| `started_by` | 정수 | - | TBL-04-C02 | `inspection_session.started_by_id` | 시작자ID |
| `started_by_name` | 문자열 | - | TBL-01-C04 | `accounts_user.full_name` | 성명 |
| `started_at` | 시각 | - | TBL-04-C07 | `inspection_session.started_at` | 시작일시 |
| `ended_by` | 정수 | 가능 | TBL-04-C03 | `inspection_session.ended_by_id` | 종료자ID |
| `ended_by_name` | 문자열 | 가능 | TBL-01-C04 | `accounts_user.full_name` | 성명 |
| `ended_at` | 시각 | 가능 | TBL-04-C08 | `inspection_session.ended_at` | 종료일시 |
| `end_note` | 문자열 | - | TBL-04-C06 | `inspection_session.end_note` | 종료특이사항 |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 201 | 가동 중 세션이 없음. RUNNING 세션 생성 | 응답 표 | API-03-V01 |
| 409 | 가동 중 세션이 있음. 그 세션을 함께 돌려줌 | `{"detail": "이미 가동 중인 검사가 있습니다.", "session": {…}}` | API-03-V02 |
| 401 | 토큰 없음 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | API-03-V03 |

다른 줄의 요청 모양은 04 3장 같은 검증 ID.

#### JSON 예시 (API-03-V01)

요청 `POST http://127.0.0.1:8000/api/v1/sessions/start/`

응답 201

```json
{
  "id": 1,
  "status": "RUNNING",
  "interval_sec": 60,
  "started_by": 2,
  "started_by_name": "작업자1",
  "started_at": "2026-12-15T19:04:02.986904+09:00",
  "ended_by": null,
  "ended_by_name": null,
  "ended_at": null,
  "end_note": ""
}
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-005 | 검사 시작·종료·종료 보고 |
| 화면 요소 | SCR-02-E05 | 검사 시작 / 종료 버튼 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-04 | `inspection_session` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-03-S04 | View | `SessionViewSet.start()` | `start_session()` → 201, 이미 가동 중이면 409 + 그 세션 | 응답 전체 |
| API-03-S07 | Model | `InspectionSession` | 1행 INSERT: RUNNING, 시작자 = 요청자, 검사 주기 60초 | `id`, `status`, `interval_sec`, `started_by`, `started_at` |
| API-03-S09 | Serializer | `InspectionSessionSerializer` | 응답 직렬화, 시작자 · 종료자 성명을 붙임 (종료 칸은 null) | `started_by_name`, `ended_by`, `ended_by_name`, `ended_at`, `end_note` |

전체 단계 = api개발 03 API-03 `POST /api/v1/sessions/start/` (API-03-S01 ~ S09)

### API-04 `POST /api/v1/sessions/stop/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 가동 중 검사를 끝내고 종료 메모를 남긴다. 세션이 STOPPED가 된다 |
| 주소 | `POST http://127.0.0.1:8000/api/v1/sessions/stop/` |
| 요청자 | 로그인한 사용자 (작업자 · 관리자, 인증개발 03 3장) |
| Auth | Bearer Token = API-02 응답 `access` |
| 먼저 필요한 것 | 가동 중 세션 = API-03 (없으면 409) |
| 정상 응답 | 200 |
| API 이름 | 검사 종료 · 종료 보고 |
| View · 함수 | `SessionViewSet.stop()` |
| 요청 Serializer | `SessionStopSerializer` |
| 응답 Serializer | `InspectionSessionSerializer` |
| Service | `stop_session()` |

#### 요청

| 칸 | 위치 | 타입 | 필수 | 규칙 | 컬럼 ID | 테이블.컬럼 |
|---|---|---|---|---|---|---|
| `end_note` | 본문 | 문자열 | 선택 | 빈칸 허용, 기본 "" | TBL-04-C06 | `inspection_session.end_note` |

#### 응답

| 칸 | 타입 | null | 컬럼 · KPI ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| 응답 | - | - | - | - | API-03 응답과 같은 칸 (`status` STOPPED, `ended_by`, `ended_at`, `end_note` 채워짐) |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 200 | 가동 중 세션 종료 | 응답 표 | API-04-V01 |
| 409 | 가동 중 세션이 없음 | `{"detail": "가동 중인 검사가 없습니다."}` | API-04-V02 |
| 401 | 토큰 없음 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | API-04-V03 |

다른 줄의 요청 모양은 04 3장 같은 검증 ID.

#### JSON 예시 (API-04-V01)

요청 `POST http://127.0.0.1:8000/api/v1/sessions/stop/`

```json
{
  "end_note": "17시대 검사 실패 1건, 육안 확인 정상"
}
```

응답 200

```json
{
  "id": 1,
  "status": "STOPPED",
  "interval_sec": 60,
  "started_by": 2,
  "started_by_name": "작업자1",
  "started_at": "2026-12-15T19:04:02.986904+09:00",
  "ended_by": 2,
  "ended_by_name": "작업자1",
  "ended_at": "2026-12-15T19:09:24.752423+09:00",
  "end_note": "17시대 검사 실패 1건, 육안 확인 정상"
}
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-005 | 검사 시작·종료·종료 보고 |
| 화면 요소 | SCR-02-E05 | 검사 시작 / 종료 버튼 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-04 | `inspection_session` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-04-S04 | View | `SessionViewSet.stop()` | 본문 검증 → `stop_session()` → 200 | 요청 전체, 응답 전체 |
| API-04-S05 | Serializer | `SessionStopSerializer` | 종료 메모 선택, 빈칸 허용 | `end_note` |
| API-04-S07 | Model | `InspectionSession` | UPDATE: 종료 상태 · 종료자 = 요청자 · 종료 시각 · 메모를 한 번에 | `status`, `ended_by`, `ended_at`, `end_note` |
| API-04-S09 | Serializer | `InspectionSessionSerializer` | 응답 직렬화 (API-03과 같은 칸) | 응답 전체 |

전체 단계 = api개발 03 API-04 `POST /api/v1/sessions/stop/` (API-04-S01 ~ S09)

### API-05 `GET /api/v1/inspection/live/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 작업자 화면 한 장에 필요한 값(세션 · 카메라 · 최신 결과 · 경보 · 오늘 KPI)을 한 번에 본다 |
| 주소 | `GET http://127.0.0.1:8000/api/v1/inspection/live/` |
| 요청자 | 로그인한 사용자 (작업자 · 관리자, 인증개발 03 3장) |
| Auth | Bearer Token = API-02 응답 `access` |
| 먼저 필요한 것 | access 토큰 = API-02 응답 `access` |
| 정상 응답 | 200 |
| API 이름 | 실시간 상태 |
| View · 함수 | `LiveStateAPIView.get()` |
| 요청 Serializer | - |
| 응답 Serializer | `LiveStateSerializer` |
| Service | `build_live_state()` |

#### 요청

본문 · 쿼리 없음

#### 응답

| 칸 | 타입 | null | 컬럼 · KPI ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| `session` | 객체 | 가능 | - | - | 가동 중 세션, 없으면 null, 칸은 API-03 응답과 같음 |
| `cameras[]` | 객체 배열 | - | - | - | 사용 중 카메라 |
| `cameras[].id` | 정수 | - | TBL-02-C01 | `device.id` | ID |
| `cameras[].device_code` | 문자열 | - | TBL-02-C02 | `device.device_code` | 장치코드 |
| `cameras[].device_role` | 문자열 | - | TBL-02-C04 | `device.device_role` | 장치역할, INSPECTION · MONITOR |
| `cameras[].last_seen_at` | 시각 | 가능 | TBL-02-C07 | `device.last_seen_at` | 최종수신일시 |
| `cameras[].last_motion_at` | 시각 | 가능 | TBL-02-C08 | `device.last_motion_at` | 최종움직임일시 |
| `cameras[].motion_started_at` | 시각 | 가능 | TBL-02-C09 | `device.motion_started_at` | 흐름시작일시 |
| `line_flowing` | 참거짓 | - | - | - | 감시 카메라 마지막 움직임이 1분 안이면 true |
| `model_key` | 문자열 | 가능 | TBL-03-C02 | `ai_model.model_key` | 모델키, 사용 중(`is_active` TRUE) 모델, 없으면 null |
| `rule_version` | 문자열 | - | - | - | 판정 규칙 버전 (설정 `RULE_VERSION`) |
| `recent[]` | 객체 배열 | - | - | - | 최신 결과 20건 (검사 실패 줄 포함), 칸은 API-06 목록 `results[]` 응답과 같음 |
| `open_alerts[]` | 객체 배열 | - | - | - | OPEN 경보 최신 순, 칸은 API-09 응답과 같음 |
| `resolved_alerts_today[]` | 객체 배열 | - | - | - | 오늘(한국시간) 해소된 경보, 최근 해소 순 (UNKNOWN 포함), 칸은 API-09 응답과 같음 |
| `kpi` | 객체 | - | - | - | 오늘 KPI |
| `kpi.date` | 날짜 | - | - | - | 오늘 (한국시간) |
| `kpi.total` | 정수 | - | KPI-01 | - | 전체 검사 수, 오늘 검사 결과 수 (촬영 시각 기준) |
| `kpi.ok` | 정수 | - | KPI-02 | - | 정상 수 (AI 기준), AI 판정 OK 수 |
| `kpi.ng` | 정수 | - | KPI-03 | - | 불량 수 (AI 기준), AI 판정 NG 수 |
| `kpi.unknown` | 정수 | - | KPI-04 | - | 판정불가 수, AI 판정 UNKNOWN 수 |
| `kpi.defect_rate` | 실수 | 가능 | KPI-05 | - | 불량률 (AI 기준), 단위 %, 분모 0이면 null |
| `kpi.defect_rate_30m` | 실수 | 가능 | KPI-05 | - | 불량률 (AI 기준), 최근 30분, 단위 %, 분모 0이면 null |
| `kpi.unknown_rate` | 실수 | 가능 | KPI-07 | - | 판정불가율, 단위 %, 분모 0이면 null |
| `kpi.failure_rate` | 실수 | 가능 | KPI-06 | - | 작업 실패율, 단위 %, 회차시각 기준, 분모 0이면 null |
| `kpi.avg_ai_ms` | 정수 | 가능 | KPI-08 | - | 평균 AI 응답시간, 단위 ms, 없으면 null |
| `kpi.review_waiting` | 정수 | - | KPI-16 | - | 재검수 대기, 날짜 무관 |
| `kpi.gap_open` | 참거짓 | - | - | - | OPEN 검사 공백 경보가 있으면 true |
| `kpi.gap_minutes` | 정수 | - | KPI-13 | - | 검사 공백 시간, 단위 분, 경보마다 분 단위 올림 뒤 합계, 진행 중이면 지금까지 |
| `kpi.final_ok` | 정수 | - | KPI-14 | - | 불량률 (최종 기준), 최종 판정 OK 수 |
| `kpi.final_ng` | 정수 | - | KPI-14 | - | 불량률 (최종 기준), 최종 판정 NG 수 |
| `kpi.final_defect_rate` | 실수 | 가능 | KPI-14 | - | 불량률 (최종 기준), 단위 %, 분모(최종 OK + NG) 0이면 null |
| `kpi.correction_count` | 정수 | - | KPI-15 | - | 정정 건수, 정정 시각 기준 |
| `kpi.hourly[]` | 객체 배열 | - | KPI-09 | - | 시간대별 판정 수, 시간대별 1행 |
| `kpi.hourly[].hour` | 정수 | - | KPI-09 | - | 시간대별 판정 수, 시 (한국시간 0~23) |
| `kpi.hourly[].ok` | 정수 | - | KPI-09 | - | 시간대별 판정 수, OK 수 |
| `kpi.hourly[].ng` | 정수 | - | KPI-09 | - | 시간대별 판정 수, NG 수 |
| `kpi.hourly[].unknown` | 정수 | - | KPI-09 | - | 시간대별 판정 수, UNKNOWN 수 |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 200 | 조회 | 응답 표 | API-05-V01 |
| 401 | 토큰 없음 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | API-05-V02 |

다른 줄의 요청 모양은 04 3장 같은 검증 ID.

#### JSON 예시 (API-05-V01)

요청 `GET http://127.0.0.1:8000/api/v1/inspection/live/`

응답 200 (배열은 첫 1행만)

```json
{
  "session": {
    "id": 1,
    "status": "RUNNING",
    "interval_sec": 60,
    "started_by": 2,
    "started_by_name": "작업자1",
    "started_at": "2026-12-15T19:04:02.986904+09:00",
    "ended_by": null,
    "ended_by_name": null,
    "ended_at": null,
    "end_note": ""
  },
  "cameras": [
    {
      "id": 1,
      "device_code": "CAM-01",
      "device_role": "INSPECTION",
      "last_seen_at": "2026-12-15T19:07:02.652363+09:00",
      "last_motion_at": null,
      "motion_started_at": null
    }
  ],
  "line_flowing": false,
  "model_key": null,
  "rule_version": "R1.0",
  "recent": [
    {
      "id": 4,
      "status": "FAILED",
      "scheduled_at": "2026-12-15T19:07:00+09:00",
      "device_code": "CAM-01",
      "event_id": null,
      "captured_at": null,
      "decision": null,
      "final_decision": null,
      "final_source": null,
      "max_confidence": null,
      "detect_count": null,
      "reasons": null,
      "model_version": null,
      "error_message": "FastAPI HTTP 500 x4",
      "retry_count": 3
    }
  ],
  "open_alerts": [
    {
      "id": 1,
      "alert_type": "UNKNOWN",
      "status": "OPEN",
      "device_code": "CAM-01",
      "inference_event": 2,
      "message": "판정불가: 육안 재검수 필요",
      "gap_started_at": null,
      "gap_ended_at": null,
      "created_at": "2026-12-15T19:05:02.533214+09:00",
      "resolved_at": null,
      "resolved_by_name": null,
      "resolve_note": ""
    }
  ],
  "resolved_alerts_today": [],
  "kpi": {
    "date": "2026-12-15",
    "total": 3,
    "ok": 1,
    "ng": 1,
    "unknown": 1,
    "defect_rate": 50.0,
    "defect_rate_30m": 50.0,
    "unknown_rate": 33.3,
    "failure_rate": 25.0,
    "avg_ai_ms": 4,
    "review_waiting": 1,
    "gap_open": false,
    "gap_minutes": 0,
    "final_ok": 1,
    "final_ng": 1,
    "final_defect_rate": 50.0,
    "correction_count": 0,
    "hourly": [
      {
        "hour": 19,
        "ok": 1,
        "ng": 1,
        "unknown": 1
      }
    ]
  }
}
```


#### 연결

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
| 화면 요소 | SCR-02-E02 | 상단 정보 |
| 화면 요소 | SCR-02-E03 | 검사 공백 경보 배너 |
| 화면 요소 | SCR-02-E04 | 검사 상태 |
| 화면 요소 | SCR-02-E06 | 판정 프레임 |
| 화면 요소 | SCR-02-E08 | 최근 판정 목록 |
| 화면 요소 | SCR-02-E09 | 경보 |
| 화면 요소 | SCR-02-E10 | 오늘 KPI |
| 화면 요소 | SCR-05-E02 | 카메라 상태 (2대) |
| 화면 요소 | SCR-05-E03 | 오늘 KPI · 두 기준 |
| 화면 요소 | SCR-05-E04 | 열린 경보 · 수동 해소 |
| 화면 요소 | SCR-05-E05 | 오늘 해소된 경보 |
| 화면 요소 | SCR-06-E06 | 모델 표시 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-02 | `device` |
| 테이블 | TBL-03 | `ai_model` |
| 테이블 | TBL-04 | `inspection_session` |
| 테이블 | TBL-05 | `inspection_job` |
| 테이블 | TBL-07 | `inference_event` |
| 테이블 | TBL-10 | `decision_correction` |
| 테이블 | TBL-11 | `alert` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-05-S04 | View | `LiveStateAPIView.get()` | `build_live_state()` 결과를 직렬화해 200 | 응답 전체 |
| API-05-S05 | Service | `build_live_state()` | 화면에 필요한 값을 한 번에 모음, 규칙 버전은 설정 값 | `rule_version`, `kpi` |
| API-05-S06 | Service | `get_running_session()` | 가동 중 세션 (없으면 null) | `session` |
| API-05-S07 | Model | `Device` | 사용 중 카메라, 감시 카메라 움직임이 1분 안이면 흐르는 중 | `cameras[]`, `line_flowing` |
| API-05-S08 | Model | `AIModel` | 사용 중 모델 1건 (없으면 null) | `model_key` |
| API-05-S09 | Service | `inspection_history()` | 최신 결과 20건 (검사 실패 줄 포함) | `recent[]` |
| API-05-S10 | Model | `Alert` | 열린 경보 최신 순 | `open_alerts[]` |
| API-05-S11 | Model | `Alert` | 오늘 해소된 경보 최근 해소 순 | `resolved_alerts_today[]` |
| API-05-S12 | Service | `today_kpi()` | 오늘(한국시간) 건수 · 평균 AI 응답 시간 · 재검수 대기 · 검사 공백 여부 · 시간대별 건수 | `kpi.date`, `kpi.total`, `kpi.ok`, `kpi.ng`, `kpi.unknown`, `kpi.avg_ai_ms`, `kpi.review_waiting`, `kpi.gap_open`, `kpi.hourly[]`, `kpi.hourly[].hour`, `kpi.hourly[].ok`, `kpi.hourly[].ng`, `kpi.hourly[].unknown` |
| API-05-S13 | Service | `final_decision_fields()` | 오늘 결과의 최종 판정 OK · NG 수 | `kpi.final_ok`, `kpi.final_ng` |
| API-05-S14 | Service | `gap_minutes()` | 오늘 시작한 검사 공백을 경보마다 분 단위로 올려 더함 | `kpi.gap_minutes` |
| API-05-S15 | Service | `correction_list()` | 오늘 정정 건수 | `kpi.correction_count` |
| API-05-S16 | Service | `percent()` | 비율 소수 첫째 자리, 분모 0이면 null | `kpi.defect_rate`, `kpi.defect_rate_30m`, `kpi.unknown_rate`, `kpi.failure_rate`, `kpi.final_defect_rate` |
| API-05-S17 | Serializer | `LiveStateSerializer` | 응답 직렬화 (하위 Serializer 사용) | 응답 전체 |

전체 단계 = api개발 03 API-05 `GET /api/v1/inspection/live/` (API-05-S01 ~ S17)

### API-06 `GET /api/v1/inspections/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 검사 이력을 기간 · 판정으로 걸러 50행씩 본다. 다른 API에 넣을 요청 id · 결과 id를 여기서 찾는다 |
| 주소 | `GET http://127.0.0.1:8000/api/v1/inspections/` |
| 요청자 | 로그인한 사용자 (작업자 · 관리자, 인증개발 03 3장) |
| Auth | Bearer Token = API-02 응답 `access` |
| 먼저 필요한 것 | 검사 결과 = 04 2장 명령(`run_inspection_once`)으로 만든 결과 |
| 정상 응답 | 200 |
| API 이름 | 검사 이력 |
| View · 함수 | `InspectionViewSet.list()` |
| 요청 Serializer | `InspectionHistoryQuerySerializer` |
| 응답 Serializer | `InspectionHistorySerializer` |
| Service | `inspection_history()`, `filter_inspection_history()` |

#### 요청

| 칸 | 위치 | 타입 | 필수 | 규칙 | 컬럼 ID | 테이블.컬럼 |
|---|---|---|---|---|---|---|
| `from` | 쿼리 | 날짜 | 선택 | 회차시각 날짜로 거름 | TBL-05-C05 | `inspection_job.scheduled_at` |
| `to` | 쿼리 | 날짜 | 선택 | 회차시각 날짜로 거름 | TBL-05-C05 | `inspection_job.scheduled_at` |
| `decision` | 쿼리 | 문자열 | 선택 | OK · NG · UNKNOWN: AI 판정으로 거름 | TBL-07-C07 | `inference_event.decision` |
| `decision` | 쿼리 | 문자열 | 선택 | FAILED: 요청 상태 FAILED(검사 실패 줄)로 거름 | TBL-05-C08 | `inspection_job.status` |
| `final` | 쿼리 | 문자열 | 선택 | OK · NG · UNKNOWN, 조회할 때 계산한 최종 판정(`final_decision`)으로 거름 | - | - |
| `page` | 쿼리 | 정수 | 선택 | 페이지 번호, 한 페이지 50행 | - | - |

#### 응답

| 칸 | 타입 | null | 컬럼 · KPI ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| `count` | 정수 | - | - | - | 전체 행 수 |
| `next` | 문자열 | 가능 | - | - | 다음 페이지 주소 |
| `previous` | 문자열 | 가능 | - | - | 이전 페이지 주소 |
| `results[].id` | 정수 | - | TBL-05-C01 | `inspection_job.id` | ID |
| `results[].status` | 문자열 | - | TBL-05-C08 | `inspection_job.status` | 상태, PENDING · RUNNING · SUCCESS · FAILED |
| `results[].scheduled_at` | 시각 | - | TBL-05-C05 | `inspection_job.scheduled_at` | 회차시각 |
| `results[].device_code` | 문자열 | - | TBL-02-C02 | `device.device_code` | 장치코드 |
| `results[].event_id` | 정수 | 가능 | TBL-07-C01 | `inference_event.id` | ID |
| `results[].captured_at` | 시각 | 가능 | TBL-07-C11 | `inference_event.captured_at` | 촬영일시 |
| `results[].decision` | 문자열 | 가능 | TBL-07-C07 | `inference_event.decision` | AI판정 |
| `results[].final_decision` | 문자열 | - | - | - | 최종 판정 = 가장 최근 정정 → 재검수 → AI 판정 (조회할 때 계산) |
| `results[].final_source` | 문자열 | - | - | - | 최종 판정 출처 CORRECTION · REVIEW · AI (조회할 때 계산), 검사 실패 줄은 null |
| `results[].max_confidence` | 실수 | 가능 | TBL-07-C06 | `inference_event.max_confidence` | 최고신뢰도 |
| `results[].detect_count` | 정수 | 가능 | TBL-07-C09 | `inference_event.detect_count` | 검출수 |
| `results[].reasons` | JSON | 가능 | TBL-07-C10 | `inference_event.reasons` | 판정근거, 판정 근거 |
| `results[].model_version` | 문자열 | 가능 | TBL-03-C04 | `ai_model.model_version` | 모델버전 |
| `results[].error_message` | 문자열 | - | TBL-05-C09 | `inspection_job.error_message` | 오류메시지 |
| `results[].retry_count` | 정수 | - | TBL-05-C10 | `inspection_job.retry_count` | 재시도횟수, 재시도 수 (시도 수 − 1) |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 200 | 목록 | 응답 표 | API-06-V01 |
| 200 | `decision=FAILED`: 검사 실패 줄만 | 응답 표 | API-06-V02 |
| 200 | `decision=UNKNOWN&final=UNKNOWN`: 재검수 대기 | 응답 표 | API-06-V03 |
| 400 | 시작일이 종료일보다 늦음 | `{"non_field_errors": ["시작일이 종료일보다 늦습니다."]}` | API-06-V04 |
| 400 | 없는 판정 값 | `{"decision": ["\"BAD\"은 유효하지 않은 선택입니다."]}` | API-06-V05 |
| 404 | 없는 페이지 | `{"detail": "페이지가 유효하지 않습니다."}` | API-06-V06 |
| 401 | 토큰 없음 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | API-06-V09 |
| 401 | Basic 인증 헤더 (Bearer 아님) | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | API-06-V12 |
| 301 | 주소 끝 "/" 빠짐 (GET) | 본문 없음 (끝에 "/"를 붙인 주소로 다시 요청하라는 응답) | API-06-V13 |

다른 줄의 요청 모양은 04 3장 같은 검증 ID.

#### JSON 예시 (API-06-V01)

요청 `GET http://127.0.0.1:8000/api/v1/inspections/`

응답 200 (배열은 첫 1행만)

```json
{
  "count": 4,
  "next": null,
  "previous": null,
  "results": [
    {
      "id": 4,
      "status": "FAILED",
      "scheduled_at": "2026-12-15T19:07:00+09:00",
      "device_code": "CAM-01",
      "event_id": null,
      "captured_at": null,
      "decision": null,
      "final_decision": null,
      "final_source": null,
      "max_confidence": null,
      "detect_count": null,
      "reasons": null,
      "model_version": null,
      "error_message": "FastAPI HTTP 500 x4",
      "retry_count": 3
    }
  ]
}
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-010 | 실시간 판정 표시 |
| 기능 | F-014 | 육안 재검수 기록 |
| 기능 | F-015 | 실패 분리·재시도 |
| 기능 | F-017 | 검사 이력 조회 |
| 화면 요소 | SCR-02-E06 | 판정 프레임 |
| 화면 요소 | SCR-02-E07 | 판정 상세 |
| 화면 요소 | SCR-03-1-E02 | 필터 |
| 화면 요소 | SCR-03-1-E03 | 검사 결과 목록 |
| 화면 요소 | SCR-03-3-E01 | 검사 실패 줄 |
| 화면 요소 | SCR-03-3-E02 | AI 판정 필터 |
| 화면 요소 | SCR-03-3-E03 | 실패 상세 |
| 화면 요소 | SCR-04-E02 | 재검수 대기 목록 |
| 화면 요소 | SCR-05-E07 | 실패 현황 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-02 | `device` |
| 테이블 | TBL-03 | `ai_model` |
| 테이블 | TBL-05 | `inspection_job` |
| 테이블 | TBL-07 | `inference_event` |
| 테이블 | TBL-10 | `decision_correction` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-06-S04 | View | `ListModelMixin.list()` (`InspectionViewSet`이 물려받음) | 거른 이력 → 페이지 나누기 → 직렬화 → 200 | 응답 전체 |
| API-06-S06 | Serializer | `InspectionHistoryQuerySerializer` | 조건 칸 검사, 시작일이 종료일보다 늦으면 400 | `from`, `to`, `decision`, `final` |
| API-06-S07 | Service | `inspection_history()` | 검사 성공 · 실패 요청을 최신 회차 순으로 | `results[].id`, `results[].status`, `results[].scheduled_at` |
| API-06-S08 | Service | `final_decision_fields()` | 최종 판정 = 최근 정정 → 재검수 → AI 판정, 출처를 함께 (검사 실패 줄은 null) | `results[].final_decision`, `results[].final_source` |
| API-06-S09 | Service | `filter_inspection_history()` | 기간(회차시각 날짜) · AI 판정(FAILED = 검사 실패 줄) · 최종 판정으로 거름 | `from`, `to`, `decision`, `final` |
| API-06-S10 | View | `HistoryPagination` | 한 페이지 50행 | `page`, `count`, `next`, `previous` |
| API-06-S11 | Serializer | `InspectionHistorySerializer` | 목록 한 줄 직렬화, 결과 · 카메라 · 모델 칸은 연결 행에서 읽음 | `results[].device_code`, `results[].event_id`, `results[].captured_at`, `results[].decision`, `results[].max_confidence`, `results[].detect_count`, `results[].reasons`, `results[].model_version`, `results[].error_message`, `results[].retry_count` |

전체 단계 = api개발 03 API-06 `GET /api/v1/inspections/` (API-06-S01 ~ S11)

### API-06 `GET /api/v1/inspections/{id}/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 검사 요청 1건의 결과 · 이물 · 재검수 · 정정 · AI 호출 시도를 본다 |
| 주소 | `GET http://127.0.0.1:8000/api/v1/inspections/{id}/` |
| 요청자 | 로그인한 사용자 (작업자 · 관리자, 인증개발 03 3장) |
| Auth | Bearer Token = API-02 응답 `access` |
| 먼저 필요한 것 | 경로 `{id}` = API-06 목록 응답 `results[].id` (요청 id) |
| 정상 응답 | 200 |
| API 이름 | 검사 이력 상세 |
| View · 함수 | `InspectionViewSet.retrieve()` |
| 요청 Serializer | - |
| 응답 Serializer | `InspectionDetailSerializer` |
| Service | `inspection_detail_history()` |

#### 요청

| 칸 | 위치 | 타입 | 필수 | 규칙 | 컬럼 ID | 테이블.컬럼 |
|---|---|---|---|---|---|---|
| `id` | 경로 | 정수 | 필수 | 검사 요청 id | TBL-05-C01 | `inspection_job.id` |

#### 응답

| 칸 | 타입 | null | 컬럼 · KPI ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| `id` | 정수 | - | TBL-05-C01 | `inspection_job.id` | ID |
| `status` | 문자열 | - | TBL-05-C08 | `inspection_job.status` | 상태, PENDING · RUNNING · SUCCESS · FAILED |
| `scheduled_at` | 시각 | - | TBL-05-C05 | `inspection_job.scheduled_at` | 회차시각 |
| `device_code` | 문자열 | - | TBL-02-C02 | `device.device_code` | 장치코드 |
| `event_id` | 정수 | 가능 | TBL-07-C01 | `inference_event.id` | ID |
| `captured_at` | 시각 | 가능 | TBL-07-C11 | `inference_event.captured_at` | 촬영일시 |
| `decision` | 문자열 | 가능 | TBL-07-C07 | `inference_event.decision` | AI판정 |
| `final_decision` | 문자열 | - | - | - | 최종 판정 = 가장 최근 정정 → 재검수 → AI 판정 (조회할 때 계산) |
| `final_source` | 문자열 | - | - | - | 최종 판정 출처 CORRECTION · REVIEW · AI (조회할 때 계산), 검사 실패 줄은 null |
| `max_confidence` | 실수 | 가능 | TBL-07-C06 | `inference_event.max_confidence` | 최고신뢰도 |
| `detect_count` | 정수 | 가능 | TBL-07-C09 | `inference_event.detect_count` | 검출수 |
| `reasons` | JSON | 가능 | TBL-07-C10 | `inference_event.reasons` | 판정근거, 판정 근거 |
| `model_version` | 문자열 | 가능 | TBL-03-C04 | `ai_model.model_version` | 모델버전 |
| `error_message` | 문자열 | - | TBL-05-C09 | `inspection_job.error_message` | 오류메시지 |
| `retry_count` | 정수 | - | TBL-05-C10 | `inspection_job.retry_count` | 재시도횟수, 재시도 수 (시도 수 − 1) |
| `request_key` | UUIDField | - | TBL-05-C04 | `inspection_job.request_key` | 요청키 |
| `frame_ref` | 문자열 | 가능 | TBL-07-C04 | `inference_event.frame_ref` | 프레임경로. 사진 주소 = `http://127.0.0.1:8000/media/{frame_ref}` (DEBUG 개발 서버, 토큰 없이) |
| `predicted_label` | 문자열 | 가능 | TBL-07-C05 | `inference_event.predicted_label` | 예측라벨 |
| `rule_version` | 문자열 | 가능 | TBL-07-C08 | `inference_event.rule_version` | 판정규칙버전 |
| `recorded_at` | 시각 | 가능 | TBL-07-C12 | `inference_event.recorded_at` | 기록일시 |
| `detections[]` | 객체 배열 | 가능 | - | - | 이물 목록 (0.3 이상 박스) |
| `detections[].id` | 정수 | - | TBL-08-C01 | `detection_result.id` | ID |
| `detections[].class_id` | 정수 | - | TBL-08-C03 | `detection_result.class_id` | 클래스ID |
| `detections[].class_name` | 문자열 | - | TBL-08-C04 | `detection_result.class_name` | 이물종류 |
| `detections[].box_confidence` | 실수 | - | TBL-08-C05 | `detection_result.box_confidence` | 박스신뢰도 |
| `detections[].bbox` | JSON | - | TBL-08-C06 | `detection_result.bbox` | 박스좌표 |
| `review` | 객체 | 가능 | - | - | 재검수, 없으면 null, 칸은 API-07 응답과 같음 |
| `corrections[]` | 객체 배열 | 가능 | - | - | 정정 이력 (오래된 순), 칸은 API-08 응답과 같음 |
| `finished_at` | 시각 | 가능 | TBL-05-C14 | `inspection_job.finished_at` | 완료일시 |
| `attempts[]` | 객체 배열 | 가능 | - | - | AI 호출 시도 (시도 번호 순), 호출 전에 멈춘 요청은 빈 배열 |
| `attempts[].attempt_no` | 정수 | - | TBL-06-C03 | `raw_inference_log.attempt_no` | 시도번호 |
| `attempts[].http_status` | 정수 | 가능 | TBL-06-C06 | `raw_inference_log.http_status` | HTTP상태코드, 타임아웃 · 연결 실패면 null |
| `attempts[].requested_at` | 시각 | - | TBL-06-C07 | `raw_inference_log.requested_at` | 요청일시 |
| `attempts[].received_at` | 시각 | - | TBL-06-C08 | `raw_inference_log.received_at` | 수신일시 |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 200 | 상세 | 응답 표 | API-06-V07 |
| 200 | 정정 뒤 상세: `final_decision`이 정정 값 | 응답 표 | API-06-V10 |
| 200 | 검사 실패 상세: `attempts` 시도 4줄 | 응답 표 | API-06-V11 |
| 404 | 없는 요청, PENDING·RUNNING 요청 | `{"detail": "No InspectionJob matches the given query."}` | API-06-V08 |
| 401 | 토큰 없음 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | 인증개발 07 4장 |

다른 줄의 요청 모양은 04 3장 같은 검증 ID.

#### JSON 예시 (API-06-V07)

요청 `GET http://127.0.0.1:8000/api/v1/inspections/3/`

응답 200 (배열은 첫 1행만)

```json
{
  "id": 3,
  "status": "SUCCESS",
  "scheduled_at": "2026-12-15T19:06:00+09:00",
  "device_code": "CAM-01",
  "event_id": 3,
  "captured_at": "2026-12-15T19:06:02+09:00",
  "decision": "NG",
  "final_decision": "NG",
  "final_source": "AI",
  "max_confidence": 0.91,
  "detect_count": 1,
  "reasons": [
    "foreign_object:plastic_stone_metal:0.91"
  ],
  "model_version": "mock",
  "error_message": "",
  "retry_count": 0,
  "request_key": "fd82cb2d-c54b-5fc9-b7cd-5564988318fc",
  "frame_ref": "frames/2026/12/15/190602.jpg",
  "predicted_label": "foreign_object",
  "rule_version": "R1.0",
  "recorded_at": "2026-12-15T19:06:02.551643+09:00",
  "detections": [
    {
      "id": 1,
      "class_id": 1,
      "class_name": "plastic_stone_metal",
      "box_confidence": 0.91,
      "bbox": [
        120
      ]
    }
  ],
  "review": null,
  "corrections": [],
  "finished_at": "2026-12-15T19:06:02.551265+09:00",
  "attempts": [
    {
      "attempt_no": 1,
      "http_status": 200,
      "requested_at": "2026-12-15T19:06:02.543576+09:00",
      "received_at": "2026-12-15T19:06:02.547580+09:00"
    }
  ]
}
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-010 | 실시간 판정 표시 |
| 기능 | F-014 | 육안 재검수 기록 |
| 기능 | F-015 | 실패 분리·재시도 |
| 기능 | F-017 | 검사 이력 조회 |
| 화면 요소 | SCR-02-E06 | 판정 프레임 |
| 화면 요소 | SCR-02-E07 | 판정 상세 |
| 화면 요소 | SCR-03-1-E02 | 필터 |
| 화면 요소 | SCR-03-1-E03 | 검사 결과 목록 |
| 화면 요소 | SCR-03-3-E01 | 검사 실패 줄 |
| 화면 요소 | SCR-03-3-E02 | AI 판정 필터 |
| 화면 요소 | SCR-03-3-E03 | 실패 상세 |
| 화면 요소 | SCR-04-E02 | 재검수 대기 목록 |
| 화면 요소 | SCR-05-E07 | 실패 현황 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-02 | `device` |
| 테이블 | TBL-03 | `ai_model` |
| 테이블 | TBL-05 | `inspection_job` |
| 테이블 | TBL-06 | `raw_inference_log` |
| 테이블 | TBL-07 | `inference_event` |
| 테이블 | TBL-08 | `detection_result` |
| 테이블 | TBL-10 | `decision_correction` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-06-S15 | View | `RetrieveModelMixin.retrieve()` (`InspectionViewSet`이 물려받음) | 경로 `id`로 1건 → 직렬화 → 200 | `id`, 응답 전체 |
| API-06-S17 | Service | `inspection_detail_history()` | 이력(최종 판정 · 출처 포함)에 이물 · 정정 · AI 호출 시도를 미리 읽음, 대기 · 처리 중 요청은 404 | `id`, `final_decision`, `final_source` |
| API-06-S18 | Model | `DetectionResult` | 이물 목록 id 순 | `detections[]` |
| API-06-S19 | Model | `DecisionCorrection` | 정정 이력 정정 시각 순 | `corrections[]` |
| API-06-S20 | Model | `RawInferenceLog` | AI 호출 시도 시도 번호 순 (요청 · 응답 본문은 읽지 않음) | `attempts[]` |
| API-06-S21 | Serializer | `InspectionDetailSerializer` | 상세 직렬화, 결과 칸은 결과 행에서 · 하위 Serializer 사용 | 응답 전체, `review`, `detections[].id`, `detections[].class_id`, `detections[].class_name`, `detections[].box_confidence`, `detections[].bbox` |
| API-06-S22 | Serializer | `InferenceAttemptSerializer` | 시도 한 줄, 타임아웃 · 연결 실패면 `http_status` null | `attempts[].attempt_no`, `attempts[].http_status`, `attempts[].requested_at`, `attempts[].received_at` |

전체 단계 = api개발 03 API-06 `GET /api/v1/inspections/{id}/` (API-06-S12 ~ S22)

### API-07 `POST /api/v1/reviews/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 판정불가(UNKNOWN) 결과 1건에 육안으로 본 OK · NG를 남긴다. `manual_review` 1행이 생기고, 같은 결과의 열린 판정불가 경보가 자동 해소된다 |
| 주소 | `POST http://127.0.0.1:8000/api/v1/reviews/` |
| 요청자 | 로그인한 사용자 (작업자 · 관리자, 인증개발 03 3장) |
| Auth | Bearer Token = API-02 응답 `access` |
| 먼저 필요한 것 | 본문 `inference_event` = API-06 목록 응답 `results[].event_id` (결과 id, 요청 id 아님) |
| 먼저 필요한 것 | 아직 재검수 안 한 판정불가 결과 = API-06 `GET http://127.0.0.1:8000/api/v1/inspections/?decision=UNKNOWN&final=UNKNOWN` |
| 정상 응답 | 201 |
| API 이름 | 육안 재검수 저장 |
| View · 함수 | `ReviewViewSet.create()` |
| 요청 Serializer | `ReviewCreateSerializer` |
| 응답 Serializer | `ManualReviewSerializer` |
| Service | `create_review()` |

#### 요청

| 칸 | 위치 | 타입 | 필수 | 규칙 | 컬럼 ID | 테이블.컬럼 |
|---|---|---|---|---|---|---|
| `inference_event` | 본문 | 정수 | 필수 | 있는 InferenceEvent id | TBL-09-C02 | `manual_review.inference_event_id` |
| `review_decision` | 본문 | 문자열 | 필수 | OK · NG | TBL-09-C04 | `manual_review.review_decision` |
| `note` | 본문 | 문자열 | 선택 | 빈칸 허용 | TBL-09-C05 | `manual_review.note` |

#### 응답

| 칸 | 타입 | null | 컬럼 · KPI ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| `id` | 정수 | - | TBL-09-C01 | `manual_review.id` | ID |
| `inference_event` | 정수 | - | TBL-09-C02 | `manual_review.inference_event_id` | 검사결과ID |
| `review_decision` | 문자열 | - | TBL-09-C04 | `manual_review.review_decision` | 재검수판정, OK · NG |
| `note` | 문자열 | - | TBL-09-C05 | `manual_review.note` | 비고 |
| `reviewer` | 정수 | - | TBL-09-C03 | `manual_review.reviewer_id` | 재검수자ID |
| `reviewer_name` | 문자열 | - | TBL-01-C04 | `accounts_user.full_name` | 성명 |
| `reviewed_at` | 시각 | - | TBL-09-C06 | `manual_review.reviewed_at` | 검수일시 |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 201 | UNKNOWN 결과 재검수, 같은 결과의 OPEN UNKNOWN 경보 자동 해소 | 응답 표 | API-07-V04 |
| 400 | AI 판정이 UNKNOWN이 아닌 결과 | `{"inference_event": ["판정불가(UNKNOWN) 결과만 재검수할 수 있습니다."]}` | API-07-V01 |
| 400 | 재검수 판정 빠짐 | `{"review_decision": ["이 필드는 필수 항목입니다."]}` | API-07-V02 |
| 400 | 없는 결과 | `{"inference_event": ["유효하지 않은 pk \"99999\" - 객체가 존재하지 않습니다."]}` | API-07-V03 |
| 409 | 이미 재검수한 결과 | `{"detail": "이미 재검수한 결과입니다."}` | API-07-V05 |
| 401 | 토큰 없음 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | API-07-V06 |
| 415 | JSON 아닌 본문 (`text/plain`) | `{"detail": "요청된 \"text/plain\"가 지원되지 않는 미디어 형태입니다."}` | API-07-V07 |

다른 줄의 요청 모양은 04 3장 같은 검증 ID.

#### JSON 예시 (API-07-V04)

요청 `POST http://127.0.0.1:8000/api/v1/reviews/`

```json
{
  "inference_event": 2,
  "review_decision": "OK",
  "note": "흐림, 육안 정상"
}
```

응답 201

```json
{
  "id": 1,
  "inference_event": 2,
  "review_decision": "OK",
  "note": "흐림, 육안 정상",
  "reviewer": 2,
  "reviewer_name": "작업자1",
  "reviewed_at": "2026-12-15T19:07:09.986220+09:00"
}
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-014 | 육안 재검수 기록 |
| 화면 요소 | SCR-04-E07 | 저장 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-07 | `inference_event` |
| 테이블 | TBL-09 | `manual_review` |
| 테이블 | TBL-11 | `alert` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-07-S04 | View | `ReviewViewSet.create()` | 본문 검증 → `create_review()` → 201 | 요청 전체 |
| API-07-S06 | Serializer | `ReviewCreateSerializer` | 요청 칸 3개 검사, 결과당 1건 검사는 끄고 Service에서 409 | `inference_event`, `review_decision`, `note` |
| API-07-S07 | Serializer | `ReviewCreateSerializer.validate_inference_event()` | AI 판정 UNKNOWN 결과만 통과, 아니면 400 | `inference_event` |
| API-07-S08 | Service | `create_review()` | 재검수자 = 요청자, 검수 시각 = 지금으로 INSERT, 같은 결과의 열린 판정불가 경보 자동 해소. 이미 있으면 409 | `reviewer`, `reviewed_at` |
| API-07-S09 | Model | `ManualReview` | 1행 INSERT | `id` |
| API-07-S13 | Serializer | `ManualReviewSerializer` | 응답 직렬화, 재검수자 성명을 붙임 | 응답 전체, `reviewer_name` |

전체 단계 = api개발 03 API-07 `POST /api/v1/reviews/` (API-07-S01 ~ S13)

### API-08 `POST /api/v1/inspections/{id}/corrections/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 검사 결과 1건의 최종 판정을 OK ↔ NG로 바꾼다. `decision_correction` 1행이 추가되고 앞의 정정 행은 남는다 |
| 주소 | `POST http://127.0.0.1:8000/api/v1/inspections/{id}/corrections/` |
| 요청자 | 관리자만 (작업자 403, 인증개발 03 3장) |
| Auth | Bearer Token = API-02 응답 `access` (관리자 계정으로 로그인) |
| 먼저 필요한 것 | 경로 `{id}` = API-06 목록 응답 `results[].id` (요청 id) |
| 먼저 필요한 것 | 결과가 있는 요청 = API-06 목록 같은 줄 `results[].event_id`가 null 아님 (검사 실패 줄은 400, API-08-V04) |
| 먼저 필요한 것 | 판정불가 결과는 API-07 재검수를 먼저 (안 하면 400, API-08-V01) |
| 정상 응답 | 201 |
| API 이름 | 판정 정정 |
| View · 함수 | `InspectionViewSet.corrections()` |
| 요청 Serializer | `CorrectionCreateSerializer` |
| 응답 Serializer | `DecisionCorrectionSerializer` |
| Service | `create_correction()` |

#### 요청

| 칸 | 위치 | 타입 | 필수 | 규칙 | 컬럼 ID | 테이블.컬럼 |
|---|---|---|---|---|---|---|
| `id` | 경로 | 정수 | 필수 | 검사 요청 id | TBL-05-C01 | `inspection_job.id` |
| `after_decision` | 본문 | 문자열 | 필수 | OK · NG | TBL-10-C05 | `decision_correction.after_decision` |
| `correction_reason` | 본문 | 문자열 | 필수 | 최대 255자, 빈칸 불가 | TBL-10-C06 | `decision_correction.correction_reason` |

#### 응답

| 칸 | 타입 | null | 컬럼 · KPI ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| `id` | 정수 | - | TBL-10-C01 | `decision_correction.id` | ID |
| `inference_event` | 정수 | - | TBL-10-C02 | `decision_correction.inference_event_id` | 검사결과ID |
| `before_decision` | 문자열 | - | TBL-10-C04 | `decision_correction.before_decision` | 정정전판정, OK · NG |
| `after_decision` | 문자열 | - | TBL-10-C05 | `decision_correction.after_decision` | 정정후판정, OK · NG |
| `correction_reason` | 문자열 | - | TBL-10-C06 | `decision_correction.correction_reason` | 정정사유 |
| `corrected_by` | 정수 | - | TBL-10-C03 | `decision_correction.corrected_by_id` | 정정자ID |
| `corrected_by_name` | 문자열 | - | TBL-01-C04 | `accounts_user.full_name` | 성명 |
| `corrected_at` | 시각 | - | TBL-10-C07 | `decision_correction.corrected_at` | 정정일시 |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 201 | 정정 1줄 추가 (정정 전 판정 = 정정 직전 최종 판정) | 응답 표 | API-08-V02 |
| 400 | 정정 전 판정이 UNKNOWN (재검수 전) | `{"detail": "판정불가 결과는 먼저 재검수해야 정정할 수 있습니다."}` | API-08-V01 |
| 400 | 정정 전과 같은 판정 | `{"detail": "정정 전과 같은 판정입니다."}` | API-08-V03 |
| 400 | 검사 결과가 없는 요청 (검사 실패) | `{"detail": "검사 결과가 없는 요청(검사 실패)은 정정할 수 없습니다."}` | API-08-V04 |
| 400 | 사유 빠짐 | `{"correction_reason": ["이 필드는 필수 항목입니다."]}` | API-08-V05 |
| 403 | 작업자 | `{"detail": "관리자만 사용할 수 있습니다."}` | API-08-V06 |
| 404 | 없는 요청 | `{"detail": "No InspectionJob matches the given query."}` | API-08-V07 |
| 401 | 토큰 없음 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | API-08-V08 |

다른 줄의 요청 모양은 04 3장 같은 검증 ID.

#### JSON 예시 (API-08-V02)

요청 `POST http://127.0.0.1:8000/api/v1/inspections/1/corrections/`

```json
{
  "after_decision": "NG",
  "correction_reason": "사진에 비닐 조각 보임"
}
```

응답 201

```json
{
  "id": 1,
  "inference_event": 1,
  "before_decision": "OK",
  "after_decision": "NG",
  "correction_reason": "사진에 비닐 조각 보임",
  "corrected_by": 1,
  "corrected_by_name": "관리자1",
  "corrected_at": "2026-12-15T19:07:10.003869+09:00"
}
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-023 | 판정 정정 |
| 화면 요소 | SCR-03-2-E06 | 정정 저장 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-05 | `inspection_job` |
| 테이블 | TBL-07 | `inference_event` |
| 테이블 | TBL-10 | `decision_correction` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-08-S04 | View | `InspectionViewSet.corrections()` | 경로 `id`의 요청 1건(없으면 404) → 본문 검증 → `create_correction()` → 201 | `id`, 요청 전체 |
| API-08-S05 | Serializer | `CorrectionCreateSerializer` | 바꿀 판정(OK · NG) · 사유 필수 | `after_decision`, `correction_reason` |
| API-08-S06 | Service | `create_correction()` | 결과 없음(검사 실패) · 정정 전 UNKNOWN · 정정 전과 같은 판정이면 400, 정정자 = 요청자 | `inference_event`, `corrected_by` |
| API-08-S07 | Service | `current_final_decision()` | 정정 전 판정 = 최근 정정 → 재검수 → AI 판정 | `before_decision` |
| API-08-S08 | Model | `DecisionCorrection` | 1행 INSERT (AI 판정 · 재검수는 고치지 않음) | `id`, `corrected_at` |
| API-08-S10 | Serializer | `DecisionCorrectionSerializer` | 응답 직렬화, 정정자 성명을 붙임 | 응답 전체, `corrected_by_name` |

전체 단계 = api개발 03 API-08 `POST /api/v1/inspections/{id}/corrections/` (API-08-S01 ~ S10)

### API-09 `POST /api/v1/alerts/{id}/resolve/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 열린 경보(검사 공백 · 감시 카메라)를 사유와 함께 닫는다. 판정불가 경보는 API-07 재검수로만 닫힌다 |
| 주소 | `POST http://127.0.0.1:8000/api/v1/alerts/{id}/resolve/` |
| 요청자 | 관리자만 (작업자 403, 인증개발 03 3장) |
| Auth | Bearer Token = API-02 응답 `access` (관리자 계정으로 로그인) |
| 먼저 필요한 것 | 경로 `{id}` = API-05 응답 `open_alerts[].id` (경보 id) |
| 정상 응답 | 200 |
| API 이름 | 경보 수동 해소 |
| View · 함수 | `AlertViewSet.resolve()` |
| 요청 Serializer | `AlertResolveSerializer` |
| 응답 Serializer | `AlertSerializer` |
| Service | `resolve_alert()` |

#### 요청

| 칸 | 위치 | 타입 | 필수 | 규칙 | 컬럼 ID | 테이블.컬럼 |
|---|---|---|---|---|---|---|
| `id` | 경로 | 정수 | 필수 | 경보 id | TBL-11-C01 | `alert.id` |
| `resolve_note` | 본문 | 문자열 | 필수 | 최대 255자, 빈칸 불가 | TBL-11-C08 | `alert.resolve_note` |

#### 응답

| 칸 | 타입 | null | 컬럼 · KPI ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| `id` | 정수 | - | TBL-11-C01 | `alert.id` | ID |
| `alert_type` | 문자열 | - | TBL-11-C05 | `alert.alert_type` | 경보종류, UNKNOWN · INSPECTION_GAP · MONITOR_CHECK · MONITOR_OFFLINE |
| `status` | 문자열 | - | TBL-11-C07 | `alert.status` | 상태, OPEN · RESOLVED |
| `device_code` | 문자열 | - | TBL-02-C02 | `device.device_code` | 장치코드 |
| `inference_event` | 정수 | 가능 | TBL-11-C02 | `alert.inference_event_id` | 검사결과ID |
| `message` | 문자열 | - | TBL-11-C06 | `alert.message` | 메시지 |
| `gap_started_at` | 시각 | 가능 | TBL-11-C09 | `alert.gap_started_at` | 공백시작일시 |
| `gap_ended_at` | 시각 | 가능 | TBL-11-C10 | `alert.gap_ended_at` | 공백종료일시 |
| `created_at` | 시각 | - | TBL-11-C11 | `alert.created_at` | 생성일시 |
| `resolved_at` | 시각 | 가능 | TBL-11-C12 | `alert.resolved_at` | 해소일시 |
| `resolved_by_name` | 문자열 | 가능 | TBL-01-C04 | `accounts_user.full_name` | 성명 |
| `resolve_note` | 문자열 | - | TBL-11-C08 | `alert.resolve_note` | 해소사유 |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 200 | OPEN 경보 해소 | 응답 표 | API-09-V02 |
| 200 | 이미 해소된 경보: 바꾸지 않고 그대로 | 응답 표 | API-09-V03 |
| 400 | 사유 빠짐 | `{"resolve_note": ["해소 사유를 입력하세요."]}` | API-09-V01 |
| 400 | UNKNOWN 경보 (재검수로만 해소) | `{"detail": "판정불가 경보는 재검수로만 해소할 수 있습니다."}` | API-09-V04 |
| 403 | 작업자 | `{"detail": "관리자만 사용할 수 있습니다."}` | API-09-V05 |
| 404 | 없는 경보 | `{"detail": "No Alert matches the given query."}` | API-09-V06 |
| 401 | 토큰 없음 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | API-09-V07 |

다른 줄의 요청 모양은 04 3장 같은 검증 ID.

#### JSON 예시 (API-09-V02)

요청 `POST http://127.0.0.1:8000/api/v1/alerts/2/resolve/`

```json
{
  "resolve_note": "렌즈 가림 치움"
}
```

응답 200

```json
{
  "id": 2,
  "alert_type": "MONITOR_CHECK",
  "status": "RESOLVED",
  "device_code": "MON-01",
  "inference_event": null,
  "message": "감시 카메라 점검: 움직임 5분 없음",
  "gap_started_at": null,
  "gap_ended_at": null,
  "created_at": "2026-12-15T19:09:24.473004+09:00",
  "resolved_at": "2026-12-15T19:09:24.630221+09:00",
  "resolved_by_name": "관리자1",
  "resolve_note": "렌즈 가림 치움"
}
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-013 | 경보 해소 |
| 화면 요소 | SCR-05-E04 | 열린 경보 · 수동 해소 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-02 | `device` |
| 테이블 | TBL-11 | `alert` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-09-S05 | View | `AlertViewSet.resolve()` | 경로 `id`의 경보 1건(없으면 404) → 본문 검증 → `resolve_alert()` → 200 | `id`, 요청 전체 |
| API-09-S06 | Serializer | `AlertResolveSerializer` | 해소 사유 필수, 빈칸이면 400 | `resolve_note` |
| API-09-S07 | Service | `resolve_alert()` | UNKNOWN 경보는 400(재검수로만 해소), 이미 해소됐으면 그대로 | `alert_type`, `status` |
| API-09-S08 | Service | `manual_gap_ended_at()` | 검사 공백 끝 = 감시 카메라 마지막 움직임과 해소 시각 중 이른 값 (공백 시작보다 이르면 공백 시작) | `gap_ended_at` |
| API-09-S09 | Model | `Alert` | UPDATE: 해소 상태 · 해소자 = 요청자 · 사유 · 해소 시각 · 공백 끝 | `status`, `resolve_note`, `resolved_at`, `gap_ended_at` |
| API-09-S11 | Serializer | `AlertSerializer` | 응답 직렬화, 카메라 코드 · 해소자 성명을 붙임 | 응답 전체, `device_code`, `resolved_by_name` |

전체 단계 = api개발 03 API-09 `POST /api/v1/alerts/{id}/resolve/` (API-09-S01 ~ S11)

### API-13 `GET /api/v1/devices/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 등록된 카메라 전체와 최신 수신 · 움직임 시각을 본다 |
| 주소 | `GET http://127.0.0.1:8000/api/v1/devices/` |
| 요청자 | 관리자만 (작업자 403, 인증개발 03 3장) |
| Auth | Bearer Token = API-02 응답 `access` (관리자 계정으로 로그인) |
| 먼저 필요한 것 | 관리자 access 토큰 = API-02 응답 `access` |
| 정상 응답 | 200 |
| API 이름 | 카메라 목록 |
| View · 함수 | `DeviceViewSet.list()` |
| 요청 Serializer | - |
| 응답 Serializer | `DeviceSerializer` |
| Service | - |

#### 요청

본문 · 쿼리 없음

#### 응답

| 칸 | 타입 | null | 컬럼 · KPI ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| `[]` | 객체 배열 | - | - | - | 역할 → 사용 중 먼저 → 장치코드 순, 페이지 없음 |
| `[].id` | 정수 | - | TBL-02-C01 | `device.id` | ID |
| `[].device_code` | 문자열 | - | TBL-02-C02 | `device.device_code` | 장치코드 |
| `[].device_name` | 문자열 | - | TBL-02-C03 | `device.device_name` | 장치명 |
| `[].device_role` | 문자열 | - | TBL-02-C04 | `device.device_role` | 장치역할, INSPECTION · MONITOR |
| `[].device_type` | 문자열 | - | TBL-02-C05 | `device.device_type` | 장치종류, MOCK · USB · JETSON |
| `[].is_active` | 참거짓 | - | TBL-02-C06 | `device.is_active` | 사용여부 |
| `[].last_seen_at` | 시각 | 가능 | TBL-02-C07 | `device.last_seen_at` | 최종수신일시 |
| `[].last_motion_at` | 시각 | 가능 | TBL-02-C08 | `device.last_motion_at` | 최종움직임일시 |
| `[].motion_started_at` | 시각 | 가능 | TBL-02-C09 | `device.motion_started_at` | 흐름시작일시 |
| `[].created_at` | 시각 | - | TBL-02-C10 | `device.created_at` | 생성일시 |
| `[].updated_at` | 시각 | - | TBL-02-C11 | `device.updated_at` | 수정일시 |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 200 | 목록 | 응답 표 | API-13-V01 |
| 403 | 작업자 | `{"detail": "관리자만 사용할 수 있습니다."}` | API-13-V02 |
| 401 | 토큰 없음 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | API-13-V03 |

다른 줄의 요청 모양은 04 3장 같은 검증 ID.

#### JSON 예시 (API-13-V01)

요청 `GET http://127.0.0.1:8000/api/v1/devices/`

응답 200 (배열은 첫 1행만)

```json
[
  {
    "id": 1,
    "device_code": "CAM-01",
    "device_name": "검사 카메라 1",
    "device_role": "INSPECTION",
    "device_type": "MOCK",
    "is_active": true,
    "last_seen_at": null,
    "last_motion_at": null,
    "motion_started_at": null,
    "created_at": "2026-12-15T19:04:02.900589+09:00",
    "updated_at": "2026-12-15T19:04:02.900609+09:00"
  }
]
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-003 | 카메라 관리·연결 확인 |
| 기능 | F-021 | 감시 카메라 흐름 판단 |
| 화면 요소 | SCR-06-E01 | 카메라 목록 |
| 화면 요소 | SCR-06-E03 | 감시 카메라 상세 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-02 | `device` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-13-S05 | View | `ListModelMixin.list()` (`DeviceViewSet`이 물려받음) | 목록 → 직렬화 → 200 (페이지 없음) | 응답 전체 |
| API-13-S06 | Model | `Device` | 역할 → 사용 중 먼저 → 장치코드 순 | `[]` |
| API-13-S07 | Serializer | `DeviceSerializer` | 목록 직렬화 (최신 값 3개 포함) | `[].id`, `[].device_code`, `[].device_name`, `[].device_role`, `[].device_type`, `[].is_active`, `[].last_seen_at`, `[].last_motion_at`, `[].motion_started_at`, `[].created_at`, `[].updated_at` |

전체 단계 = api개발 03 API-13 `GET /api/v1/devices/` (API-13-S01 ~ S07)

### API-14 `POST /api/v1/devices/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 카메라 1대를 등록한다. 같은 역할 사용 중 카메라는 1대만 |
| 주소 | `POST http://127.0.0.1:8000/api/v1/devices/` |
| 요청자 | 관리자만 (작업자 403, 인증개발 03 3장) |
| Auth | Bearer Token = API-02 응답 `access` (관리자 계정으로 로그인) |
| 먼저 필요한 것 | 같은 역할 사용 중 카메라 = API-13 응답 `[].device_role` · `[].is_active` (있으면 사용 중지로 등록) |
| 정상 응답 | 201 |
| API 이름 | 카메라 등록 |
| View · 함수 | `DeviceViewSet.create()` |
| 요청 Serializer | `DeviceSerializer` |
| 응답 Serializer | `DeviceSerializer` |
| Service | `create_device()` |

#### 요청

| 칸 | 위치 | 타입 | 필수 | 규칙 | 컬럼 ID | 테이블.컬럼 |
|---|---|---|---|---|---|---|
| `device_code` | 본문 | 문자열 | 필수 | 최대 30자, 빈칸 불가 | TBL-02-C02 | `device.device_code` |
| `device_name` | 본문 | 문자열 | 필수 | 최대 50자, 빈칸 불가 | TBL-02-C03 | `device.device_name` |
| `device_role` | 본문 | 문자열 | 필수 | INSPECTION · MONITOR | TBL-02-C04 | `device.device_role` |
| `device_type` | 본문 | 문자열 | 필수 | MOCK · USB · JETSON | TBL-02-C05 | `device.device_type` |
| `is_active` | 본문 | 참거짓 | 선택 | 생략하면 false (모델 기본값) | TBL-02-C06 | `device.is_active` |

#### 응답

| 칸 | 타입 | null | 컬럼 · KPI ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| 응답 | - | - | - | - | API-13 한 줄과 같은 칸 |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 201 | 사용 중으로 등록 | 응답 표 | API-14-V01 |
| 201 | 사용 중지로 등록 (같은 역할 사용 중 카메라가 있어도 됨) | 응답 표 | API-14-V04 |
| 201 | 다른 역할(감시 카메라) 사용 중으로 등록 | 응답 표 | API-14-V05 |
| 400 | 장치코드 중복 | `{"device_code": ["카메라 장치의 장치코드은/는 이미 존재합니다."]}` | API-14-V02 |
| 409 | 같은 역할 사용 중 카메라가 있는데 사용 중으로 등록 | `{"detail": "사용 중인 카메라(CAM-01)가 있습니다. 먼저 기존 카메라를 사용 중지하세요."}` | API-14-V03 |
| 403 | 작업자 | `{"detail": "관리자만 사용할 수 있습니다."}` | API-14-V06 |
| 401 | 토큰 없음 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | API-14-V07 |

다른 줄의 요청 모양은 04 3장 같은 검증 ID.

#### JSON 예시 (API-14-V01)

요청 `POST http://127.0.0.1:8000/api/v1/devices/`

```json
{
  "device_code": "CAM-01",
  "device_name": "검사 카메라 1",
  "device_role": "INSPECTION",
  "device_type": "MOCK",
  "is_active": true
}
```

응답 201

```json
{
  "id": 1,
  "device_code": "CAM-01",
  "device_name": "검사 카메라 1",
  "device_role": "INSPECTION",
  "device_type": "MOCK",
  "is_active": true,
  "last_seen_at": null,
  "last_motion_at": null,
  "motion_started_at": null,
  "created_at": "2026-12-15T19:04:02.900589+09:00",
  "updated_at": "2026-12-15T19:04:02.900609+09:00"
}
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-003 | 카메라 관리·연결 확인 |
| 화면 요소 | SCR-06-E07 | 카메라 등록 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-02 | `device` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-14-S05 | View | `DeviceViewSet.create()` | 본문 검증 → `create_device()` → 201 | 요청 전체 |
| API-14-S06 | Serializer | `DeviceSerializer` | 요청 칸 5개 검사 (최신 값 3개는 읽기 전용), 장치코드 중복은 400 | `device_code`, `device_name`, `device_role`, `device_type`, `is_active` |
| API-14-S07 | Service | `create_device()` | 사용 중으로 등록할 때만 역할 검사 후 INSERT | `is_active` |
| API-14-S08 | Service | `check_active_role()` | 같은 역할 사용 중 카메라가 있으면 409 | `device_role`, `is_active` |
| API-14-S10 | Serializer | `DeviceSerializer` | 응답 직렬화 (API-13 한 줄과 같은 칸) | 응답 전체 |

전체 단계 = api개발 03 API-14 `POST /api/v1/devices/` (API-14-S01 ~ S10)

### API-15 `PATCH /api/v1/devices/{id}/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 카메라 이름을 바꾸거나 사용 중 · 사용 중지를 바꾼다 |
| 주소 | `PATCH http://127.0.0.1:8000/api/v1/devices/{id}/` |
| 요청자 | 관리자만 (작업자 403, 인증개발 03 3장) |
| Auth | Bearer Token = API-02 응답 `access` (관리자 계정으로 로그인) |
| 먼저 필요한 것 | 경로 `{id}` = API-13 응답 `[].id` (카메라 id) |
| 정상 응답 | 200 |
| API 이름 | 이름 변경, 사용 중 지정·사용 중지 |
| View · 함수 | `DeviceViewSet.partial_update()` |
| 요청 Serializer | `DeviceUpdateSerializer` |
| 응답 Serializer | `DeviceSerializer` |
| Service | `update_device()` |

#### 요청

| 칸 | 위치 | 타입 | 필수 | 규칙 | 컬럼 ID | 테이블.컬럼 |
|---|---|---|---|---|---|---|
| `id` | 경로 | 정수 | 필수 | 카메라 id | TBL-02-C01 | `device.id` |
| `device_name` | 본문 | 문자열 | 선택 | 최대 50자, 빈칸 불가 | TBL-02-C03 | `device.device_name` |
| `is_active` | 본문 | 참거짓 | 선택 | - | TBL-02-C06 | `device.is_active` |

#### 응답

| 칸 | 타입 | null | 컬럼 · KPI ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| 응답 | - | - | - | - | API-13 한 줄과 같은 칸 |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 200 | 이름 변경 | 응답 표 | API-15-V01 |
| 200 | 바꾸지 않는 칸(`device_role` 등)은 무시 | 응답 표 | API-15-V03 |
| 409 | 같은 역할 사용 중 카메라가 있는데 사용 중으로 | `{"detail": "사용 중인 카메라(CAM-01)가 있습니다. 먼저 기존 카메라를 사용 중지하세요."}` | API-15-V02 |
| 404 | 없는 카메라 | `{"detail": "No Device matches the given query."}` | API-15-V04 |
| 403 | 작업자 | `{"detail": "관리자만 사용할 수 있습니다."}` | API-15-V05 |
| 401 | 토큰 없음 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | 인증개발 07 4장 |

다른 줄의 요청 모양은 04 3장 같은 검증 ID.

#### JSON 예시 (API-15-V01)

요청 `PATCH http://127.0.0.1:8000/api/v1/devices/2/`

```json
{
  "device_name": "검사 카메라 예비"
}
```

응답 200

```json
{
  "id": 2,
  "device_code": "CAM-02",
  "device_name": "검사 카메라 예비",
  "device_role": "INSPECTION",
  "device_type": "MOCK",
  "is_active": false,
  "last_seen_at": null,
  "last_motion_at": null,
  "motion_started_at": null,
  "created_at": "2026-12-15T19:04:02.921317+09:00",
  "updated_at": "2026-12-15T19:04:02.943931+09:00"
}
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-003 | 카메라 관리·연결 확인 |
| 화면 요소 | SCR-06-E02 | 사용 중지 / 사용 중 지정 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-02 | `device` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-15-S05 | View | `DeviceViewSet.partial_update()` | 경로 `id`의 카메라 1건(없으면 404) → 본문 검증 → `update_device()` → 200 | `id`, 요청 전체 |
| API-15-S06 | Serializer | `DeviceUpdateSerializer` | 이름 · 사용 여부만 받음 (다른 칸은 무시) | `device_name`, `is_active` |
| API-15-S07 | Service | `update_device()` | 사용 중지 → 사용 중일 때만 역할 검사 후 UPDATE | `is_active` |
| API-15-S08 | Service | `check_active_role()` | 자기 자신을 뺀 같은 역할 사용 중 카메라가 있으면 409 | `is_active` |
| API-15-S10 | Serializer | `DeviceSerializer` | 응답 직렬화 (API-13 한 줄과 같은 칸) | 응답 전체 |

전체 단계 = api개발 03 API-15 `PATCH /api/v1/devices/{id}/` (API-15-S01 ~ S10)

### API-16 `GET /api/v1/devices/{id}/alerts/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 카메라 1대의 최근 경보 이력(판정불가 제외)을 본다 |
| 주소 | `GET http://127.0.0.1:8000/api/v1/devices/{id}/alerts/` |
| 요청자 | 관리자만 (작업자 403, 인증개발 03 3장) |
| Auth | Bearer Token = API-02 응답 `access` (관리자 계정으로 로그인) |
| 먼저 필요한 것 | 경로 `{id}` = API-13 응답 `[].id` (카메라 id) |
| 정상 응답 | 200 |
| API 이름 | 카메라 경보 이력 |
| View · 함수 | `DeviceViewSet.alerts()` |
| 요청 Serializer | `DeviceAlertQuerySerializer` |
| 응답 Serializer | `DeviceAlertSerializer` |
| Service | - |

#### 요청

| 칸 | 위치 | 타입 | 필수 | 규칙 | 컬럼 ID | 테이블.컬럼 |
|---|---|---|---|---|---|---|
| `id` | 경로 | 정수 | 필수 | 카메라 id | TBL-02-C01 | `device.id` |
| `days` | 쿼리 | 정수 | 선택 | 1~30, 기본 7 | - | - |

#### 응답

| 칸 | 타입 | null | 컬럼 · KPI ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| `[]` | 객체 배열 | - | - | - | UNKNOWN 제외, 최근 `days`일, 최신 순 |
| `[].id` | 정수 | - | TBL-11-C01 | `alert.id` | ID |
| `[].alert_type` | 문자열 | - | TBL-11-C05 | `alert.alert_type` | 경보종류, UNKNOWN · INSPECTION_GAP · MONITOR_CHECK · MONITOR_OFFLINE |
| `[].status` | 문자열 | - | TBL-11-C07 | `alert.status` | 상태, OPEN · RESOLVED |
| `[].message` | 문자열 | - | TBL-11-C06 | `alert.message` | 메시지 |
| `[].gap_started_at` | 시각 | 가능 | TBL-11-C09 | `alert.gap_started_at` | 공백시작일시 |
| `[].gap_ended_at` | 시각 | 가능 | TBL-11-C10 | `alert.gap_ended_at` | 공백종료일시 |
| `[].created_at` | 시각 | - | TBL-11-C11 | `alert.created_at` | 생성일시 |
| `[].resolved_at` | 시각 | 가능 | TBL-11-C12 | `alert.resolved_at` | 해소일시 |
| `[].resolved_by_name` | 문자열 | 가능 | TBL-01-C04 | `accounts_user.full_name` | 성명 |
| `[].resolve_note` | 문자열 | - | TBL-11-C08 | `alert.resolve_note` | 해소사유 |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 200 | 경보 이력 | 응답 표 | API-16-V01 |
| 400 | `days` 범위 밖 | `{"days": ["이 값이 30보다 작거나 같은지 확인하세요."]}` | API-16-V02 |
| 404 | 없는 카메라 | `{"detail": "No Device matches the given query."}` | API-16-V03 |
| 403 | 작업자 | `{"detail": "관리자만 사용할 수 있습니다."}` | API-16-V04 |
| 401 | 토큰 없음 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | 인증개발 07 4장 |
| 405 | 없는 Method (POST) | `{"detail": "메서드 \"POST\"는 허용되지 않습니다."}` | API-16-V05 |

다른 줄의 요청 모양은 04 3장 같은 검증 ID.

#### JSON 예시 (API-16-V01)

요청 `GET http://127.0.0.1:8000/api/v1/devices/3/alerts/`

응답 200

```json
[
  {
    "id": 2,
    "alert_type": "MONITOR_CHECK",
    "status": "RESOLVED",
    "message": "감시 카메라 점검: 움직임 5분 없음",
    "gap_started_at": null,
    "gap_ended_at": null,
    "created_at": "2026-12-15T19:09:24.473004+09:00",
    "resolved_at": "2026-12-15T19:09:24.630221+09:00",
    "resolved_by_name": "관리자1",
    "resolve_note": "렌즈 가림 치움"
  }
]
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-003 | 카메라 관리·연결 확인 |
| 화면 요소 | SCR-06-E04 | 카메라 경보 이력 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-02 | `device` |
| 테이블 | TBL-11 | `alert` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-16-S05 | View | `DeviceViewSet.alerts()` | 경로 `id`의 카메라 1건(없으면 404) → 조건 검사 → 경보 조회 → 200 | `id`, 응답 전체 |
| API-16-S06 | Serializer | `DeviceAlertQuerySerializer` | `days` 1~30, 기본 7, 범위 밖이면 400 | `days` |
| API-16-S07 | Model | `Alert` | 그 카메라 경보 중 UNKNOWN 제외, 최근 `days`일, 최신 순 | `[]` |
| API-16-S08 | Serializer | `DeviceAlertSerializer` | 경보 이력 직렬화, 해소자 성명을 붙임 | `[].id`, `[].alert_type`, `[].status`, `[].message`, `[].gap_started_at`, `[].gap_ended_at`, `[].created_at`, `[].resolved_at`, `[].resolved_by_name`, `[].resolve_note` |

전체 단계 = api개발 03 API-16 `GET /api/v1/devices/{id}/alerts/` (API-16-S01 ~ S08)

### API-19 `GET /api/v1/reviews/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 그날 재검수 목록과 지금 최종 판정을 본다 |
| 주소 | `GET http://127.0.0.1:8000/api/v1/reviews/` |
| 요청자 | 로그인한 사용자 (작업자 · 관리자, 인증개발 03 3장) |
| Auth | Bearer Token = API-02 응답 `access` |
| 먼저 필요한 것 | 재검수 = API-07로 남긴 재검수 |
| 정상 응답 | 200 |
| API 이름 | 재검수 목록 |
| View · 함수 | `ReviewViewSet.list()` |
| 요청 Serializer | `ReviewListQuerySerializer` |
| 응답 Serializer | `ReviewListSerializer` |
| Service | `review_list()`, `final_decision_fields()` |

#### 요청

| 칸 | 위치 | 타입 | 필수 | 규칙 | 컬럼 ID | 테이블.컬럼 |
|---|---|---|---|---|---|---|
| `date` | 쿼리 | 날짜 | 선택 | YYYY-MM-DD, 없으면 오늘. 한국시간 재검수 시각 날짜로 거름 | TBL-09-C06 | `manual_review.reviewed_at` |

#### 응답

| 칸 | 타입 | null | 컬럼 · KPI ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| `[]` | 객체 배열 | - | - | - | 한 줄 = 재검수 1건, 최근 재검수 순, 페이지 없음 |
| `[].id` | 정수 | - | TBL-09-C01 | `manual_review.id` | ID |
| `[].job_id` | 정수 | - | TBL-07-C02 | `inference_event.job_id` | 요청ID, 검사 요청 id (상세 · 정정 주소) |
| `[].event_id` | 정수 | - | TBL-09-C02 | `manual_review.inference_event_id` | 검사결과ID, 검사 결과 id |
| `[].captured_at` | 시각 | - | TBL-07-C11 | `inference_event.captured_at` | 촬영일시 |
| `[].device_code` | 문자열 | - | TBL-02-C02 | `device.device_code` | 장치코드 |
| `[].review_decision` | 문자열 | - | TBL-09-C04 | `manual_review.review_decision` | 재검수판정, OK · NG |
| `[].note` | 문자열 | - | TBL-09-C05 | `manual_review.note` | 비고 |
| `[].reviewer_name` | 문자열 | - | TBL-01-C04 | `accounts_user.full_name` | 성명 |
| `[].reviewed_at` | 시각 | - | TBL-09-C06 | `manual_review.reviewed_at` | 검수일시 |
| `[].final_decision` | 문자열 | - | - | - | 최종 판정 OK · NG (재검수 뒤 정정이 있으면 정정 판정, 조회할 때 계산) |
| `[].final_source` | 문자열 | - | - | - | 최종 판정 출처 REVIEW · CORRECTION (조회할 때 계산, 정정을 짝수 번 해 판정이 같아져도 CORRECTION) |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 200 | 오늘 재검수 목록 | 응답 표 | API-19-V01 |
| 200 | 재검수가 없는 날: 빈 배열 | 응답 표 | API-19-V02 |
| 400 | 날짜 형식 오류 | `{"date": ["Date의 포멧이 잘못되었습니다. 이 형식들 중 한가지를 사용하세요: YYYY-MM-DD."]}` | API-19-V03 |
| 401 | 토큰 없음 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | API-19-V04 |

다른 줄의 요청 모양은 04 3장 같은 검증 ID.

#### JSON 예시 (API-19-V01)

요청 `GET http://127.0.0.1:8000/api/v1/reviews/`

응답 200

```json
[
  {
    "id": 1,
    "job_id": 2,
    "event_id": 2,
    "captured_at": "2026-12-15T19:05:02+09:00",
    "device_code": "CAM-01",
    "review_decision": "OK",
    "note": "흐림, 육안 정상",
    "reviewer_name": "작업자1",
    "reviewed_at": "2026-12-15T19:07:09.986220+09:00",
    "final_decision": "OK",
    "final_source": "REVIEW"
  }
]
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-014 | 육안 재검수 기록 |
| 화면 요소 | SCR-04-E08 | 오늘 처리한 재검수 |
| 화면 요소 | SCR-05-E06 | 재검수 · 정정 확인 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-02 | `device` |
| 테이블 | TBL-07 | `inference_event` |
| 테이블 | TBL-09 | `manual_review` |
| 테이블 | TBL-10 | `decision_correction` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-19-S04 | View | `ListModelMixin.list()` (`ReviewViewSet`이 물려받음) | 목록 → 직렬화 → 200 (페이지 없음) | 응답 전체 |
| API-19-S06 | Serializer | `ReviewListQuerySerializer` | `date` 선택, 형식이 틀리면 400 | `date` |
| API-19-S07 | Service | `review_list()` | 그날(없으면 오늘, 한국시간 재검수 시각 날짜) 재검수를 최근 순으로 | `date`, `[]` |
| API-19-S08 | Service | `final_decision_fields()` | 행마다 최종 판정과 출처 (재검수 뒤 정정이 있으면 정정 판정) | `[].final_decision`, `[].final_source` |
| API-19-S10 | Serializer | `ReviewListSerializer` | 목록 한 줄 직렬화, 결과 · 요청 · 카메라 칸은 연결 행에서 읽음 | `[].id`, `[].job_id`, `[].event_id`, `[].captured_at`, `[].device_code`, `[].review_decision`, `[].note`, `[].reviewer_name`, `[].reviewed_at` |

전체 단계 = api개발 03 API-19 `GET /api/v1/reviews/` (API-19-S01 ~ S10)

### API-20 `GET /api/v1/corrections/`

| 항목 | 내용 |
|---|---|
| 하는 일 | 그날 정정 이력을 본다 |
| 주소 | `GET http://127.0.0.1:8000/api/v1/corrections/` |
| 요청자 | 관리자만 (작업자 403, 인증개발 03 3장) |
| Auth | Bearer Token = API-02 응답 `access` (관리자 계정으로 로그인) |
| 먼저 필요한 것 | 정정 = API-08로 남긴 정정 |
| 정상 응답 | 200 |
| API 이름 | 정정 이력 |
| View · 함수 | `CorrectionViewSet.list()` |
| 요청 Serializer | `CorrectionListQuerySerializer` |
| 응답 Serializer | `CorrectionListSerializer` |
| Service | `correction_list()` |

#### 요청

| 칸 | 위치 | 타입 | 필수 | 규칙 | 컬럼 ID | 테이블.컬럼 |
|---|---|---|---|---|---|---|
| `date` | 쿼리 | 날짜 | 선택 | YYYY-MM-DD, 없으면 오늘. 한국시간 정정 시각 날짜로 거름 | TBL-10-C07 | `decision_correction.corrected_at` |

#### 응답

| 칸 | 타입 | null | 컬럼 · KPI ID | 테이블.컬럼 | 논리명 · 값 |
|---|---|---|---|---|---|
| `[]` | 객체 배열 | - | - | - | 한 줄 = 정정 1건, 최근 정정 순, 페이지 없음 |
| `[].id` | 정수 | - | TBL-10-C01 | `decision_correction.id` | ID |
| `[].job_id` | 정수 | - | TBL-07-C02 | `inference_event.job_id` | 요청ID, 검사 요청 id (상세 주소) |
| `[].event_id` | 정수 | - | TBL-10-C02 | `decision_correction.inference_event_id` | 검사결과ID, 검사 결과 id |
| `[].captured_at` | 시각 | - | TBL-07-C11 | `inference_event.captured_at` | 촬영일시 |
| `[].before_decision` | 문자열 | - | TBL-10-C04 | `decision_correction.before_decision` | 정정전판정, OK · NG |
| `[].after_decision` | 문자열 | - | TBL-10-C05 | `decision_correction.after_decision` | 정정후판정, OK · NG |
| `[].correction_reason` | 문자열 | - | TBL-10-C06 | `decision_correction.correction_reason` | 정정사유 |
| `[].corrected_by_name` | 문자열 | - | TBL-01-C04 | `accounts_user.full_name` | 성명 |
| `[].corrected_at` | 시각 | - | TBL-10-C07 | `decision_correction.corrected_at` | 정정일시 |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 200 | 오늘 정정 이력 | 응답 표 | API-20-V01 |
| 400 | 날짜 형식 오류 | `{"date": ["Date의 포멧이 잘못되었습니다. 이 형식들 중 한가지를 사용하세요: YYYY-MM-DD."]}` | API-20-V02 |
| 403 | 작업자 | `{"detail": "관리자만 사용할 수 있습니다."}` | API-20-V03 |
| 401 | 토큰 없음 | `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` | API-20-V04 |

다른 줄의 요청 모양은 04 3장 같은 검증 ID.

#### JSON 예시 (API-20-V01)

요청 `GET http://127.0.0.1:8000/api/v1/corrections/`

응답 200

```json
[
  {
    "id": 1,
    "job_id": 1,
    "event_id": 1,
    "captured_at": "2026-12-15T19:04:03+09:00",
    "before_decision": "OK",
    "after_decision": "NG",
    "correction_reason": "사진에 비닐 조각 보임",
    "corrected_by_name": "관리자1",
    "corrected_at": "2026-12-15T19:07:10.003869+09:00"
  }
]
```


#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-023 | 판정 정정 |
| 화면 요소 | SCR-05-E06 | 재검수 · 정정 확인 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-07 | `inference_event` |
| 테이블 | TBL-10 | `decision_correction` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| API-20-S04 | View | `ListModelMixin.list()` (`CorrectionViewSet`이 물려받음) | 목록 → 직렬화 → 200 (페이지 없음) | 응답 전체 |
| API-20-S06 | Serializer | `CorrectionListQuerySerializer` | `date` 선택, 형식이 틀리면 400 | `date` |
| API-20-S07 | Service | `correction_list()` | 그날(없으면 오늘, 한국시간 정정 시각 날짜) 정정을 최근 순으로, 같은 결과를 두 번 정정하면 2줄 | `date`, `[]` |
| API-20-S08 | Serializer | `CorrectionListSerializer` | 목록 한 줄 직렬화, 결과 · 요청 칸은 연결 행에서 읽음 | `[].id`, `[].job_id`, `[].event_id`, `[].captured_at`, `[].before_decision`, `[].after_decision`, `[].correction_reason`, `[].corrected_by_name`, `[].corrected_at` |

전체 단계 = api개발 03 API-20 `GET /api/v1/corrections/` (API-20-S01 ~ S08)
