# 05. KPI 정의서

| 항목 | 내용 |
|---|---|
| 용도 | KPI마다 계산식 · 필요한 데이터 · 표시 화면을 확인한다 |
| 시스템 | 김치 배추 검사 플랫폼 (kimchi-inspection-platform) |
| 버전 | 설계 기준선 v1.9 (ERD v1.0 · 화면 v1.6.2 · 파이프라인 v1.7) |
| 작성자 | Sung Hyung Lee |
| 작성일 | 2026-12-15 |

## 1. KPI 목록

| KPI ID | 지표명 | 계산식 | 분모 0일 때 | 집계 단위 |
|---|---|---|---|---|
| KPI-01 | 전체 검사 수 | 검사 결과 건수 | 0 | 오늘, 일별 |
| KPI-02 | 정상 수 (AI 기준) | AI 판정 OK 건수 | 0 | 오늘, 일별 |
| KPI-03 | 불량 수 (AI 기준) | AI 판정 NG 건수 | 0 | 오늘, 일별 |
| KPI-04 | 판정불가 수 | AI 판정 UNKNOWN 건수 | 0 | 오늘, 일별 |
| KPI-05 | 불량률 (AI 기준) | AI NG ÷ (AI OK + AI NG) × 100 | N/A | 오늘, 최근 30분, 일별 |
| KPI-06 | 작업 실패율 | FAILED ÷ (SUCCESS + FAILED) × 100 | N/A | 오늘, 일별 |
| KPI-07 | 판정불가율 | UNKNOWN ÷ 전체 검사 수 × 100 | N/A | 오늘, 일별 |
| KPI-08 | 평균 AI 응답시간 | FastAPI 호출 응답시간(ms) 평균, 마지막 시도 기준 | N/A | 오늘, 일별 |
| KPI-09 | 시간대별 판정 수 | 1시간 단위 AI 판정별 건수 (촬영 시각 기준) | 0 | 오늘 |
| KPI-10 | 모델별 검사 수 | 모델 버전별 결과 건수 | 0 | 기간 |
| KPI-11 | 이물 종류별 검출 수 | 이물 종류별 검출 박스 수, 그 종류가 나온 결과 수 | 0 | 오늘, 일별, 기간 |
| KPI-12 | 재검수 건수 | 재검수 기록 건수. 날짜는 재검수 시각의 한국시간 날짜 (어제 결과를 오늘 재검수하면 오늘 건수) | 0 | 오늘, 일별 (일별 값 = 그날 재검수 목록 요청의 줄 수, Mart 컬럼 아님) |
| KPI-13 | 검사 공백 시간 | 검사 공백 경보마다 (공백 끝 − 공백 시작)을 분 단위로 올린 뒤 합계. 진행 중이면 현재 시각까지. 한 공백이 경보 2개로 나뉘면(수동 해소 뒤 다시 열림) 경보마다 올림이라 합계가 최대 1분 더 잡힌다 | 0 | 오늘, 일별 |
| KPI-14 | 불량률 (최종 기준) | 최종 NG ÷ (최종 OK + 최종 NG) × 100. 최종 판정 = 가장 최근 정정 → 재검수 → AI 판정 | N/A | 오늘, 일별 |
| KPI-15 | 정정 건수 | 판정 정정 기록 건수 (같은 결과를 두 번 정정하면 2건). 날짜는 정정 시각의 한국시간 날짜 (어제 결과를 오늘 정정하면 오늘 건수) | 0 | 오늘, 일별 (일별 값 = 그날 정정 이력 요청의 줄 수, Mart 컬럼 아님) |
| KPI-16 | 재검수 대기 | AI 판정 UNKNOWN이면서 재검수가 없는 결과 수 | 0 | 현재 |

## 2. KPI 필요 데이터

오늘 KPI는 정제 테이블에서, 일별 KPI는 Mart 테이블에서 계산한다.

| KPI ID | 컬럼 ID | 테이블.컬럼 |
|---|---|---|
| KPI-01 | TBL-07-C01 | `inference_event.id` |
| KPI-01 | TBL-13-C04 | `mart_daily.total_count` |
| KPI-02 | TBL-07-C07 | `inference_event.decision` |
| KPI-02 | TBL-13-C05 | `mart_daily.ok_count` |
| KPI-03 | TBL-07-C07 | `inference_event.decision` |
| KPI-03 | TBL-13-C06 | `mart_daily.ng_count` |
| KPI-04 | TBL-07-C07 | `inference_event.decision` |
| KPI-04 | TBL-13-C07 | `mart_daily.unknown_count` |
| KPI-05 | TBL-07-C07 | `inference_event.decision` |
| KPI-05 | TBL-07-C11 | `inference_event.captured_at` |
| KPI-05 | TBL-13-C05 | `mart_daily.ok_count` |
| KPI-05 | TBL-13-C06 | `mart_daily.ng_count` |
| KPI-06 | TBL-05-C08 | `inspection_job.status` |
| KPI-06 | TBL-05-C05 | `inspection_job.scheduled_at` |
| KPI-06 | TBL-13-C10 | `mart_daily.failed_job_count` |
| KPI-07 | TBL-07-C07 | `inference_event.decision` |
| KPI-07 | TBL-13-C07 | `mart_daily.unknown_count` |
| KPI-07 | TBL-13-C04 | `mart_daily.total_count` |
| KPI-08 | TBL-05-C11 | `inspection_job.durations_ms` |
| KPI-08 | TBL-13-C12 | `mart_daily.avg_ai_ms` |
| KPI-09 | TBL-07-C11 | `inference_event.captured_at` |
| KPI-09 | TBL-07-C07 | `inference_event.decision` |
| KPI-10 | TBL-07-C03 | `inference_event.ai_model_id` |
| KPI-11 | TBL-08-C03 | `detection_result.class_id` |
| KPI-11 | TBL-08-C02 | `detection_result.inference_event_id` |
| KPI-11 | TBL-14-C06 | `mart_defect_daily.detect_count` |
| KPI-11 | TBL-14-C07 | `mart_defect_daily.event_count` |
| KPI-12 | TBL-09-C01 | `manual_review.id` |
| KPI-12 | TBL-09-C06 | `manual_review.reviewed_at` |
| KPI-13 | TBL-11-C09 | `alert.gap_started_at` |
| KPI-13 | TBL-11-C10 | `alert.gap_ended_at` |
| KPI-13 | TBL-11-C05 | `alert.alert_type` |
| KPI-13 | TBL-13-C11 | `mart_daily.gap_minutes` |
| KPI-14 | TBL-07-C07 | `inference_event.decision` |
| KPI-14 | TBL-09-C04 | `manual_review.review_decision` |
| KPI-14 | TBL-10-C05 | `decision_correction.after_decision` |
| KPI-14 | TBL-10-C07 | `decision_correction.corrected_at` |
| KPI-14 | TBL-13-C08 | `mart_daily.final_ok_count` |
| KPI-14 | TBL-13-C09 | `mart_daily.final_ng_count` |
| KPI-15 | TBL-10-C01 | `decision_correction.id` |
| KPI-15 | TBL-10-C07 | `decision_correction.corrected_at` |
| KPI-16 | TBL-07-C07 | `inference_event.decision` |
| KPI-16 | TBL-09-C02 | `manual_review.inference_event_id` |

## 3. KPI 표시 화면

| KPI ID | 화면 요소 ID | 기능 ID |
|---|---|---|
| KPI-01 | SCR-02-E10 | F-018 |
| KPI-01 | SCR-05-E03 | F-018 |
| KPI-02 | SCR-02-E10 | F-018 |
| KPI-02 | SCR-05-E03 | F-018 |
| KPI-02 | SCR-05-E08 | F-020 |
| KPI-03 | SCR-02-E10 | F-018 |
| KPI-03 | SCR-05-E03 | F-018 |
| KPI-03 | SCR-05-E08 | F-020 |
| KPI-04 | SCR-02-E10 | F-018 |
| KPI-04 | SCR-05-E03 | F-018 |
| KPI-04 | SCR-05-E08 | F-020 |
| KPI-05 | SCR-02-E10 | F-018 |
| KPI-05 | SCR-05-E03 | F-018 |
| KPI-05 | SCR-05-E08 | F-020 |
| KPI-06 | SCR-02-E10 | F-018 |
| KPI-06 | SCR-05-E03 | F-018 |
| KPI-07 | SCR-02-E10 | F-018 |
| KPI-07 | SCR-05-E03 | F-018 |
| KPI-08 | SCR-02-E10 | F-018 |
| KPI-08 | SCR-05-E03 | F-018 |
| KPI-09 | SCR-02-E10 | F-018 |
| KPI-10 | 미정 | F-020 |
| KPI-11 | SCR-05-E08 | F-020 |
| KPI-12 | SCR-05-E06 | F-018 |
| KPI-13 | SCR-05-E03 | F-018 |
| KPI-13 | SCR-05-E08 | F-020 |
| KPI-14 | SCR-05-E03 | F-018 |
| KPI-14 | SCR-05-E08 | F-020 |
| KPI-15 | SCR-05-E03 | F-018 |
| KPI-16 | SCR-02-E10 | F-018 |
| KPI-16 | SCR-04-E01 | F-014 |
| KPI-16 | SCR-05-E03 | F-018 |
| KPI-16 | SCR-05-E09 | F-019 |
