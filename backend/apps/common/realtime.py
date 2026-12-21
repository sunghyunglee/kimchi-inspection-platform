import logging

from apps.common.logs import log_event

logger = logging.getLogger("apps.realtime")


def broadcast(message_type, data):
    """
    PL-04 실시간 전송. Channels 단계 전까지는 로그만 남김
    transaction.on_commit 안에서만 부른다 (롤백된 데이터가 화면에 뜨지 않게)
    """
    # 요청마다 여러 줄이라 DEBUG (보통은 찍히지 않음, 지금까지도 터미널에 안 보이던 줄)
    log_event(logger, "broadcast", logging.DEBUG, type=message_type, data=data)
