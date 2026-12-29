# FastAPI AI 서버 이미지 (YOLO 추론, ONNX Runtime CPU)
# Python은 PC .venv · CI와 같은 3.11
# PyTorch · Ultralytics는 넣지 않음 (.pt → .onnx 변환은 PC backend에서)
FROM python:3.11-slim

# 로그를 버퍼 없이 바로 출력, .pyc 파일을 만들지 않음
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# 컨테이너 안 작업 폴더 (main.py가 놓이는 곳)
WORKDIR /app

# 라이브러리: FastAPI · ONNX Runtime · OpenCV(화면 없는 headless판이라 apt 설치 필요 없음)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# ai-server 소스 (.dockerignore에 적은 것은 빠짐, 가중치 .onnx는 실행할 때 읽기 전용으로 연결)
COPY . .

# FastAPI가 컨테이너 안에서 듣는 포트
EXPOSE 8001

# PC에서 쓰던 uvicorn 실행. 다른 컨테이너에서 들어오게 0.0.0.0
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]

# 어느 커밋으로 만든 이미지인지 표시 (OCI 표준 라벨): CI가 커밋 SHA를 넘기고, PC에서 그냥 만들면 local
# 맨 끝에 두어 커밋이 바뀌어도 위의 층(라이브러리 설치 등)은 캐시를 그대로 씀
ARG REVISION=local
LABEL org.opencontainers.image.revision=$REVISION
