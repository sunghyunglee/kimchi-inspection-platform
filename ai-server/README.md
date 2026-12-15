# AI 서버 (김치 이물 검출)

검사 카메라 사진 1장을 받아 YOLO 모델로 이물을 찾고, 결과를 JSON으로 돌려주는 FastAPI 서버입니다.
판정(OK · NG · UNKNOWN)과 저장은 Django(backend)가 하고, 이 서버는 추론만 합니다.

## 폴더

| 경로 | 하는 일 |
|---|---|
| `main.py` | 앱을 만들고 주소를 연결, 켤 때 미리 추론 1회 |
| `api/predict.py` | 주소: `GET /health` |
| `schemas/predict_schema.py` | 응답 모양 |
| `models/yolo_model.py` | 가중치 파일을 켤 때 한 번 읽음, model_key · 추론 설정 · 이물 종류 대응표 |
| `check_model.py` | 서버 없이 모델만 돌려 보는 확인용 |
| `tests/` | 테스트 (가짜 모델을 써서 가중치 파일 없이 돎) |

## 가중치 파일

- `models/exp6_hsvs04.pt` 에 둡니다. 저장소에는 올리지 않습니다 (`.gitignore`의 `*.pt`).
- 지금 모델은 개선 중인 임시 모델이고, model_key는 `kimchi-yolo11n-640-tmp1` 입니다.
- 파일이 없으면 서버는 켜지지만 `/health`가 503을 돌려줍니다.

## 설치 (ai-server 폴더에서)

```bash
uv venv --python 3.11
source .venv/bin/activate
uv pip install -r requirements.txt
```

## 모델만 따로 확인

```bash
python check_model.py 사진1.jpg 사진2.jpg
```

사진마다 크기, 추론 시간, 박스(class_id · 이름 · 점수 · 좌표)가 나옵니다.

## 서버 켜기

```bash
uvicorn main:app --host 127.0.0.1 --port 8001
```

- 켤 때 `[MODEL READY] model_key=... warmup_ms=...` 로그가 한 번 나옵니다.
- 같은 PC에서만 받습니다 (127.0.0.1). 브라우저는 이 서버를 직접 부르지 않고, Django가 부릅니다.
- Swagger: http://127.0.0.1:8001/docs

## 확인

```bash
curl http://127.0.0.1:8001/health
```

- 정상 (200): `{"status":"ok","model_key":"kimchi-yolo11n-640-tmp1"}`
- 모델 없음 (503): `{"error":"model_not_loaded","detail":"모델을 읽지 못했습니다"}`

## 테스트

```bash
uv pip install -r requirements-test.txt
python -m pytest
```

CI는 가중치 파일 없이 `requirements-test.txt`만 설치해서 같은 테스트를 돌립니다.
