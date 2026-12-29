# AI 서버 (김치 이물 검출)

검사 카메라 사진 1장을 받아 YOLO 모델로 이물을 찾고, 결과를 JSON으로 돌려주는 FastAPI 서버입니다.
판정(OK · NG · UNKNOWN)과 저장은 Django(backend)가 하고, 이 서버는 추론만 합니다.
추론은 ONNX Runtime(CPU)으로 합니다. PyTorch · Ultralytics는 쓰지 않습니다 (.pt → .onnx 변환은 PC backend에서).

## 폴더

| 경로 | 하는 일 |
|---|---|
| `main.py` | 앱을 만들고 주소를 연결, 켤 때 미리 추론 1회 |
| `api/predict.py` | 주소: `GET /health`, `POST /predict/image` |
| `services/predict_service.py` | 실제 계산: 크기 맞추기 · 추론 · 박스 정리(NMS), 흐림 판단 |
| `schemas/predict_schema.py` | 응답 모양 (상태 · 추론 · 오류) |
| `models/yolo_model.py` | 가중치 파일(.onnx)을 켤 때 한 번 읽음, model_key · 추론 설정 · 이물 종류 대응표 |
| `check_model.py` | 서버 없이 모델만 돌려 보는 확인용 |
| `tests/` | 테스트 (가짜 ONNX 세션을 써서 가중치 파일 없이 돎) |

## 가중치 파일

- `models/exp6_hsvs04.onnx` 에 둡니다. 저장소 · 이미지에는 넣지 않습니다 (`.gitignore`의 `*.onnx`, `.dockerignore`).
- 만드는 법: 학습 결과 `.pt`를 `backend/weights/`에 두고 backend 폴더에서 `python manage.py export_onnx` (PC 전용, `backend/requirements-export.txt` 필요). 입력 크기 자유(dynamic)로 바꿔야 `.pt`와 결과가 같습니다.
- `.pt`와 결과가 같은지: backend 폴더에서 `python manage.py compare_onnx --ai-url <AI 서버 주소> <Train · Val 사진 폴더>`.
- 지금 모델은 개선 중인 임시 모델이고, model_key는 `kimchi-yolo11n-640-tmp1` 입니다.
- 파일이 없거나, Class 번호가 0~6이 아니거나, 입력 크기가 고정된 파일이면 서버는 켜지지만 `/health`가 503을 돌려줍니다.

## 설치 (ai-server 폴더에서)

```bash
uv venv --python 3.11
source .venv/bin/activate
uv pip sync requirements-test.txt
```

- `requirements.txt`는 서버 실행에 필요한 것만, `requirements-test.txt`는 거기에 테스트 도구를 더한 것입니다 (CI도 같은 파일).
- `uv pip sync`는 목록에 없는 패키지(예전 torch 등)를 지워 `.venv`를 목록과 똑같이 맞춥니다.

## 모델만 따로 확인

```bash
python check_model.py 사진1.jpg 사진2.jpg
```

사진마다 크기, 추론 시간, 박스(class_id · 이름 · 점수 · 좌표)가 나옵니다. `/predict/image`와 같은 계산이라 응답의 박스와 같습니다.

## 서버 켜기

```bash
uvicorn main:app --host 127.0.0.1 --port 8001
```

- 켤 때 `"event": "model.ready"` 로그가 한 줄 나옵니다 (model_key · file · duration_ms = 미리 추론 1회에 걸린 시간).
- 이 서버의 로그는 모두 JSON 한 줄입니다 (모양은 `logs.py`, backend와 같은 칸). uvicorn 자체 로그는 원래 모양 그대로입니다.
- 같은 PC에서만 받습니다 (127.0.0.1). 브라우저는 이 서버를 직접 부르지 않고, Django가 부릅니다.
- Swagger: http://127.0.0.1:8001/docs

## 확인

```bash
curl http://127.0.0.1:8001/health
```

- 정상 (200): `{"status":"ok","model_key":"kimchi-yolo11n-640-tmp1"}`
- 모델 없음 (503): `{"error":"model_not_loaded","detail":"모델을 읽지 못했습니다"}`

사진 1장 추론 (사진 + 폼 4칸, Django가 보내는 모양과 같음):

```bash
curl -s http://127.0.0.1:8001/predict/image \
  -F "file=@사진.jpg" \
  -F "request_key=확인용-1" -F "device_code=CAM-01" \
  -F "frame_ref=frames/확인용.jpg" -F "captured_at=2026-12-16T12:00:00+09:00"
```

- 정상 (200): `{"model_key":"kimchi-yolo11n-640-tmp1","detections":[{"class_id":1,"class_name":"plastic_stone_metal","box_confidence":0.5249,"bbox":[x1,y1,x2,y2]}],"frame_quality":"ok","elapsed_ms":숫자}`
  - bbox는 원본 사진 픽셀 좌표, class_name은 영어 이름 (backend와 같은 대응표)
  - 박스 점수 0.25 이상이 모두 옴. 0.3 미만 박스를 빼는 일과 판정은 Django가 함
  - frame_quality: 회색조로 읽어 긴 변 640에 맞춘 뒤(작은 사진은 키움) 라플라시안 분산이 100 미만이면 `blur`
- 오류 본문은 모두 `{"error":"코드","detail":"설명"}`

| 상태 | error | 언제 |
|---|---|---|
| 400 | `image_too_large` | 사진이 20MB보다 큼 |
| 400 | `invalid_image` | 빈 파일이거나 사진으로 읽을 수 없음 |
| 422 | `invalid_request` | file 또는 폼 4칸 중 빠진 것이 있음 (detail에 칸 이름) |
| 500 | `inference_error` | 추론 중 오류 |
| 503 | `model_not_loaded` | 모델을 읽지 못함 |

요청마다 `"event": "predict.done"` 로그가 한 줄 나옵니다 (request_key · device_code · detect_count · frame_quality · duration_ms). duration_ms는 응답의 elapsed_ms와 같은 값이고, request_key로 Django 쪽 검사 요청 로그와 이어 볼 수 있습니다.

## 테스트

```bash
python -m pytest
```

- PC `.venv`와 CI 모두 `requirements-test.txt`로 설치하고, 가중치 파일 없이 가짜 ONNX 세션으로 같은 테스트를 돌립니다.
