#!/usr/bin/env bash
# Jetson에서 실행 (PC의 edge/jetson/send.sh가 보낸 ~/kimchi16/src로): ARM64 AI 서버 이미지를 만들고 컨테이너를 바꾼 뒤 ci/probe.py로 검사한다
# 검사가 실패하면 새 컨테이너를 지우고 이전 컨테이너를 다시 켠다 (처음 배포라 이전 것이 없으면 새 것만 지움)
# 사용: bash ~/kimchi16/src/deploy.sh   (sudo 비밀번호를 처음에 한 번 물음)
# 자리: ~/kimchi16/src/ (ai-server · ci/probe.py · ci/ai.env.example · revision.txt · model.txt), 가중치 ~/kimchi16/models/exp6_hsvs04-<sha256 앞 8자리>.onnx
# 명령이 하나라도 실패하면 멈춤
set -euo pipefail
# 이름 (EC2와 같은 이미지 · 컨테이너 이름)
IMAGE=kimchi-ai-server
NAME=kimchi-ai
PREVIOUS=kimchi-ai-previous
BASE="$HOME/kimchi16"
# PC Kubernetes의 Worker · Prometheus가 같은 Wi-Fi로 부르는 포트 (k8s/13-jetson.yaml)
PORT=8001
# 배포 폴더로 이동
cd "$BASE"
# 배포 두 개가 겹치지 않게 잠금
exec 9> deploy.lock
flock -n 9 || { echo "멈춤: 다른 배포가 진행 중"; exit 1; }
# 보낸 커밋 · 필요한 파일 · 가중치 확인
REV=$(cat src/revision.txt)
[[ "$REV" =~ ^[0-9a-f]{40}$ ]] || { echo "멈춤: src/revision.txt 모양이 다름 ($REV)"; exit 1; }
test -s src/ai-server/Dockerfile
test -s src/ci/probe.py
test -s src/ci/ai.env.example
# 가중치: 이름에 붙은 sha256 앞 8자리와 실제 파일이 같아야 함 (보내는 중 깨졌으면 컨테이너를 바꾸기 전에 멈춤)
MODEL_FILE=$(cat src/model.txt)
[[ "$MODEL_FILE" =~ ^exp6_hsvs04-([0-9a-f]{8})\.onnx$ ]] || { echo "멈춤: src/model.txt 모양이 다름 ($MODEL_FILE)"; exit 1; }
WEIGHT="$BASE/models/$MODEL_FILE"
test -s "$WEIGHT" || { echo "멈춤: 가중치 없음 ($WEIGHT)"; exit 1; }
[ "$(sha256sum "$WEIGHT" | cut -c1-8)" = "${BASH_REMATCH[1]}" ] || { echo "멈춤: 가중치 내용이 이름의 sha256과 다름 (send.sh로 다시 보내기)"; exit 1; }
echo "가중치: $MODEL_FILE (sha256 확인)"
# 디스크 여유 확인 (이미지를 만드는 동안 1~1.5GB를 씀, 2GB 미만이면 멈춤)
FREE_KB=$(df --output=avail -k "$HOME" | tail -1 | tr -d ' ')
[ "$FREE_KB" -gt 2097152 ] || { echo "멈춤: 디스크 여유 2GB 미만"; df -h /; exit 1; }
# sudo 비밀번호는 여기서 한 번만 물음 (뒤의 docker 명령은 이어서 씀)
sudo -v
# 이 장비에서 이미지 만들기 (Jetson = ARM64용). 이미지 라벨에 커밋을 넣음
echo "이미지 만들기: $IMAGE:$REV"
sudo docker build --build-arg REVISION="$REV" -t "$IMAGE:$REV" src/ai-server
sudo docker image inspect -f '이미지: {{.Architecture}} · 라벨 {{index .Config.Labels "org.opencontainers.image.revision"}}' "$IMAGE:$REV"
# 컨테이너 환경 파일 (비밀값 없음, 시험 스위치 0)
cp src/ci/ai.env.example ai.env
# 지금 도는 AI 서버 컨테이너 (처음 배포면 빈 값)
OLD_ID=$(sudo docker inspect -f '{{.Id}}' "$NAME" 2> /dev/null || true)
if [ -n "$OLD_ID" ]; then
    # 지난 배포 때 남긴 이전 컨테이너 정리 (멈춘 것만 지움, 돌고 있으면 rm이 실패해 멈춤)
    if sudo docker inspect "$PREVIOUS" > /dev/null 2>&1; then
        sudo docker rm "$PREVIOUS" > /dev/null
    fi
    # 지금 컨테이너는 이전 이름으로 남겨 둠 (실패하면 되돌릴 대상)
    sudo docker rename "$OLD_ID" "$PREVIOUS"
fi
echo "컨테이너 교체: $NAME → $IMAGE:$REV"
# 이전 것 멈추기 → 새 것 켜기 → 검사 (모두 성공해야 배포 성공)
# 포트는 Wi-Fi 주소를 정하지 않고 열어 둠: 공유기가 Jetson 주소를 바꿔도 재부팅 뒤 그대로 켜짐
if { [ -z "$OLD_ID" ] || sudo docker stop "$OLD_ID" > /dev/null; } &&
   sudo docker run -d --name "$NAME" --restart unless-stopped \
       --env-file ai.env \
       --log-opt max-size=5m --log-opt max-file=2 \
       -p "$PORT:8001" \
       -v "$WEIGHT:/app/models/exp6_hsvs04.onnx:ro" \
       "$IMAGE:$REV" > /dev/null &&
   python3 src/ci/probe.py "$PORT" --wait 120
then
    # 성공한 커밋 적기
    echo "$REV" > current
    # 옛 가중치 정리: 지금 것과 되돌릴 직전 컨테이너가 쓰는 것만 남김
    KEEP_WEIGHT=$(sudo docker inspect -f '{{range .Mounts}}{{.Source}}{{end}}' "$PREVIOUS" 2> /dev/null || true)
    for OLD_WEIGHT in "$BASE"/models/exp6_hsvs04-*.onnx; do
        if [ "$OLD_WEIGHT" != "$WEIGHT" ] && [ "$OLD_WEIGHT" != "$KEEP_WEIGHT" ]; then
            rm -f "$OLD_WEIGHT" && echo "옛 가중치 지움: ${OLD_WEIGHT##*/}"
        fi
    done
    # 옛 이미지 정리: 지금 버전과 되돌릴 직전 버전(kimchi-ai-previous)의 이미지만 남김 (SD 카드 여유를 지킴)
    KEEP_PREVIOUS=$(sudo docker inspect -f '{{.Config.Image}}' "$PREVIOUS" 2> /dev/null || true)
    for OLD_IMAGE in $(sudo docker images "$IMAGE" --filter dangling=false --format '{{.Repository}}:{{.Tag}}'); do
        if [ "$OLD_IMAGE" != "$IMAGE:$REV" ] && [ "$OLD_IMAGE" != "$KEEP_PREVIOUS" ]; then
            if sudo docker image rm "$OLD_IMAGE" > /dev/null; then
                echo "옛 이미지 지움: $OLD_IMAGE"
            else
                echo "옛 이미지를 지우지 못함 (그대로 둠): $OLD_IMAGE"
            fi
        fi
    done
    sudo docker ps -a --filter "name=^/kimchi-ai" --format '{{.Names}} | {{.Image}} | {{.Status}}'
    df -h / | tail -1
    echo "배포 성공: $REV"
else
    # 새 컨테이너 로그를 남기고 지운 뒤, 이전 컨테이너가 있으면 원래 이름으로 다시 켬 (이전 가중치 파일도 그대로 있음)
    echo "배포 실패: 이전 컨테이너로 되돌림"
    # /health 기다린 줄은 빼고 마지막 30줄 (모델을 못 읽었으면 model.load_failed가 보임)
    sudo docker logs --tail 300 "$NAME" 2>&1 | grep -v '"GET /health' | tail -30 || true
    sudo docker rm -f "$NAME" > /dev/null 2>&1 || true
    if [ -n "$OLD_ID" ]; then
        sudo docker rename "$OLD_ID" "$NAME"
        sudo docker start "$OLD_ID" > /dev/null
    fi
    sudo docker ps -a --filter "name=^/kimchi-ai" --format '{{.Names}} | {{.Image}} | {{.Status}}'
    exit 1
fi
