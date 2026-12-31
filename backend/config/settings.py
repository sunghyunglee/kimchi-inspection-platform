import sys
from datetime import timedelta
from pathlib import Path

import environ

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(DEBUG=(bool, False))
environ.Env.read_env(BASE_DIR / ".env")


# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/5.2/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = env("SECRET_KEY")

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = env("DEBUG")

ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])


# Application definition

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # DRF
    "rest_framework",
    # apps
    "apps.accounts",
    "apps.devices",
    "apps.ai_gateway",
    "apps.inspections",
    "apps.alerts",
    "apps.analytics",
    # 개발용 도구 (모델 없음)
    "apps.simulator",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],  # 프로젝트 공통 templates
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

# .env의 DB_ 6개가 없으면 지금처럼 SQLite(backend/db.sqlite3)를 씀 (예시는 .env.example)
DATABASES = {
    "default": {
        "ENGINE": env("DB_ENGINE", default="django.db.backends.sqlite3"),
        "NAME": env("DB_NAME", default=str(BASE_DIR / "db.sqlite3")),
        "USER": env("DB_USER", default=""),
        "PASSWORD": env("DB_PASSWORD", default=""),
        "HOST": env("DB_HOST", default=""),
        "PORT": env("DB_PORT", default=""),
    }
}


# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = "ko-kr"

TIME_ZONE = "Asia/Seoul"

USE_I18N = True

USE_TZ = True


# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


AUTH_USER_MODEL = "accounts.User"

# 사진 파일 접근 경로 (화면의 판정 사진 주소가 이 경로로 시작)
MEDIA_URL = "/media/"
# 사진 파일 저장 폴더
MEDIA_ROOT = BASE_DIR / "media"
# 검사 카메라 사진 폴더 (frames/YYYY/MM/DD/HHMMSS.jpg), frame_ref는 MEDIA_ROOT 기준 경로
FRAME_DIR = MEDIA_ROOT / "frames"
# 검사 카메라 프로그램(Windows)이 사진을 보내는 카메라 API (/api/v1/camera/)
# 사람 로그인(JWT) 대신 머리글 X-Camera-Key를 이 값과 비교. 비어 있으면 카메라 API를 모두 거절(403)
# 값은 .env · Kubernetes Secret에만 둠 (저장소 · 로그에 넣지 않음)
CAMERA_KEY = env("CAMERA_KEY", default="")
# 사진 1장 최대 크기(바이트). 넘으면 413. 카메라 프로그램이 이 안으로 줄여 보냄
CAMERA_MAX_BYTES = 2_000_000
# 라즈베리파이 신호등이 1초마다 읽는 신호등 API (/api/v1/signal/status/, 읽기만)
# 머리글 X-Signal-Key를 이 값과 비교. 비어 있으면 모두 거절(403). 카메라 키와 따로 둠 (서로의 API는 못 씀)
# 값은 .env · Kubernetes Secret · Pi의 signal.key에만 둠 (저장소 · 로그에 넣지 않음)
SIGNAL_KEY = env("SIGNAL_KEY", default="")

# AI 서버 호출 (PL-02). AI_USE_MOCK이 True면 FastAPI를 부르지 않고 고정 응답을 씀
AI_USE_MOCK = env.bool("AI_USE_MOCK", default=True)
AI_SERVER_URL = env("AI_SERVER_URL", default="http://ai-server:8001")
# Mock 시각표 (AI_USE_MOCK일 때만, 개발·화면 확인용): 촬영 시각(한국 시간)별로 고정 응답 대신 다른 결과
# 예 "10:15=unknown,11:10-11:12=timeout,14:30=ng" (종류 ok·ng·unknown·blur·timeout), 비우면 늘 고정 응답
AI_MOCK_SCHEDULE = env("AI_MOCK_SCHEDULE", default="")
# 시도 1회 제한(초), 재시도 횟수(시도는 최대 4회), 재시도 전 대기(초)
AI_TIMEOUT_SEC = 5
AI_MAX_RETRY = 3
AI_RETRY_BACKOFF_SEC = [1, 2, 4]

# 판정 규칙 R1.0 (PL-03). 검출 저장 기준, NG 기준. 값을 바꾸면 RULE_VERSION을 올리고 지난 결과는 rejudge (PL-07)
DETECT_MIN_CONF = env.float("DETECT_MIN_CONF", default=0.3)
NG_CONF = env.float("NG_CONF", default=0.5)
RULE_VERSION = env("RULE_VERSION", default="R1.0")

# 경보 점검 (PL-05). 검사 공백·감시 카메라 점검 기준(분), "흐르는 중"·"최근 사진" 판단 창(초), 멈춘 요청 기준(분)
GAP_THRESHOLD_MIN = 5
MONITOR_NO_MOTION_MIN = 5
FLOW_WINDOW_SEC = 60
STALE_JOB_MIN = 2

# 검사 간격(초) = 검사 카메라가 사진 1장을 찍는 간격 = 회차 1칸 (BR-16). 없으면 60
# .env 한 줄을 바꾸고 다시 켜면 다음 [검사 시작]부터 적용 (가동 중인 세션은 시작할 때 값 그대로)
# 0 이하는 켤 때 거절, 30 미만은 주의 한 줄 (inspections/checks.py)
INSPECTION_INTERVAL_SEC = env.int("INSPECTION_INTERVAL_SEC", default=60)
# 감시 카메라 판단 (PL-08): Beat가 MONITOR_CHECK_SEC(초)마다 끊김 경보 · 자동 해소를 봄
# (라인 시뮬레이터도 이 주기로 감시 카메라 값을 씀). 영상이 MONITOR_OFFLINE_SEC(초) 넘게 없으면 끊김
MONITOR_CHECK_SEC = 10
MONITOR_OFFLINE_SEC = 30

# 마감 집계 (PL-06). 같은 날짜 마감 잠금을 기다리는 최대 시간(초), 넘으면 409 (12 문서 9장)
MART_LOCK_TIMEOUT_SEC = env.int("MART_LOCK_TIMEOUT_SEC", default=10)

# Celery (12 문서 5.2): 검사 요청 1건(PL-02 · 03)을 Worker가 따로 실행. 작업 큐(broker)는 Redis
# 로컬 Redis는 컨테이너 kimchi-redis (바깥 포트 6380). 작업 결과는 InspectionJob에 남기므로 Celery 결과 저장소는 안 씀
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6380/0")
CELERY_TASK_IGNORE_RESULT = True
# 작업을 끝낸 뒤에 큐에서 지움: Worker가 죽으면 작업이 큐로 돌아감 (두 번 실행은 PL-02 조건부 UPDATE가 막음)
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
# Worker 프로세스 하나가 미리 받아 두는 작업은 1개 (오래 걸리는 검사가 뒤 작업을 붙잡지 않게)
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
# 검사 1건 제한 시간(초). AI 호출 최악(시도 4번 + 쉼 1 · 2 · 4초)보다 길게
# soft를 넘으면 요청을 FAILED "time limit"으로 닫고, 강제 제한을 넘으면 Worker가 작업을 끊음 (남은 요청은 STALE_JOB_MIN이 정리)
CELERY_TASK_SOFT_TIME_LIMIT = 40
CELERY_TASK_TIME_LIMIT = 45

# Celery Beat 일정 (12 문서 9장): Beat는 정해진 때에 작업을 큐에 넣기만 하고, 실행은 Worker가 함
# 검사 접수: INSPECTION_CHECK_SEC마다 새 회차 사진이 있는지 봄. 검사 간격을 바꿔도 이 주기는 그대로
# 경보 점검: ALERT_CHECK_SEC마다. 감시 카메라 판단: MONITOR_CHECK_SEC마다
# 셋 다 Worker가 늦게 받으면 밀린 것은 버림 (expires, 다음 차례가 곧 옴)
INSPECTION_CHECK_SEC = 5
ALERT_CHECK_SEC = 60
CELERY_BEAT_SCHEDULE = {
    "create-inspection-job": {
        "task": "apps.inspections.tasks.create_inspection_job_task",
        "schedule": INSPECTION_CHECK_SEC,
        "options": {"expires": INSPECTION_CHECK_SEC},
    },
    "check-alerts": {
        "task": "apps.alerts.tasks.check_alerts_task",
        "schedule": ALERT_CHECK_SEC,
        "options": {"expires": ALERT_CHECK_SEC},
    },
    "watch-monitor-camera": {
        "task": "apps.alerts.tasks.watch_monitor_camera_task",
        "schedule": MONITOR_CHECK_SEC,
        "options": {"expires": MONITOR_CHECK_SEC},
    },
}

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"


REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=30),
    "REFRESH_TOKEN_LIFETIME": timedelta(hours=12),
    "ROTATE_REFRESH_TOKENS": False,
    "BLACKLIST_AFTER_ROTATION": False,
    "UPDATE_LAST_LOGIN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# 로그 (12 문서 473행): 우리 앱(apps.*) 로그를 JSON 1줄로 터미널에 찍음. 로그 파일은 만들지 않음
# 형식은 apps/common/logs.py 한 곳. Django · 다른 라이브러리 로그는 지금 모양 그대로
# 테스트 중에는 찍지 않음 (로그 내용은 테스트가 assertLogs로 따로 확인)
TESTING = sys.argv[1:2] == ["test"]
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"json": {"()": "apps.common.logs.JsonFormatter"}},
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "json",
            "level": "CRITICAL" if TESTING else "INFO",
        }
    },
    "loggers": {
        "apps": {"handlers": ["console"], "level": "INFO", "propagate": False},
        # Celery가 작업마다 찍는 받음 · 끝남 줄은 끔 (Beat가 5초마다 넣는 접수 작업으로 Worker 터미널이 덮임)
        # 검사 1건의 시작 · 끝은 우리 줄(task.started · task.done)이 task_id와 함께 남김. 실패 · 경고 줄은 그대로
        "celery.worker.strategy": {"level": "WARNING"},
        "celery.app.trace": {"level": "WARNING"},
        # Beat가 일을 보낼 때마다 찍는 "Sending due task" 줄도 끔 (1분에 19줄). 일은 그대로 보내고 오류 줄은 보임
        "celery.beat": {"level": "WARNING"},
    },
}

# 테스트 중에는 Celery 작업을 큐(Redis) · Worker 없이 그 자리에서 바로 실행 (CI에 Redis 없음)
# 작업 안 오류도 테스트에 그대로 올라오게 함. 큐에 못 넣는 경우는 테스트가 delay를 바꿔 끼워 확인
CELERY_TASK_ALWAYS_EAGER = TESTING
CELERY_TASK_EAGER_PROPAGATES = TESTING
