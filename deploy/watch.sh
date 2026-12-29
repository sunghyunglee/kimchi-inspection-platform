#!/usr/bin/env bash
# PC에서 켜 두는 자동 배포 감시: main의 AI CI가 새로 성공하면 그 아티팩트를 받아 EC2에 배포한다 (send.sh)
# 사용: 저장소 맨 위에서 bash deploy/watch.sh   (끄기: Ctrl+C)
# 저장소가 공개라 GitHub Actions가 PC · EC2에 들어오는 배포 job은 두지 않고, 이 PC가 30초마다 GitHub에 물어본다
# 미리 있어야 하는 것: gh 로그인, ~/.config/kimchi14/target, 저장소 변수 KIMCHI14_CD=true (자동 배포 스위치)

# 명령이 하나라도 실패하면 멈춤 (GitHub 조회 · 배포 실패는 아래에서 따로 처리하고 감시는 계속)
set -euo pipefail

# 저장소 맨 위 폴더로 이동
cd "$(dirname "$0")/.."

# EC2 접속 정보 불러오기
source "$HOME/.config/kimchi14/target"

# 시각을 붙여 찍기 (배포 기록용)
log() { echo "[$(date '+%F %T')] $*"; }

# 이 저장소 이름 (owner/repo)
REPO=$(gh repo view --json nameWithOwner -q .nameWithOwner)

# main에 들어간 커밋의 가장 최근 AI CI 실행: 실행 번호 · 시도 번호 · 커밋 SHA · 상태 · 결과
latest_ci() {
    gh api "repos/$REPO/actions/workflows/ai-ci.yml/runs?branch=main&event=push&per_page=1" \
        --jq '.workflow_runs[0] | [.id, .run_attempt, .head_sha, .status, (.conclusion // "-")] | @tsv'
}

# 자동 배포 스위치 값 (Settings → Secrets and variables → Actions → Variables), 없으면 "없음"
cd_switch() {
    gh api "repos/$REPO/actions/variables/KIMCHI14_CD" --jq .value 2> /dev/null || echo "없음"
}

# EC2에 지금 배포된 버전 (수동 배포 · 지난 배포가 ~/kimchi14/current에 적어 둠)
if ! CURRENT=$(ssh -i "$KEY" -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes -o BatchMode=yes -o ConnectTimeout=10 \
    ubuntu@"$EC2_IP" 'cat ~/kimchi14/current'); then
    log "멈춤: EC2에서 지금 버전을 읽지 못함 (EC2가 켜져 있는지 · IP가 바뀌었는지)"
    exit 1
fi

# 이미 배포된 실행 = 지금 버전의 "실행번호-시도번호" → 이보다 새로 성공한 실행만 배포
# (main 최신 커밋과는 비교하지 않음: docs처럼 AI 서버와 상관없는 커밋은 AI CI를 안 돌려 비교하면 배포를 놓침)
SEEN="${CURRENT#*-}"

log "자동 배포 감시 시작: $REPO"
log "EC2 지금 버전: ${CURRENT:0:7} (실행 $SEEN)"
log "main의 AI CI가 새로 성공하면 EC2에 배포합니다. 끄기: Ctrl+C"

# 30초마다 확인
while sleep 30; do

    # GitHub 조회가 잠깐 실패해도 감시는 계속
    if ! INFO=$(latest_ci); then
        log "GitHub 조회 실패: 30초 뒤 다시"
        continue
    fi
    read -r ID ATTEMPT SHA STATUS CONCLUSION <<< "$INFO"

    # 아직 도는 중이면 기다림
    [[ "$STATUS" == "completed" ]] || continue

    # 이미 본 실행이면 건너뜀
    [[ "$ID-$ATTEMPT" != "$SEEN" ]] || continue
    SEEN="$ID-$ATTEMPT"

    # CI가 성공하지 않았으면 (실패 · 취소) 배포하지 않음
    if [[ "$CONCLUSION" != "success" ]]; then
        log "AI CI 결과 $CONCLUSION: 배포하지 않음 (${SHA:0:7}, 실행 $ID-$ATTEMPT)"
        continue
    fi

    # 자동 배포 스위치가 true가 아니면 배포하지 않음
    SWITCH=$(cd_switch)
    if [[ "$SWITCH" != "true" ]]; then
        log "자동 배포 스위치 KIMCHI14_CD = $SWITCH: 배포하지 않음 (${SHA:0:7}, 실행 $ID-$ATTEMPT)"
        continue
    fi

    # CI가 만든 이미지 태그 (ai-ci.yml과 같은 모양)
    TAG="$SHA-$ID-$ATTEMPT"
    log "AI CI 성공: $TAG"

    # 아티팩트 내려받기 (이미 받아 둔 버전이면 건너뜀)
    D="$HOME/kimchi14-releases/$TAG"
    if [[ "$(cat "$D/tag.txt" 2> /dev/null)" != "$TAG" ]]; then
        rm -rf "$D"
        mkdir -p "$D"
        if ! gh run download "$ID" --repo "$REPO" --name "ai-$TAG" --dir "$D"; then
            log "아티팩트 내려받기 실패: 배포하지 않음 (다시 하려면 watch.sh를 다시 켬)"
            continue
        fi
    fi

    # EC2로 보내고 교체 (실패하면 EC2는 이전 버전 그대로, 감시는 계속)
    if bash deploy/send.sh "$TAG"; then
        log "CD 자동 배포 완료: $TAG"
    else
        log "CD 자동 배포 실패: EC2는 이전 버전 그대로 (위 로그 확인, 다시 하려면 watch.sh를 다시 켬)"
    fi
done
