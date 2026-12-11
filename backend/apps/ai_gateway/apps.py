from django.apps import AppConfig


class AiGatewayConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.ai_gateway"

    def ready(self):
        # Mock 시각표 형식 검사 등록
        from . import checks  # noqa: F401
