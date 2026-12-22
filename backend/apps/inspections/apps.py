from django.apps import AppConfig


class InspectionsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.inspections"

    def ready(self):
        # 검사 간격 설정값 확인 등록
        from . import checks  # noqa: F401
