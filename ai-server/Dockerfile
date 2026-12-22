# FastAPI AI 서버 이미지 (YOLO 추론)
# Python은 PC .venv · CI와 같은 3.11
FROM python:3.11-slim

# 로그를 버퍼 없이 바로 출력, .pyc 파일을 만들지 않음
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# 컨테이너 안 작업 폴더 (main.py가 놓이는 곳)
WORKDIR /app

# OpenCV(opencv-python)가 읽을 때 필요한 시스템 라이브러리
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# PyTorch · 라이브러리: CPU판(기본)과 GPU판 중 하나 (빌드 값 AI_DEVICE, 직접 빌드할 때는 --build-arg AI_DEVICE=gpu)
#   cpu: PyTorch CPU판을 먼저 설치하고, requirements.txt에서 GPU 전용 줄(nvidia-* · cuda-* · triton)만 빼고 설치
#        1분에 사진 1장이라 CPU로 충분하고 이미지가 몇 GB 작음
#   gpu: PC .venv와 똑같이 requirements.txt 그대로 (CUDA판 PyTorch)
# torch · torchvision 버전은 두 판 모두 requirements.txt에 적힌 값을 씀
ARG AI_DEVICE=cpu
COPY requirements.txt .
RUN case "$AI_DEVICE" in \
        cpu) pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu \
                 $(grep -E "^(torch|torchvision)==" requirements.txt) \
             && grep -v -E "^(nvidia-|cuda-|triton==)" requirements.txt > /tmp/requirements-cpu.txt \
             && pip install --no-cache-dir -r /tmp/requirements-cpu.txt ;; \
        gpu) pip install --no-cache-dir -r requirements.txt ;; \
        *) echo "AI_DEVICE는 cpu 또는 gpu" && exit 1 ;; \
    esac

# ai-server 소스 (.dockerignore에 적은 것은 빠짐, 가중치 .pt는 compose.yaml이 볼륨으로 연결)
COPY . .

# FastAPI가 컨테이너 안에서 듣는 포트
EXPOSE 8001

# PC에서 쓰던 uvicorn 실행. 다른 컨테이너에서 들어오게 0.0.0.0
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
