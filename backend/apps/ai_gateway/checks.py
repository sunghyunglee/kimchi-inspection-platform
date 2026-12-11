from django.conf import settings
from django.core.checks import Error, register

from .services import parse_mock_schedule


@register()
def check_mock_schedule(app_configs, **kwargs):
    """
    AI_MOCK_SCHEDULE 형식 검사: 잘못 적었으면 runserver·simulate_line·check가 시작할 때 알려 줌
    """
    try:
        parse_mock_schedule(settings.AI_MOCK_SCHEDULE)
    except ValueError as error:
        return [Error(f"AI_MOCK_SCHEDULE: {error}", id="ai_gateway.E001")]
    return []
