#!/usr/bin/env bash
# PC에서 실행: 지금 커밋의 AI 서버 소스 · 검사 스크립트와 작업 폴더의 deploy.sh, 가중치를 Jetson ~/kimchi16/로 보낸다
# 그다음 Jetson 터미널에서 bash ~/kimchi16/src/deploy.sh (edge/jetson/README.md)
# 미리 있어야 하는 것: ~/.config/kimchi16/target (JETSON_IP · JETSON_USER, 저장소에 넣지 않음), ~/.ssh/known_hosts에 확인한 Jetson 지문
# 사용: 저장소 맨 위에서 bash edge/jetson/send.sh   (Jetson 비밀번호를 한 번 물음)
# 명령이 하나라도 실패하면 멈춤
set -euo pipefail
TARGET="$HOME/.config/kimchi16/target"
WEIGHT=ai-server/models/exp6_hsvs04.onnx
# 저장소 맨 위로 이동
cd "$(git rev-parse --show-toplevel)"
# Jetson 주소 · 계정 읽기 (화면에 찍지 않음)
test -f "$TARGET" || { echo "멈춤: $TARGET 없음 (edge/jetson/README.md 처음 한 번)"; exit 1; }
# shellcheck source=/dev/null
source "$TARGET"
: "${JETSON_IP:?$TARGET에 JETSON_IP가 없습니다}"
: "${JETSON_USER:?$TARGET에 JETSON_USER가 없습니다}"
# 보낼 커밋: AI 서버 · ci 폴더를 고친 채 커밋하지 않았으면 멈춤 (이미지 라벨의 커밋과 코드가 달라지므로)
REV=$(git rev-parse HEAD)
git diff --quiet HEAD -- ai-server ci || { echo "멈춤: ai-server · ci에 커밋하지 않은 변경이 있음"; exit 1; }
test -s "$WEIGHT" || { echo "멈춤: 가중치 없음 ($WEIGHT)"; exit 1; }
# Jetson에 둘 가중치 이름: 내용 sha256 앞 8자리를 붙임 (가중치가 바뀌어도 이전 컨테이너는 자기 가중치를 그대로 씀)
MODEL_FILE="exp6_hsvs04-$(sha256sum "$WEIGHT" | cut -c1-8).onnx"
# 보낼 것을 임시 폴더에 모으기 (끝나면 지움)
STAGE=$(mktemp -d)
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/src" "$STAGE/models"
# 커밋에 있는 파일만 (가상환경 · 캐시 · .env는 빠짐)
git archive HEAD ai-server ci/probe.py ci/ai.env.example | tar -x -C "$STAGE/src"
cp edge/jetson/deploy.sh "$STAGE/src/deploy.sh"
echo "$REV" > "$STAGE/src/revision.txt"
echo "$MODEL_FILE" > "$STAGE/src/model.txt"
cp "$WEIGHT" "$STAGE/models/$MODEL_FILE"
echo "보낼 커밋: $REV"
echo "보낼 가중치: $MODEL_FILE"
# 한 번에 보내기: Jetson의 src는 새로 받고 (이전 것은 지움), 가중치는 models/에 더함 (같은 이름은 같은 내용)
# 서버 지문은 처음 접속 때 확인한 known_hosts와 같을 때만 접속
tar -czf - -C "$STAGE" src models |
    ssh -o StrictHostKeyChecking=yes -o ConnectTimeout=10 "$JETSON_USER@$JETSON_IP" \
        'mkdir -p ~/kimchi16 && rm -rf ~/kimchi16/src && tar -xzf - -C ~/kimchi16 &&
         echo "받은 커밋: $(cat ~/kimchi16/src/revision.txt)" &&
         echo "받은 가중치 sha256 앞 8자리: $(sha256sum ~/kimchi16/models/"$(cat ~/kimchi16/src/model.txt)" | cut -c1-8)"'
echo "보내기 끝. Jetson 터미널에서: bash ~/kimchi16/src/deploy.sh"
