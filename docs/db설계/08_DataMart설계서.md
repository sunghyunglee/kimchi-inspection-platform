# 08. Data Mart 설계서

| 항목 | 내용 |
|---|---|
| 용도 | 집계 테이블 3개의 컬럼과 채우는 방법을 확인한다 |
| 시스템 | 김치 배추 검사 플랫폼 (kimchi-inspection-platform) |
| 버전 | 설계 기준선 v1.9 (ERD v1.0 · 화면 v1.6.2 · 파이프라인 v1.7) |
| 작성자 | Sung Hyung Lee |
| 작성일 | 2026-12-15 |

## 1. ERD

![ERD v1.0](../images/erd-v1.0.png)

## 2. 집계 테이블 목록

| 테이블 ID | 테이블 | 한글명 | 한 줄 = | 집계 단위 | 갱신 기준 |
|---|---|---|---|---|---|
| TBL-12 | `mart_snapshot` | 집계 실행 이력 | 마감 집계 실행 1회 | 실행 1회 | 실행할 때마다 INSERT |
| TBL-13 | `mart_daily` | 일별 검사 통계 | 날짜 1일 | `stat_date` | 마감 집계 때 그 날짜 행 UPSERT |
| TBL-14 | `mart_defect_daily` | 이물 종류별 일별 통계 | 날짜 1일 × 이물 종류 1개 | `stat_date`, `class_id` | 마감 집계 때 종류별 행 UPSERT, 이번 집계에 없는 종류 행 삭제 |

## 3. TBL-12 mart_snapshot

| 항목 | 기준 |
|---|---|
| 원본 | 로그인 관리자, 대상 날짜, 대상 날짜 `inference_event` 건수 |
| 갱신 시점 | 마감 집계 실행마다 1줄 INSERT (수정 없음) |
| 용도 | 누가 언제 마감했는지, 원본 건수로 `mart_daily` 합계 검증 |

![TBL-12 mart_snapshot ERD](../images/erd-parts/TBL-12_mart_snapshot.png)

| 컬럼 ID | 컬럼 | 항목명 | 자료형 | Key | 구분 |
|---|---|---|---|---|---|
| TBL-12-C01 | `id` | ID | BIGINT | PK | - |
| TBL-12-C02 | `executed_by_id` | 집계실행자ID | BIGINT | FK | 실행자 |
| TBL-12-C03 | `target_date` | 대상일자 | DATE | - | 속성 |
| TBL-12-C04 | `source_count` | 원본건수 | INT | - | 검증 |
| TBL-12-C05 | `output_dir` | 출력경로 | VARCHAR(255) | - | 속성 |
| TBL-12-C06 | `generated_at` | 실행일시 | TIMESTAMPTZ | - | 관리 |

## 4. TBL-13 mart_daily

| 항목 | 기준 |
|---|---|
| 원본 테이블 | `inference_event`, `manual_review`, `decision_correction`, `inspection_job`, `alert` |
| 날짜 기준 | 결과 `inference_event.captured_at`, 요청 `inspection_job.scheduled_at`, 검사 공백 `alert.gap_started_at` (한국시간) |
| 갱신 시점 | 관리자 [마감] (마감 조건: 가동 중 세션 없음, 열린 경보 0건, 재검수 대기 0건) |
| 재집계 | 같은 날짜 재실행 시 행 갱신, `snapshot_id` = 새 실행 |
| 검증 | `total_count` = `mart_snapshot.source_count`, `total_count` = `ok_count` + `ng_count` + `unknown_count` = `final_ok_count` + `final_ng_count` |
| 비율 | 저장하지 않고 조회할 때 계산 (분모 0이면 N/A) |

![TBL-13 mart_daily ERD](../images/erd-parts/TBL-13_mart_daily.png)

| 컬럼 ID | 컬럼 | 항목명 | 자료형 | Key | 구분 |
|---|---|---|---|---|---|
| TBL-13-C01 | `id` | ID | BIGINT | PK | - |
| TBL-13-C02 | `snapshot_id` | 집계실행ID | BIGINT | FK | 생성 이력 |
| TBL-13-C03 | `stat_date` | 통계일자 | DATE | UK | Dimension |
| TBL-13-C04 | `total_count` | 전체검사수 | INT | - | Measure |
| TBL-13-C05 | `ok_count` | 정상수 | INT | - | Measure |
| TBL-13-C06 | `ng_count` | 불량수 | INT | - | Measure |
| TBL-13-C07 | `unknown_count` | 판정불가수 | INT | - | Measure |
| TBL-13-C08 | `final_ok_count` | 최종정상수 | INT | - | Measure |
| TBL-13-C09 | `final_ng_count` | 최종불량수 | INT | - | Measure |
| TBL-13-C10 | `failed_job_count` | 실패요청수 | INT | - | Measure |
| TBL-13-C11 | `gap_minutes` | 검사공백(분) | INT | - | Measure |
| TBL-13-C12 | `avg_ai_ms` | 평균AI응답(ms) | DOUBLE PRECISION | - | Measure |
| TBL-13-C13 | `updated_at` | 수정일시 | TIMESTAMPTZ | - | 관리 |

## 5. TBL-14 mart_defect_daily

| 항목 | 기준 |
|---|---|
| 원본 테이블 | `detection_result`, `inference_event` |
| 날짜 기준 | 검출이 속한 결과의 `inference_event.captured_at` (한국시간) |
| 갱신 시점 | `mart_daily`와 같은 마감 집계 1회, 같은 트랜잭션 |
| 재집계 | 종류별 행 갱신, 이번 집계에 검출이 없는 종류 행 삭제 |
| 검증 | 날짜별 `detect_count` 합계 = 같은 날짜 `detection_result` 건수, `event_count` ≤ `detect_count` |

![TBL-14 mart_defect_daily ERD](../images/erd-parts/TBL-14_mart_defect_daily.png)

| 컬럼 ID | 컬럼 | 항목명 | 자료형 | Key | 구분 |
|---|---|---|---|---|---|
| TBL-14-C01 | `id` | ID | BIGINT | PK | - |
| TBL-14-C02 | `snapshot_id` | 집계실행ID | BIGINT | FK | 생성 이력 |
| TBL-14-C03 | `stat_date` | 통계일자 | DATE | UK1 | Dimension |
| TBL-14-C04 | `class_id` | 클래스ID | INT | UK1 | Dimension |
| TBL-14-C05 | `class_name` | 이물종류 | VARCHAR(50) | - | 속성 |
| TBL-14-C06 | `detect_count` | 검출수 | INT | - | Measure |
| TBL-14-C07 | `event_count` | 검출결과수 | INT | - | Measure |
| TBL-14-C08 | `updated_at` | 수정일시 | TIMESTAMPTZ | - | 관리 |
