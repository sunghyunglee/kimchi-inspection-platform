#!/usr/bin/env bash
# PC에서 실행: 작업 폴더의 신호등 프로그램 4개와 신호등 키(.env의 SIGNAL_KEY)를 Pi ~/kimchi-signal/로 보낸다
# Pi에서 sha256을 대조하고, 키 파일은 Pi 계정만 읽게(600) 둔다. 키 값은 화면에 찍지 않는다
# 미리 있어야 하는 것: ~/.config/kimchi16/raspberry (PI_IP · PI_USER, 저장소에 넣지 않음), ~/.ssh/known_hosts에 확인한 Pi 지문
# 사용: 저장소 맨 위에서 bash edge/raspberry/send.sh   (Pi 비밀번호를 한 번 물음)
# 명령이 하나라도 실패하면 멈춤
set -euo pipefail
TARGET="$HOME/.config/kimchi16/raspberry"
FILES=(app.py check_rules.py index.html test_check_rules.py)
# 저장소 맨 위로 이동
cd "$(git rev-parse --show-toplevel)"
# Pi 주소 · 계정 읽기 (화면에 찍지 않음)
test -f "$TARGET" || { echo "멈춤: $TARGET 없음 (edge/raspberry/README.md 처음 한 번)"; exit 1; }
# shellcheck source=/dev/null
source "$TARGET"
: "${PI_IP:?$TARGET에 PI_IP가 없습니다}"
: "${PI_USER:?$TARGET에 PI_USER가 없습니다}"
# 신호등 키: .env의 마지막 SIGNAL_KEY= 줄 (감싼 따옴표는 뺌)
KEY=$(sed -n 's/^SIGNAL_KEY=//p' .env | tail -n 1 | sed "s/^[\"']//; s/[\"']\$//")
test -n "$KEY" || { echo "멈춤: .env에 SIGNAL_KEY 값이 없음 (k8s/README.md 「신호등」)"; exit 1; }
# 보낼 것을 임시 폴더에 모으기 (끝나면 지움)
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
mkdir "$STAGE/kimchi-signal"
for name in "${FILES[@]}"; do
    cp "edge/raspberry/$name" "$STAGE/kimchi-signal/$name"
done
(cd "$STAGE/kimchi-signal" && sha256sum "${FILES[@]}" > SHA256SUMS)
(umask 077 && printf '%s\n' "$KEY" > "$STAGE/kimchi-signal/signal.key")
unset KEY
echo "보낼 파일 (sha256 앞 8자리):"
(cd "$STAGE/kimchi-signal" && sha256sum "${FILES[@]}" | cut -c1-8,65-)
# 한 번에 보내고 Pi에서 대조: 서버 지문은 처음 접속 때 확인한 known_hosts와 같을 때만 접속
tar -czf - -C "$STAGE" kimchi-signal |
    ssh -o StrictHostKeyChecking=yes -o ConnectTimeout=10 "$PI_USER@$PI_IP" \
        'tar -xzf - -C ~ && chmod 600 ~/kimchi-signal/signal.key &&
         cd ~/kimchi-signal && sha256sum -c SHA256SUMS'
echo "보내기 끝. Pi 터미널에서: cd ~/kimchi-signal && python3 -u app.py"
