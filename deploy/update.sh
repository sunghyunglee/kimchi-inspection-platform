#!/usr/bin/env bash
# EC2에서 실행 (send.sh가 보내고 부름): 새 이미지를 올리고 AI 서버 컨테이너를 바꾼 뒤 ci/probe.py로 검사한다
# 검사가 실패하면 새 컨테이너를 지우고 이전 컨테이너를 다시 켠다 (EC2는 이전 버전 그대로)
# 사용: bash ~/kimchi14/<TAG>/update.sh <TAG>
# 자리: ~/kimchi14/<TAG>/ (image.tar.gz · ai.env · tag.txt · probe.py), 가중치 ~/kimchi14/models/exp6_hsvs04.onnx

# 명령이 하나라도 실패하면 멈춤
set -euo pipefail

# 이름 (수동 배포 때와 같음)
IMAGE=kimchi-ai-server
NAME=kimchi-ai
PREVIOUS=kimchi-ai-previous
WEIGHT="$HOME/kimchi14/models/exp6_hsvs04.onnx"

# 배포할 이미지 태그 받기 · 모양 확인
TAG="${1:?배포할 TAG를 입력하세요}"
[[ "$TAG" =~ ^[0-9a-f]{40}-[0-9]+-[0-9]+$ ]] || { echo "멈춤: TAG 모양이 다름 ($TAG)"; exit 1; }

# 배포 폴더로 이동
cd "$HOME/kimchi14"

# 배포 두 개가 겹치지 않게 잠금
exec 9> update.lock
flock -n 9 || { echo "멈춤: 다른 배포가 진행 중"; exit 1; }

# 이 버전 폴더로 이동
cd "$TAG"

# 버전 · 필요한 파일 · 가중치 확인
test "$(cat tag.txt)" = "$TAG"
test -s image.tar.gz
test -s ai.env
test -s probe.py
test -s "$WEIGHT" || { echo "멈춤: 가중치 없음 ($WEIGHT)"; exit 1; }

# 디스크 여유 확인 (이미지를 풀 자리, 1GB 미만이면 멈춤)
FREE_KB=$(df --output=avail -k "$HOME" | tail -1 | tr -d ' ')
[ "$FREE_KB" -gt 1048576 ] || { echo "멈춤: 디스크 여유 1GB 미만"; df -h /; exit 1; }

# 새 이미지 올리기 · 올라갔는지 확인
sudo -n docker load -i image.tar.gz
sudo -n docker image inspect "$IMAGE:$TAG" > /dev/null

# 지금 도는 AI 서버 컨테이너 (처음 것은 수동 배포로 켬)
OLD_ID=$(sudo -n docker inspect -f '{{.Id}}' "$NAME") || { echo "멈춤: $NAME 컨테이너 없음 (수동 배포 먼저)"; exit 1; }

# 지난 배포 때 남긴 이전 컨테이너 정리 (멈춘 것만 지움, 돌고 있으면 rm이 실패해 멈춤)
if sudo -n docker inspect "$PREVIOUS" > /dev/null 2>&1; then
    sudo -n docker rm "$PREVIOUS" > /dev/null
fi

# 지금 컨테이너는 이전 이름으로 남겨 둠 (실패하면 되돌릴 대상)
sudo -n docker rename "$OLD_ID" "$PREVIOUS"

echo "컨테이너 교체: $NAME → $IMAGE:$TAG"

# 이전 것 멈추기 → 새 것 켜기 → 검사 (셋 다 성공해야 배포 성공)
if sudo -n docker stop "$OLD_ID" > /dev/null &&
   sudo -n docker run -d --name "$NAME" --restart unless-stopped \
       --env-file ai.env \
       --log-opt max-size=5m --log-opt max-file=2 \
       -p 127.0.0.1:8001:8001 \
       -v "$WEIGHT:/app/models/exp6_hsvs04.onnx:ro" \
       "$IMAGE:$TAG" > /dev/null &&
   python3 probe.py 8001
then
    # 성공한 버전 적기 · 다 쓴 압축 파일 지우기
    echo "$TAG" > "$HOME/kimchi14/current"
    rm -f image.tar.gz

    # 옛 이미지 정리: 지금 버전과 되돌릴 직전 버전(kimchi-ai-previous)의 이미지만 남김
    # 배포마다 약 0.5GB씩 쌓여 디스크 여유가 1GB 아래로 내려가지 않게. 지우지 못한 것은 그대로 두고 배포는 성공
    KEEP_PREVIOUS=$(sudo -n docker inspect -f '{{.Config.Image}}' "$PREVIOUS" 2> /dev/null || true)
    for OLD_IMAGE in $(sudo -n docker images "$IMAGE" --filter dangling=false --format '{{.Repository}}:{{.Tag}}'); do
        if [ "$OLD_IMAGE" != "$IMAGE:$TAG" ] && [ "$OLD_IMAGE" != "$KEEP_PREVIOUS" ]; then
            if sudo -n docker image rm "$OLD_IMAGE" > /dev/null; then
                echo "옛 이미지 지움: $OLD_IMAGE"
            else
                echo "옛 이미지를 지우지 못함 (그대로 둠): $OLD_IMAGE"
            fi
        fi
    done

    sudo -n docker ps -a --filter "name=^/kimchi-ai" --format '{{.Names}} | {{.Image}} | {{.Status}}'
    df -h / | tail -1
    echo "배포 성공: $TAG"
else
    # 새 컨테이너 로그를 남기고 지운 뒤, 이전 컨테이너를 원래 이름으로 다시 켬
    echo "배포 실패: 이전 컨테이너로 되돌림"
    sudo -n docker logs --tail 30 "$NAME" 2>&1 || true
    sudo -n docker rm -f "$NAME" > /dev/null 2>&1 || true
    sudo -n docker rename "$OLD_ID" "$NAME"
    sudo -n docker start "$OLD_ID" > /dev/null
    sudo -n docker ps --filter "name=^/$NAME\$" --format '{{.Names}} | {{.Image}} | {{.Status}}'
    exit 1
fi
