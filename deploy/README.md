# EC2 자동 배포 (AI 서버)

main에 `ai-server/` · `ci/` · `deploy/`나 `.github/workflows/ai-ci.yml`이 바뀌어 들어가면 AI CI가 이미지를 만들고 검사해 아티팩트로 보관한다.
PC에 켜 둔 `watch.sh`가 30초마다 그 결과를 확인해, 새로 성공한 버전만 EC2에 배포한다.

```text
main 반영 → AI CI (GitHub 서버: 이미지 · 가짜 모델 추론 검사 · 아티팩트 ai-<TAG>)
         → watch.sh (PC: 성공 확인 · 아티팩트 받기) → send.sh (PC → EC2 파일 보내기)
         → update.sh (EC2: 이미지 올리기 · 컨테이너 교체 · ci/probe.py 검사, 실패면 이전 컨테이너로 되돌림)
```

| 파일 | 어디서 | 하는 일 |
| --- | --- | --- |
| `watch.sh` | PC (터미널 하나에 켜 둠) | main의 AI CI 결과 확인 → 아티팩트를 `~/kimchi14-releases/<TAG>/`에 받기 → `send.sh` |
| `send.sh` | PC | `image.tar.gz` · `ai.env` · `tag.txt` · `ci/probe.py` · `update.sh`를 EC2 `~/kimchi14/<TAG>/`로 보내고 `update.sh` 실행 |
| `update.sh` | EC2 | `docker load` → 지금 컨테이너를 `kimchi-ai-previous`로 남기고 새 `kimchi-ai` 켜기 → 검사 → 성공이면 `~/kimchi14/current`에 TAG · 지금과 직전 이미지만 남기고 옛 이미지 지움 |

TAG = `커밋SHA-실행번호-시도번호` (ai-ci.yml과 같음). EC2에서 도는 이미지 태그의 앞부분이 `git rev-parse HEAD`와 같으면 그 커밋이 배포된 것

이미지 라벨 `org.opencontainers.image.revision`에도 같은 커밋 SHA가 들어 있음 (ai-ci.yml이 넣고 검사). EC2에서 확인: `sudo docker inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' kimchi-ai` (라벨을 넣기 전에 만든 이미지는 빈 값)

## 미리 있어야 하는 것

- EC2: 수동 배포를 한 번 끝낸 상태 (`kimchi-ai` 컨테이너, `~/kimchi14/current`, 가중치 `~/kimchi14/models/exp6_hsvs04.onnx`)
- PC: `gh` 로그인, `~/.config/kimchi14/target` (키 경로 · EC2 IP), `~/.ssh/known_hosts`에 확인한 EC2 지문 (모두 Git에 없음)
- 저장소 변수 `KIMCHI14_CD` = `true` (Settings → Secrets and variables → Actions → Variables): 자동 배포 스위치. `true`가 아니면 CI가 성공해도 배포하지 않음

## 켜기 · 끄기

```bash
# 저장소 맨 위에서 (main을 pull 해 둔 상태로: send.sh가 이 폴더의 ci/probe.py · deploy/update.sh를 보냄)
bash deploy/watch.sh
# 끄기: Ctrl+C
```

- 켤 때 EC2의 지금 버전(`~/kimchi14/current`)을 읽고, 그보다 새로 성공한 AI CI가 있으면 배포한다 (꺼 둔 사이 들어온 것도 켜면 배포됨)
- AI CI가 실패 · 취소면 배포하지 않음. main 최신 커밋이 아니라 AI CI의 최신 실행을 봄 (AI 서버와 상관없는 커밋은 AI CI를 돌리지 않으므로)
- 배포가 실패하면 EC2는 이전 버전 그대로이고 감시는 계속된다. 다시 시도하려면 watch.sh를 다시 켬

## 손으로 하기

- 받아 둔 버전을 다시 보내기 · 이전 버전으로 돌아가기: `bash deploy/send.sh <TAG>` (`~/kimchi14-releases/<TAG>/`에 파일이 있을 때)
- 가중치는 보내지 않음 (Git · 아티팩트에 없음). 가중치를 바꿀 때는 수동 배포 순서로 EC2 `~/kimchi14/models/`에 올림
- 실패한 버전의 EC2 폴더에는 `image.tar.gz`가 남음 (다시 시도용, 그 이미지는 다음 배포가 성공할 때 지워짐)
- EC2에는 이미지가 두 개(지금 · 직전)만 남으므로 더 이전 버전으로 돌아갈 때는 PC `~/kimchi14-releases/<TAG>/`의 파일로 `send.sh`. PC 쪽은 백업이라 자동으로 지우지 않음 (버전마다 약 160MB, 필요 없으면 손으로 지움)

## 주의

- 교체하는 몇 초 동안 AI 서버가 멈춤: 터널 Pod `ec2-link`가 잠깐 Not Ready가 될 수 있고 그 사이 검사는 AI 재시도를 함 → 검사 중이 아닐 때 배포 권장 (터널은 `k8s/README.md` 「EC2 AI 서버 (터널)」)
- EC2를 껐다 켜면 IP가 바뀜 → target · known_hosts · 터널 Secret을 고친 뒤 watch.sh를 다시 켬
- 저장소가 공개라 배포 job을 GitHub Actions에 두지 않음: 외부 PR이 PC · EC2에서 코드를 돌리지 못하게. PC Runner(self-hosted)는 등록만 해 두고 쓸 때만 켬, 모든 워크플로는 GitHub 서버(`ubuntu-latest`)에서만 돎, 외부 기여자 PR의 워크플로는 승인해야 돎 (Settings → Actions → General)
