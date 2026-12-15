# 06. ERD

| 항목 | 내용 |
|---|---|
| 용도 | 테이블 14개와 FK · 흐름 관계를 한눈에 보고 테이블 명세서로 들어간다 |
| 시스템 | 김치 배추 검사 플랫폼 (kimchi-inspection-platform) |
| 버전 | 설계 기준선 v1.9 (ERD v1.0 · 화면 v1.6.2 · 파이프라인 v1.7) |
| 작성자 | Sung Hyung Lee |
| 작성일 | 2026-12-15 |

## 1. 엔터티 목록

| 테이블 ID | 테이블 | 모델 | 한글명 | 계층 | PK |
|---|---|---|---|---|---|
| TBL-01 | `accounts_user` | `User` | 사용자 정보 | 기준 | `id` |
| TBL-02 | `device` | `Device` | 카메라 장치 | 기준 | `id` |
| TBL-03 | `ai_model` | `AIModel` | AI 모델 | 기준 | `id` |
| TBL-04 | `inspection_session` | `InspectionSession` | 검사 가동 세션 | 정제 | `id` |
| TBL-05 | `inspection_job` | `InspectionJob` | 검사 요청 | 정제 | `id` |
| TBL-06 | `raw_inference_log` | `RawInferenceLog` | AI 원천 응답 로그 | 원천 | `id` |
| TBL-07 | `inference_event` | `InferenceEvent` | 검사 결과 | 정제 | `id` |
| TBL-08 | `detection_result` | `DetectionResult` | 이물 검출 상세 | 정제 | `id` |
| TBL-09 | `manual_review` | `ManualReview` | 육안 재검수 | 정제 | `id` |
| TBL-10 | `decision_correction` | `DecisionCorrection` | 판정 정정 | 정제 | `id` |
| TBL-11 | `alert` | `Alert` | 경보 | 정제 | `id` |
| TBL-12 | `mart_snapshot` | `MartSnapshot` | 집계 실행 이력 | Mart | `id` |
| TBL-13 | `mart_daily` | `MartDaily` | 일별 검사 통계 | Mart | `id` |
| TBL-14 | `mart_defect_daily` | `MartDefectDaily` | 이물 종류별 일별 통계 | Mart | `id` |

## 2. ERD (v1.0)

[![ERD v1.0](../images/erd-v1.0.png)](../images/erd-v1.0.png)

| 표기 | 의미 |
|---|---|
| `PK` | 기본키 |
| `FK` | 외래키 |
| `UK` | 유니크 |
| `FK,UK` | 외래키 + 유니크 (1 : 0..1) |
| `UK1`, `FK,UK1` | 복합 유니크 (같은 번호끼리 한 묶음) |
| `NULL` | NULL 허용 (표시 없으면 NOT NULL) |
| 부모 쪽 `‖` / `○\|` | 정확히 1 / 0 또는 1 |
| 자식 쪽 `○<` / `○\|` | 0 이상 / 0 또는 1 |
| 점선 화살표 | 데이터 흐름 (FK 아님) |
| 제목 칸 색 | 남색 기준 · 주황 원천 · 초록 정제 · 보라 Mart |
