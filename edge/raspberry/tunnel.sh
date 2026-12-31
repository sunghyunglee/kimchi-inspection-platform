#!/usr/bin/env bash
# PC에서 실행하고 창은 열어 둠 (Ctrl+C로 끊음). SSH 터널 하나로 두 방향을 잇는다
# - Pi 안 127.0.0.1:18000 → 이 PC 127.0.0.1:18000 (Django port-forward): Pi 신호등이 신호등 API를 읽는 길
# - 이 PC 127.0.0.1:18080 → Pi 안 127.0.0.1:8080 (신호등 화면): PC 브라우저로 보는 길
# 미리: PC 터미널에 Django port-forward 18000을 켜 둠 (k8s/README.md 「화면 · 카메라」), Pi 주소 · 계정 파일 (send.sh와 같음)
# 사용: 저장소 맨 위에서 bash edge/raspberry/tunnel.sh   (Pi 비밀번호를 한 번 물음, 그 뒤 아무것도 안 찍히면 연결된 것)
set -euo pipefail
TARGET="$HOME/.config/kimchi16/raspberry"
test -f "$TARGET" || { echo "멈춤: $TARGET 없음 (edge/raspberry/README.md 처음 한 번)"; exit 1; }
# shellcheck source=/dev/null
source "$TARGET"
: "${PI_IP:?$TARGET에 PI_IP가 없습니다}"
: "${PI_USER:?$TARGET에 PI_USER가 없습니다}"
echo "터널 켜는 중 (끊으면 신호등 켜짐 확인 1번 플랫폼이 10초 뒤 빨강)"
exec ssh -NT -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 \
    -o StrictHostKeyChecking=yes -o ConnectTimeout=10 \
    -R 127.0.0.1:18000:127.0.0.1:18000 -L 127.0.0.1:18080:127.0.0.1:8080 \
    "$PI_USER@$PI_IP"
