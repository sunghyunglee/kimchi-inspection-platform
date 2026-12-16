# 03. 내부 API 상세 명세서 (AI 서버)

| 항목 | 내용 |
|---|---|
| 용도 | 이 문서만 보고 Insomnia에 주소 · Body(Multipart)를 넣어 AI 서버를 직접 실행하고, 응답 칸이 Django의 어느 컬럼으로 이어지는지 확인한다 |
| 시스템 | 김치 배추 검사 플랫폼 (kimchi-inspection-platform) |
| 기준 | 구현 코드 main `fc173db` (AI-02 PR #111, AI-01 PR #115, Django 연결 PR #117) · 설계 기준선 v1.9 보완 5 (설계 12 문서 10.1) |
| 모델 | `models/exp6_hsvs04.pt`, model_key `kimchi-yolo11n-640-tmp1` (개선 중인 임시 모델) |
| 작성자 | Sung Hyung Lee |
| 작성일 | 2026-12-16 |

## 1. 공통

| 항목 | 내용 |
|---|---|
| 서버 주소 | `http://127.0.0.1:8001` (PC에서 `ai-server` 폴더 `uvicorn main:app --host 127.0.0.1 --port 8001`) |
| 대상 | AI 서버 내부 API 2개 (AI-01 · AI-02). 화면 · 업무 API(API-01~20)는 api개발 02 · 인증개발 02 |
| 부르는 쪽 | Django `call_predict()` (api개발 03 PL-02-S03). 브라우저는 AI 서버를 부르지 않음 |
| Auth | 없음 (Insomnia Auth 탭 = No Auth). 같은 PC(127.0.0.1)에서만 받음 |
| 요청 본문 | AI-01만: `multipart/form-data` = `file` 1줄 + 글자 칸 4줄 (Insomnia Body 탭 목록에서 Multipart) |
| 주소 끝 "/" | 붙이지 않음 (`/health`, `/predict/image`) |
| 오류 본문 | `{"error": "코드", "detail": "설명"}` (상태 코드 · 코드 · 설명은 API마다 상태 코드 표) |
| 시각 | `captured_at`은 ISO 8601 UTC (예: `2026-12-16T03:10:00Z`) |
| 연결 | 칸 → 컬럼: `컬럼 ID` = db설계 07 테이블 명세서, `테이블.컬럼` = 물리명 |
| 예시 값 | JSON 예시는 05 실행 검증의 Insomnia 실행 값 (사진은 Val 사진, 저장소 · 문서에 사진 파일은 넣지 않음) |

### 처음 실행하는 순서

| 순서 | 할 일 | API ID | 내용 |
|---|---|---|---|
| 1 | 가중치 두기 | - | `ai-server/models/exp6_hsvs04.pt` (저장소에 없음, 01 3장) |
| 2 | 서버 켜기 | - | `cd ~/kimchi-inspection-platform/ai-server` → `source .venv/bin/activate` → `uvicorn main:app --host 127.0.0.1 --port 8001`. 로그 `[MODEL READY] model_key=kimchi-yolo11n-640-tmp1` 확인. 8001을 다른 프로그램이 쓰고 있으면 "address already in use" → 그 프로그램을 먼저 끔 |
| 3 | 상태 확인 | AI-02 | `GET http://127.0.0.1:8001/health` → 200 |
| 4 | 사진 준비 | - | 보낼 사진을 Insomnia가 읽을 수 있는 폴더에 둠 (Insomnia 13.5: Preferences → General → Security 「What folders can Insomnia access?」에 넣은 폴더. WSL 경로 · 한글 · 띄어쓰기 경로는 막혀 "Insomnia cannot access the file"이 나옴, 예: `D:\insomnia-samples`) |
| 5 | 추론 | AI-01 | `POST http://127.0.0.1:8001/predict/image`, Body = Multipart 5줄 (아래 요청 표) |

## 2. API 상세

### AI-02 `GET /health`

| 항목 | 내용 |
|---|---|
| 하는 일 | 서버가 켜질 때 가중치를 읽었는지 알려 준다. 읽었으면 지금 쓰는 모델의 model_key를 돌려준다 |
| 주소 | `GET http://127.0.0.1:8001/health` |
| 요청자 | 사용자 확인 · 배포 확인 (Django는 부르지 않음) |
| Auth | 없음 |
| 먼저 필요한 것 | 서버 켜기 (1장 처음 실행하는 순서 2) |
| 정상 응답 | 200 |
| API 이름 | AI 서버 상태 확인 |
| 함수 | `api/predict.py` `health()` |
| 응답 모양 | `schemas/predict_schema.py` `HealthResponse`, 오류는 `ErrorResponse` |
| 모델 읽기 | `models/yolo_model.py` `load_model()` (켤 때 한 번) |

#### 요청

| 칸 | 위치 | 타입 | 필수 | 규칙 |
|---|---|---|---|---|
| - | - | - | - | 요청 칸 없음 |

#### 응답

| 칸 | 타입 | null | 컬럼 ID | 테이블.컬럼 | 값 |
|---|---|---|---|---|---|
| `status` | 문자열 | - | - | - | `ok`만 |
| `model_key` | 문자열 | - | TBL-03-C02 | `ai_model.model_key` | 켤 때 읽은 모델의 이름. `ai_model`에 같은 글자의 행이 있어야 AI-01 결과가 저장됨 |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 200 | 가중치를 읽음 | 응답 표 | AI-02-V01 |
| 503 | 가중치 파일이 없거나 Class 번호가 0~6이 아님 (서버는 켜짐) | `{"error": "model_not_loaded", "detail": "모델을 읽지 못했습니다"}` | AI-02-V02 |

#### JSON 예시 (AI-02-V01)

요청 `GET http://127.0.0.1:8001/health`

응답 200

```json
{
  "status": "ok",
  "model_key": "kimchi-yolo11n-640-tmp1"
}
```

#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-004 | AI 모델 등록 · 표시 |
| 테이블 | TBL-03 | `ai_model` |
| 실행 검증 | AI-02-V01 | 05 실행 검증 |
| 실행 검증 | AI-02-V02 | 05 실행 검증 |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| AI-02-S01 | Model | `yolo_model.load_model()` | 켤 때 가중치를 한 번 읽고 Class 번호 0~6 확인, 아니면 `None` | - |
| AI-02-S02 | Model | `yolo_model.warm_up()` | 켤 때 빈 사진으로 미리 추론 1회, 로그 `[MODEL READY]` | - |
| AI-02-S03 | API | `health()` | 모델이 없으면 503, 있으면 `MODEL_KEY` | `status`, `model_key` |
| AI-02-S04 | API | `error_response()` | 오류 본문 모양 | `error`, `detail` |

전체 단계 = 04 기능구현 파이프라인

#### 설계와 다른 곳

| 설계 | 코드 |
|---|---|
| 설계 12 문서 10.1 예시 model_key `yolo-kimchi-v1.0` | 지금 값 `kimchi-yolo11n-640-tmp1` (임시 모델) |

### AI-01 `POST /predict/image`

| 항목 | 내용 |
|---|---|
| 하는 일 | 사진 1장을 받아 YOLO로 이물을 찾고 박스 목록과 흐림 여부를 돌려준다. 판정(OK · NG · UNKNOWN)과 저장은 Django가 한다 |
| 주소 | `POST http://127.0.0.1:8001/predict/image` |
| 요청자 | Django `call_predict()` (검사 요청 1건마다, 실패하면 최대 4번) · 사용자 확인 (Insomnia) |
| Auth | 없음 |
| 먼저 필요한 것 | AI-02가 200 (모델을 읽은 상태) |
| 먼저 필요한 것 | 보낼 사진 파일 (Django는 `media/{frame_ref}` 파일을 보냄) |
| 정상 응답 | 200 |
| API 이름 | 사진 1장 추론 |
| 함수 | `api/predict.py` `predict_image()` |
| 응답 모양 | `schemas/predict_schema.py` `PredictResponse` · `Detection`, 오류는 `ErrorResponse` |
| Service | `services/predict_service.py` `detect()` · `frame_quality()` |

#### 요청

Body = Multipart (`multipart/form-data`). 줄 이름은 아래 칸 이름 그대로. `file` 줄은 값 종류를 File로 바꿔 사진을 고름. 한 칸을 빼는 시험은 그 줄의 체크를 끔.

| 칸 | 위치 | 타입 | 필수 | 규칙 | 컬럼 ID | 테이블.컬럼 |
|---|---|---|---|---|---|---|
| `file` | Multipart | 파일 | 필수 | 사진 1장 (JPG), 20MB(20 × 1024 × 1024 바이트) 이하 | TBL-05-C06 | `inspection_job.frame_ref` (Django는 이 경로의 파일을 보냄) |
| `request_key` | Multipart | 문자열 | 필수 | UUID. AI 서버는 로그에만 씀 | TBL-05-C04 | `inspection_job.request_key` |
| `device_code` | Multipart | 문자열 | 필수 | 예: CAM-01. 로그에만 씀 | TBL-02-C02 | `device.device_code` |
| `frame_ref` | Multipart | 문자열 | 필수 | 사진 경로 글자. 파일 경로로 쓰지 않음 | TBL-05-C06 | `inspection_job.frame_ref` |
| `captured_at` | Multipart | 문자열 | 필수 | ISO 8601 UTC. 로그에만 씀 | TBL-05-C07 | `inspection_job.captured_at` |

Django가 보낸 글자 칸 4개는 시도마다 TBL-06-C04 `raw_inference_log.request_payload`에 그대로 남음 (사진은 저장하지 않음).

#### 응답

응답 본문 전체는 TBL-06-C05 `raw_inference_log.response_payload`에, 상태 코드는 TBL-06-C06 `raw_inference_log.http_status`에 그대로 남음.

| 칸 | 타입 | null | 컬럼 ID | 테이블.컬럼 | 값 |
|---|---|---|---|---|---|
| `model_key` | 문자열 | - | TBL-03-C02 | `ai_model.model_key` | Django가 이 값으로 `ai_model` 행을 찾음, 없으면 FAILED `unknown model_key` |
| `detections` | 목록 | - | TBL-08 | `detection_result` | 박스 점수 0.25 이상 모두. 이물이 없으면 `[]`. Django는 0.3 이상만 저장 |
| `detections[].class_id` | 정수 | - | TBL-08-C03 | `detection_result.class_id` | 0~6 (4는 비워 둔 번호) |
| `detections[].class_name` | 문자열 | - | TBL-08-C04 | `detection_result.class_name` | 영어 이름, `class_id`와 짝 (01 4장 대응표) |
| `detections[].box_confidence` | 실수 | - | TBL-08-C05 | `detection_result.box_confidence` | 0~1, 소수 4자리 |
| `detections[].bbox` | 실수 4개 | - | TBL-08-C06 | `detection_result.bbox` | 원본 사진 픽셀 [x1, y1, x2, y2], 사진 범위 안으로 자름 |
| `frame_quality` | 문자열 | - | TBL-06-C05 | `raw_inference_log.response_payload` | `ok` · `blur`. Django 판정 규칙 R1.0에서 blur는 UNKNOWN 후보 (NG 박스가 먼저) |
| `elapsed_ms` | 정수 | - | TBL-06-C05 | `raw_inference_log.response_payload` | AI 서버 추론 시간. Django는 원천에만 남김 |

#### 상태 코드

| 코드 | 조건 | 본문 | 검증 ID |
|---|---|---|---|
| 200 | 이물 있는 사진 | 응답 표 | AI-01-V01 |
| 200 | 다른 사진 (흐림 ok) | 응답 표, `frame_quality` `ok` | AI-01-V02 |
| 200 | 흐린 사진 | 응답 표, `frame_quality` `blur` | AI-01-V03 |
| 400 | 빈 파일 · 사진 아닌 파일 | `{"error": "invalid_image", "detail": "사진을 읽을 수 없습니다"}` | AI-01-V04 |
| 422 | 글자 칸 하나 빠짐 (`captured_at`) | `{"error": "invalid_request", "detail": "요청 형식 오류: captured_at"}` | AI-01-V05 |
| 422 | `file` 빠짐 | `{"error": "invalid_request", "detail": "요청 형식 오류: file"}` | AI-01-V06 |
| 503 | 모델을 읽지 못한 상태 | `{"error": "model_not_loaded", "detail": "모델을 읽지 못했습니다"}` | AI-01-V07 |
| 400 | 사진이 20MB보다 큼 | `{"error": "image_too_large", "detail": "사진이 20MB보다 큽니다"}` | AI-01-V08 |
| 500 | 추론 중 예외 | `{"error": "inference_error", "detail": "추론 중 오류가 났습니다"}` | AI-01-V09 |

Django는 200이 아닌 응답과 연결 실패를 원천에 남기고 다시 부름 (1 · 2 · 4초 뒤, 최대 4번). 4번 모두 실패하면 요청이 FAILED, `error_message` 예: `FastAPI HTTP 503 x4`, `FastAPI connection error x4` (api개발 03 PL-02-S11).

#### JSON 예시 (AI-01-V02)

요청 `POST http://127.0.0.1:8001/predict/image`, Body = Multipart (Insomnia 실행 값 그대로)

| 줄 이름 | 값 |
|---|---|
| `file` | (File) Val 사진 `250410_165645848530.jpg` |
| `request_key` | `7b1e0001-0000-4000-8000-000000000002` (요청마다 바꿈) |
| `device_code` | `CAM-01` |
| `frame_ref` | `250410_165645848530.jpg` |
| `captured_at` | `2026-12-16T04:00:00Z` |

응답 200

```json
{
  "model_key": "kimchi-yolo11n-640-tmp1",
  "detections": [
    {
      "class_id": 1,
      "class_name": "plastic_stone_metal",
      "box_confidence": 0.5249,
      "bbox": [2106.5, 317.1, 2303.8, 539.9]
    }
  ],
  "frame_quality": "ok",
  "elapsed_ms": 157
}
```

AI 서버 로그 (요청마다 1줄, 모양): `[PREDICT] request_key=<request_key> device_code=CAM-01 detections=1 frame_quality=ok elapsed_ms=157`

#### 연결

| 구분 | ID | 이름 |
|---|---|---|
| 기능 | F-007 | 원천 응답 보관 |
| 기능 | F-008 | 추론 결과 저장 |
| 기능 | F-009 | 이물 검출 상세 저장 |
| 부르는 단계 | PL-02-S03 | `call_predict()` (api개발 03) |
| 받는 단계 | PL-03-S01 | `refine_inference()` (api개발 03) |
| 테이블 | TBL-05 | `inspection_job` |
| 테이블 | TBL-06 | `raw_inference_log` |
| 테이블 | TBL-03 | `ai_model` |
| 테이블 | TBL-08 | `detection_result` |

#### JSON 처리 흐름

| 단계 ID | 계층 | 클래스 · 함수 | 하는 일 | JSON 칸 |
|---|---|---|---|---|
| AI-01-S01 | API | `main.on_validation_error()` | `predict_image()`에 들어오기 전에 FastAPI가 필수 칸 5개(`File(...)` · `Form(...)`)를 검사, 빠지면 422, detail에 칸 이름 | `error`, `detail` |
| AI-01-S02 | API | `predict_image()` | 5칸을 받음. 모델이 없으면 503 `model_not_loaded` | 요청 전체 |
| AI-01-S03 | API | `predict_image()` | 20MB를 넘으면 400 `image_too_large` | `file` |
| AI-01-S04 | Service | `read_image()` | 바이트 → 컬러 사진, 못 읽으면 400 `invalid_image` | `file` |
| AI-01-S05 | Service | `run_predict()` | 잠금 안에서 YOLO 추론 (640 · 0.25 · IoU 0.7), 예외면 500 | - |
| AI-01-S06 | Service | `detect()` | 박스를 영어 이름 · 원본 픽셀 좌표로, 대응표 밖 번호 · 넓이 0 박스는 버림 | `detections` |
| AI-01-S07 | Service | `blur_variance()` | 회색조로 따로 읽어 긴 변 640에 맞춘 뒤(작은 사진은 키움) 라플라시안 분산 | - |
| AI-01-S08 | Service | `frame_quality()` | 분산이 `BLUR_MIN_VAR`(100) 미만이면 blur | `frame_quality` |
| AI-01-S09 | API | `predict_image()` | 걸린 시간 계산, 로그 `[PREDICT]` 1줄, 응답 | `model_key`, `elapsed_ms` |

전체 단계 = 04 기능구현 파이프라인 (Django 쪽 앞뒤 단계 PL-02 · PL-03은 api개발 03)

#### 설계와 다른 곳

| 설계 | 코드 |
|---|---|
| 설계 12 문서 10.1 호출: Celery Worker → ai-server (Docker 내부망) | 지금은 Django `run_inference()` (라인 시뮬레이터 · `run_inspection_once`)가 `http://127.0.0.1:8001`로 부름 (`backend/.env.example` `AI_SERVER_URL`) |
