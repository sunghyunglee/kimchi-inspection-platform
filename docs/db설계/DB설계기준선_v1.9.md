# DB 설계 기준선 v1.9

| 항목 | 내용 |
|---|---|
| 용도 | 지금 기준이 되는 설계 판과 구현 대조 결과를 확인한다 |
| 시스템 | 김치 배추 검사 플랫폼 (kimchi-inspection-platform) |
| 버전 | 설계 기준선 v1.9 (ERD v1.0 · 화면 v1.6.2 · 파이프라인 v1.7) |
| 작성자 | Sung Hyung Lee |
| 작성일 | 2026-12-15 |

## 1. 기준선 요약

| 항목 | 기준 |
|---|---|
| DBMS · ORM | PostgreSQL 16, Django ORM (`BigAutoField`, `USE_TZ = True`) |
| 테이블 | 14개 (앱 6개: accounts, devices, ai_gateway, inspections, alerts, analytics) |
| 컬럼 | 134개 |
| 관계 | FK-01~18, 데이터 흐름 DF-01~05 |
| 제약조건 · 인덱스 | CK-01~22, IX-01~06, FK 삭제 규칙 18건 |
| 데이터 계층 | 원천 → 정제 → Mart (+ 기준 정보) |
| 판정 규칙 | R1.0 (OK · NG · UNKNOWN, 요청 실패는 FAILED) |
| 테이블 · 컬럼 | TBL-01~14, 컬럼 ID TBL-NN-CNN |
| 기능 · 화면 | F-001~F-023, SCR-01-1~SCR-06 (화면 9개), 화면 요소 ID SCR-…-ENN |
| 업무 규칙 · KPI | BR-01~26, KPI-01~16 |
| 파이프라인 · 검증 | PL-01~08, TC-01~20 |

## 2. 기준선 문서

| 문서 | 버전 | 내용 |
|---|---|---|
| 00_문서작성규칙 | v1.9 | ID 규칙, 표·이름·용어 규칙, 문서 연결, 문서 나눔 기준 |
| 01_기능요구사항 | v1.9 | 서비스 목적·개발 범위, 기능–화면–API 대조 |
| 02-1_화면설계서_공통작업자 | v1.9 (화면 v1.6.2) | 로그인·회원가입·작업자 화면 7개 |
| 02-2_화면설계서_관리자 | v1.9 (화면 v1.6.2) | 관리자 화면 2개 |
| 03_데이터기준정의서 | v1.9 | 저장 단위, 중복·결측값·시간 기준 |
| 04_데이터정의서 | v1.9 | 컬럼 134개 의미·자료형, 코드값, AI 입출력 |
| 05_KPI정의서 | v1.9 | KPI-01~16 계산식, 필요 데이터, 표시 화면 |
| 06_ERD | v1.9 (ERD v1.0) | 엔터티 목록, ERD |
| 07-1_테이블명세서_기준정보검사요청 | v1.9 (ERD v1.0) | TBL-01~06 명세, FK·제약·인덱스 |
| 07-2_테이블명세서_검사결과경보집계 | v1.9 (ERD v1.0) | TBL-07~14 명세, FK·제약·인덱스 |
| 08_DataMart설계서 | v1.9 | 집계 테이블 3개 설계 |
| 09_데이터매핑정의서 | v1.9 | 파이프라인 목록, 파이프라인–기능 대조, 컬럼 매핑 |
| 10_데이터검증시나리오 | v1.9 | 샘플 검증, TC-01~20, 검증 쿼리 |
| 11_설계변경이력 | v1.9 | 버전별 변경 |
| 업무규칙및판정기준서 | v1.9 | 판정 값·단계·규칙 R1.0, 카메라 판단, 경보, BR-01~26 |
| 3-1_데이터계층설계 | v1.9 | 원천·정제·Mart 계층, 흐름 DF-01~05, 재판정 |

## 3. 기준선 테이블

| 테이블 ID | 테이블 | 모델 | 테이블명 | 앱 | 컬럼 수 | 비고 |
|---|---|---|---|---|---|---|
| TBL-01 | `accounts_user` | `User` | 사용자 정보 | accounts | 11 |  |
| TBL-02 | `device` | `Device` | 카메라 장치 | devices | 11 |  |
| TBL-03 | `ai_model` | `AIModel` | AI 모델 | ai_gateway | 8 |  |
| TBL-04 | `inspection_session` | `InspectionSession` | 검사 가동 세션 | inspections | 9 |  |
| TBL-05 | `inspection_job` | `InspectionJob` | 검사 요청 | inspections | 15 |  |
| TBL-06 | `raw_inference_log` | `RawInferenceLog` | AI 원천 응답 로그 | ai_gateway | 8 | 추가 전용 |
| TBL-07 | `inference_event` | `InferenceEvent` | 검사 결과 | inspections | 13 |  |
| TBL-08 | `detection_result` | `DetectionResult` | 이물 검출 상세 | inspections | 6 | 추가 전용 |
| TBL-09 | `manual_review` | `ManualReview` | 육안 재검수 | inspections | 6 | 추가 전용 |
| TBL-10 | `decision_correction` | `DecisionCorrection` | 판정 정정 | inspections | 7 | 추가 전용 |
| TBL-11 | `alert` | `Alert` | 경보 | alerts | 13 |  |
| TBL-12 | `mart_snapshot` | `MartSnapshot` | 집계 실행 이력 | analytics | 6 | 추가 전용 |
| TBL-13 | `mart_daily` | `MartDaily` | 일별 검사 통계 | analytics | 13 |  |
| TBL-14 | `mart_defect_daily` | `MartDefectDaily` | 이물 종류별 일별 통계 | analytics | 8 |  |

## 4. 구현 대조 (main `b902256`, 2026-12-15)

| 단계 | 테이블 | 컬럼 | PR · 커밋 |
|---|---|---|---|
| B1 기준 정보 | `accounts_user`, `device`, `ai_model` | 30 | #23 · `c6d2bae` |
| B2a 검사 요청 · 원천 | `inspection_session`, `inspection_job`, `raw_inference_log` | 29 | #25 · `5405e6f` |
| B2b 검사 결과 · 사람의 기록 | `inference_event`, `detection_result`, `manual_review`, `decision_correction` | 32 | #27 · `af8cc9e` |
| B3 경보 · 일별 통계 | `alert`, `mart_snapshot`, `mart_daily`, `mart_defect_daily` | 40 | #29 · `13d3e66` |
| A-3 검사 요청 사진 · 시각 | `inspection_job` | 3 | #73 · `4c244a2` |
| 합계 | 14개 | 134 | |

| 비교 항목 | 결과 |
|---|---|
| 테이블 이름 · 테이블 논리명 | 14개 같음 |
| 컬럼 논리명 (FK 제외) | 116개 같음 |
| 컬럼 물리명 · 자료형 · NULL 허용 | 134개 같음 (`inspection_job.frame_ref` · `captured_at` NOT NULL, `started_at` NULL 허용) |
| 제약조건 · 인덱스 | CK·IX 이름으로 모델에 있음 (CK-07 `started_at` 조건 2개 포함) |
| FK 논리명 | 명세 "시작자ID", 코드 "시작자" (명세 규칙, 차이 아님) |
| 4c244a2 뒤 변경 | 모델 · 마이그레이션 변화 없음 (컬럼이 아닌 조회용 값 `FinalSource` 선택지만 추가) |
| DBMS | 설계 PostgreSQL 16, 지금 코드 SQLite (전환은 구현 후반) |
