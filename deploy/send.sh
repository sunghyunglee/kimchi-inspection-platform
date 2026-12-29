#!/usr/bin/env bash
# PC에서 실행: CI가 만든 배포 파일(아티팩트)을 EC2로 보내고, EC2에서 update.sh로 AI 서버를 바꾼다
# 사용: bash deploy/send.sh <TAG>   (TAG = 커밋SHA-실행번호-시도번호, 보통은 watch.sh가 부름)
# 미리 있어야 하는 것: ~/.config/kimchi14/target (KEY · EC2_IP, 저장소에 넣지 않음),
#   ~/kimchi14-releases/<TAG>/ (gh run download로 받은 image.tar.gz · ai.env · tag.txt), known_hosts의 EC2 지문
# 가중치(.onnx)는 보내지 않음: EC2 ~/kimchi14/models/에 있는 파일을 그대로 씀 (바꿀 때만 수동 배포 순서로)

# 명령이 하나라도 실패하면 멈춤
set -euo pipefail

# 저장소 맨 위 폴더로 이동 (ci/probe.py · deploy/update.sh를 여기서 보냄)
cd "$(dirname "$0")/.."

# EC2 접속 정보 불러오기
source "$HOME/.config/kimchi14/target"

# 배포할 이미지 태그 받기 · 모양 확인
TAG="${1:?배포할 TAG를 입력하세요}"
[[ "$TAG" =~ ^[0-9a-f]{40}-[0-9]+-[0-9]+$ ]] || { echo "멈춤: TAG 모양이 다름 ($TAG)"; exit 1; }

# 내려받은 배포 파일 자리 · 버전 확인
D="$HOME/kimchi14-releases/$TAG"
test "$(cat "$D/tag.txt")" = "$TAG" || { echo "멈춤: $D/tag.txt가 TAG와 다름"; exit 1; }

# SSH 옵션: known_hosts에 지문이 없거나 다른 서버면 멈춤, 비밀번호는 묻지 않음
SSH_OPTIONS=(
    -i "$KEY"
    -o IdentitiesOnly=yes
    -o StrictHostKeyChecking=yes
    -o BatchMode=yes
    -o ConnectTimeout=10
)

echo "EC2로 보내기: $TAG"

# EC2에 이 버전 폴더 만들기
ssh "${SSH_OPTIONS[@]}" ubuntu@"$EC2_IP" "mkdir -p ~/kimchi14/$TAG"

# 이미지 · 실행 설정 · 태그 · 검사 파일 · 교체 스크립트 보내기
scp "${SSH_OPTIONS[@]}" \
    "$D/image.tar.gz" \
    "$D/ai.env" \
    "$D/tag.txt" \
    ci/probe.py \
    deploy/update.sh \
    ubuntu@"$EC2_IP":kimchi14/"$TAG"/

# EC2에서 교체 실행 (실패하면 update.sh가 이전 컨테이너를 다시 켜고 1로 끝남 → 이 스크립트도 실패)
ssh "${SSH_OPTIONS[@]}" ubuntu@"$EC2_IP" "bash ~/kimchi14/$TAG/update.sh $TAG"
