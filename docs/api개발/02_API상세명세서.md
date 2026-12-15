# 02. API 상세 명세서

| 항목 | 내용 |
|---|---|
| 시스템 | 김치 배추 검사 플랫폼 (kimchi-inspection-platform) |
| 기준 | 구현 코드 main `b902256` · 설계 기준선 v1.9 |
| 작성자 | Sung Hyung Lee |
| 작성일 | 2026-12-15 |

## 1. 공통

| 항목 | 내용 |
|---|---|
| 대상 | 업무 API (인증 API-01 · 02 · 17 · 18은 인증개발 02. 인증 API 명세서) |
| 연결 | 칸 → 컬럼: `컬럼 ID` = db설계 07 테이블 명세서, `테이블.컬럼` = 물리명. KPI ID = db설계 05 KPI 정의서 |
| 인증 헤더 | `Authorization: Bearer <access 토큰>` |
| 요청 본문 | JSON (`Content-Type: application/json`) |
| 시각 | ISO 8601, 한국시간 `+09:00` (예: `2026-12-15T10:59:51.010925+09:00`) |
| 입력 오류 본문 | `{"칸 이름": ["문구"]}` |
| 그 밖의 오류 본문 | `{"detail": "문구"}` |
| 401 | 토큰 없음: `{"detail": "자격 인증 데이터가 제공되지 않았습니다."}` |
| 403 | 관리자 API에 작업자 토큰: `{"detail": "관리자만 사용할 수 있습니다."}` |

## 2. API 상세

### API-03 `POST /api/v1/sessions/start/`

| 항목 | 내용 |
|---|---|
| API 이름 | 검사 시작 |
| View · 함수 | `SessionViewSet.start()` |
| 요청 Serializer | - |
| 응답 Serializer | `InspectionSessionSerializer` |
| Service | `start_session()` |

#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-005 | 검사 시작·종료·종료 보고 |
| 화면 요소 | SCR-02-E05 | 검사 시작 / 종료 버튼 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-04 | `inspection_session` |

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

#### JSON 예시 (API-03-V01)

요청 `POST /api/v1/sessions/start/`

응답 201

```json
{
  "id": 1,
  "status": "RUNNING",
  "interval_sec": 60,
  "started_by": 2,
  "started_by_name": "작업자1",
  "started_at": "2026-12-15T10:59:51.010925+09:00",
  "ended_by": null,
  "ended_by_name": null,
  "ended_at": null,
  "end_note": ""
}
```


### API-04 `POST /api/v1/sessions/stop/`

| 항목 | 내용 |
|---|---|
| API 이름 | 검사 종료 · 종료 보고 |
| View · 함수 | `SessionViewSet.stop()` |
| 요청 Serializer | `SessionStopSerializer` |
| 응답 Serializer | `InspectionSessionSerializer` |
| Service | `stop_session()` |

#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-005 | 검사 시작·종료·종료 보고 |
| 화면 요소 | SCR-02-E05 | 검사 시작 / 종료 버튼 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-04 | `inspection_session` |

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

#### JSON 예시 (API-04-V01)

요청 `POST /api/v1/sessions/stop/`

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
  "started_at": "2026-12-15T10:59:51.010925+09:00",
  "ended_by": 2,
  "ended_by_name": "작업자1",
  "ended_at": "2026-12-15T11:05:12.761448+09:00",
  "end_note": "17시대 검사 실패 1건, 육안 확인 정상"
}
```


### API-05 `GET /api/v1/inspection/live/`

| 항목 | 내용 |
|---|---|
| API 이름 | 실시간 상태 |
| View · 함수 | `LiveStateAPIView.get()` |
| 요청 Serializer | - |
| 응답 Serializer | `LiveStateSerializer` |
| Service | `build_live_state()` |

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

#### JSON 예시 (API-05-V01)

요청 `GET /api/v1/inspection/live/`

응답 200 (배열은 첫 1행만)

```json
{
  "session": {
    "id": 1,
    "status": "RUNNING",
    "interval_sec": 60,
    "started_by": 2,
    "started_by_name": "작업자1",
    "started_at": "2026-12-15T10:59:51.010925+09:00",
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
      "last_seen_at": "2026-12-15T11:02:02.578969+09:00",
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
      "scheduled_at": "2026-12-15T11:02:00+09:00",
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
      "created_at": "2026-12-15T11:00:02.402116+09:00",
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
        "hour": 10,
        "ok": 1,
        "ng": 0,
        "unknown": 0
      }
    ]
  }
}
```


### API-06 `GET /api/v1/inspections/`

| 항목 | 내용 |
|---|---|
| API 이름 | 검사 이력 |
| View · 함수 | `InspectionViewSet.list()` |
| 요청 Serializer | `InspectionHistoryQuerySerializer` |
| 응답 Serializer | `InspectionHistorySerializer` |
| Service | `inspection_history()`, `filter_inspection_history()` |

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

#### JSON 예시 (API-06-V01)

요청 `GET /api/v1/inspections/`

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
      "scheduled_at": "2026-12-15T11:02:00+09:00",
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


### API-06 `GET /api/v1/inspections/{id}/`

| 항목 | 내용 |
|---|---|
| API 이름 | 검사 이력 상세 |
| View · 함수 | `InspectionViewSet.retrieve()` |
| 요청 Serializer | - |
| 응답 Serializer | `InspectionDetailSerializer` |
| Service | `inspection_detail_history()` |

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
| `frame_ref` | 문자열 | 가능 | TBL-07-C04 | `inference_event.frame_ref` | 프레임경로 |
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

#### JSON 예시 (API-06-V07)

요청 `GET /api/v1/inspections/3/`

응답 200 (배열은 첫 1행만)

```json
{
  "id": 3,
  "status": "SUCCESS",
  "scheduled_at": "2026-12-15T11:01:00+09:00",
  "device_code": "CAM-01",
  "event_id": 3,
  "captured_at": "2026-12-15T11:01:02+09:00",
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
  "request_key": "bfc17f73-6c7f-5f2f-b9a4-f2d00793a2d3",
  "frame_ref": "frames/2026/12/15/110102.jpg",
  "predicted_label": "foreign_object",
  "rule_version": "R1.0",
  "recorded_at": "2026-12-15T11:01:02.768419+09:00",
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
  "finished_at": "2026-12-15T11:01:02.768163+09:00",
  "attempts": [
    {
      "attempt_no": 1,
      "http_status": 200,
      "requested_at": "2026-12-15T11:01:02.760665+09:00",
      "received_at": "2026-12-15T11:01:02.764522+09:00"
    }
  ]
}
```


### API-07 `POST /api/v1/reviews/`

| 항목 | 내용 |
|---|---|
| API 이름 | 육안 재검수 저장 |
| View · 함수 | `ReviewViewSet.create()` |
| 요청 Serializer | `ReviewCreateSerializer` |
| 응답 Serializer | `ManualReviewSerializer` |
| Service | `create_review()` |

#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-014 | 육안 재검수 기록 |
| 화면 요소 | SCR-04-E07 | 저장 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-07 | `inference_event` |
| 테이블 | TBL-09 | `manual_review` |
| 테이블 | TBL-11 | `alert` |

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

#### JSON 예시 (API-07-V04)

요청 `POST /api/v1/reviews/`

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
  "reviewed_at": "2026-12-15T11:02:09.864322+09:00"
}
```


### API-08 `POST /api/v1/inspections/{id}/corrections/`

| 항목 | 내용 |
|---|---|
| API 이름 | 판정 정정 |
| View · 함수 | `InspectionViewSet.corrections()` |
| 요청 Serializer | `CorrectionCreateSerializer` |
| 응답 Serializer | `DecisionCorrectionSerializer` |
| Service | `create_correction()` |

#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-023 | 판정 정정 |
| 화면 요소 | SCR-03-2-E06 | 정정 저장 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-05 | `inspection_job` |
| 테이블 | TBL-07 | `inference_event` |
| 테이블 | TBL-10 | `decision_correction` |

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

#### JSON 예시 (API-08-V02)

요청 `POST /api/v1/inspections/1/corrections/`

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
  "corrected_at": "2026-12-15T11:02:09.883838+09:00"
}
```


### API-09 `POST /api/v1/alerts/{id}/resolve/`

| 항목 | 내용 |
|---|---|
| API 이름 | 경보 수동 해소 |
| View · 함수 | `AlertViewSet.resolve()` |
| 요청 Serializer | `AlertResolveSerializer` |
| 응답 Serializer | `AlertSerializer` |
| Service | `resolve_alert()` |

#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-013 | 경보 해소 |
| 화면 요소 | SCR-05-E04 | 열린 경보 · 수동 해소 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-02 | `device` |
| 테이블 | TBL-11 | `alert` |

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

#### JSON 예시 (API-09-V02)

요청 `POST /api/v1/alerts/2/resolve/`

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
  "created_at": "2026-12-15T11:05:12.573209+09:00",
  "resolved_at": "2026-12-15T11:05:12.719152+09:00",
  "resolved_by_name": "관리자1",
  "resolve_note": "렌즈 가림 치움"
}
```


### API-13 `GET /api/v1/devices/`

| 항목 | 내용 |
|---|---|
| API 이름 | 카메라 목록 |
| View · 함수 | `DeviceViewSet.list()` |
| 요청 Serializer | - |
| 응답 Serializer | `DeviceSerializer` |
| Service | - |

#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-003 | 카메라 관리·연결 확인 |
| 기능 | F-021 | 감시 카메라 흐름 판단 |
| 화면 요소 | SCR-06-E01 | 카메라 목록 |
| 화면 요소 | SCR-06-E03 | 감시 카메라 상세 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-02 | `device` |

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

#### JSON 예시 (API-13-V01)

요청 `GET /api/v1/devices/`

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
    "created_at": "2026-12-15T10:59:50.925623+09:00",
    "updated_at": "2026-12-15T10:59:50.925646+09:00"
  }
]
```


### API-14 `POST /api/v1/devices/`

| 항목 | 내용 |
|---|---|
| API 이름 | 카메라 등록 |
| View · 함수 | `DeviceViewSet.create()` |
| 요청 Serializer | `DeviceSerializer` |
| 응답 Serializer | `DeviceSerializer` |
| Service | `create_device()` |

#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-003 | 카메라 관리·연결 확인 |
| 화면 요소 | SCR-06-E07 | 카메라 등록 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-02 | `device` |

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

#### JSON 예시 (API-14-V01)

요청 `POST /api/v1/devices/`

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
  "created_at": "2026-12-15T10:59:50.925623+09:00",
  "updated_at": "2026-12-15T10:59:50.925646+09:00"
}
```


### API-15 `PATCH /api/v1/devices/{id}/`

| 항목 | 내용 |
|---|---|
| API 이름 | 이름 변경, 사용 중 지정·사용 중지 |
| View · 함수 | `DeviceViewSet.partial_update()` |
| 요청 Serializer | `DeviceUpdateSerializer` |
| 응답 Serializer | `DeviceSerializer` |
| Service | `update_device()` |

#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-003 | 카메라 관리·연결 확인 |
| 화면 요소 | SCR-06-E02 | 사용 중지 / 사용 중 지정 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-02 | `device` |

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

#### JSON 예시 (API-15-V01)

요청 `PATCH /api/v1/devices/2/`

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
  "created_at": "2026-12-15T10:59:50.950012+09:00",
  "updated_at": "2026-12-15T10:59:50.971624+09:00"
}
```


### API-16 `GET /api/v1/devices/{id}/alerts/`

| 항목 | 내용 |
|---|---|
| API 이름 | 카메라 경보 이력 |
| View · 함수 | `DeviceViewSet.alerts()` |
| 요청 Serializer | `DeviceAlertQuerySerializer` |
| 응답 Serializer | `DeviceAlertSerializer` |
| Service | - |

#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-003 | 카메라 관리·연결 확인 |
| 화면 요소 | SCR-06-E04 | 카메라 경보 이력 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-02 | `device` |
| 테이블 | TBL-11 | `alert` |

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

#### JSON 예시 (API-16-V01)

요청 `GET /api/v1/devices/3/alerts/`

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
    "created_at": "2026-12-15T11:05:12.573209+09:00",
    "resolved_at": "2026-12-15T11:05:12.719152+09:00",
    "resolved_by_name": "관리자1",
    "resolve_note": "렌즈 가림 치움"
  }
]
```


### API-19 `GET /api/v1/reviews/`

| 항목 | 내용 |
|---|---|
| API 이름 | 재검수 목록 |
| View · 함수 | `ReviewViewSet.list()` |
| 요청 Serializer | `ReviewListQuerySerializer` |
| 응답 Serializer | `ReviewListSerializer` |
| Service | `review_list()`, `final_decision_fields()` |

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

#### JSON 예시 (API-19-V01)

요청 `GET /api/v1/reviews/`

응답 200

```json
[
  {
    "id": 1,
    "job_id": 2,
    "event_id": 2,
    "captured_at": "2026-12-15T11:00:02+09:00",
    "device_code": "CAM-01",
    "review_decision": "OK",
    "note": "흐림, 육안 정상",
    "reviewer_name": "작업자1",
    "reviewed_at": "2026-12-15T11:02:09.864322+09:00",
    "final_decision": "OK",
    "final_source": "REVIEW"
  }
]
```


### API-20 `GET /api/v1/corrections/`

| 항목 | 내용 |
|---|---|
| API 이름 | 정정 이력 |
| View · 함수 | `CorrectionViewSet.list()` |
| 요청 Serializer | `CorrectionListQuerySerializer` |
| 응답 Serializer | `CorrectionListSerializer` |
| Service | `correction_list()` |

#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-023 | 판정 정정 |
| 화면 요소 | SCR-05-E06 | 재검수 · 정정 확인 |
| 테이블 | TBL-01 | `accounts_user` |
| 테이블 | TBL-07 | `inference_event` |
| 테이블 | TBL-10 | `decision_correction` |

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

#### JSON 예시 (API-20-V01)

요청 `GET /api/v1/corrections/`

응답 200

```json
[
  {
    "id": 1,
    "job_id": 1,
    "event_id": 1,
    "captured_at": "2026-12-15T10:59:51+09:00",
    "before_decision": "OK",
    "after_decision": "NG",
    "correction_reason": "사진에 비닐 조각 보임",
    "corrected_by_name": "관리자1",
    "corrected_at": "2026-12-15T11:02:09.883838+09:00"
  }
]
```

