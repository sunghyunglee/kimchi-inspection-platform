import logging

logger = logging.getLogger("apps.realtime")


def broadcast(message_type, data):
    """
    PL-04 실시간 전송. Channels 단계 전까지는 로그만 남김
    transaction.on_commit 안에서만 부른다 (롤백된 데이터가 화면에 뜨지 않게)
    """
    logger.info("broadcast %s %s", message_type, data)
