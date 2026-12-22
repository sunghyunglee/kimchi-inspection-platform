# Django 웹 서버 · Celery Worker · Celery Beat가 함께 쓰는 이미지
# 서비스마다 다른 실행 명령은 compose.yaml의 command로 정함
# Python은 PC .venv · CI와 같은 3.11
FROM python:3.11-slim

# 로그를 버퍼 없이 바로 출력, .pyc 파일을 만들지 않음
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# 컨테이너 안 작업 폴더 (manage.py가 놓이는 곳)
WORKDIR /app

# 라이브러리 먼저: requirements.txt가 그대로면 코드만 바뀌어도 이 층은 다시 설치하지 않음
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# backend 소스 (.dockerignore에 적은 것은 빠짐)
COPY . .

# Django가 컨테이너 안에서 듣는 포트 (PC로 여는 것은 compose.yaml의 ports)
EXPOSE 8000

# 기본 실행 = PC에서 쓰던 runserver. 다른 컨테이너 · PC에서 들어오게 0.0.0.0
CMD ["python", "manage.py", "runserver", "0.0.0.0:8000"]
