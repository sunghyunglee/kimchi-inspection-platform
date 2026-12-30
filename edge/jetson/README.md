# Jetson AI 서버 (손으로 배포)

PC Kubernetes(Django · Worker · Beat · DB · 모니터링)는 그대로 두고, AI 서버만 같은 Wi-Fi(공유기)에 있는 Jetson에서 돌린다.
GitHub AI CI가 만드는 이미지는 x86용이라 Jetson(ARM64)에서 못 쓴다 → main 소스를 Jetson에 보내 Jetson에서 이미지를 만든다.

```text
PC Worker · Prometheus → http://jetson-ai:8001 (k8s/13-jetson.yaml) → Wi-Fi → Jetson 8001: kimchi-ai (FastAPI · ONNX Runtime CPU)
```

| 파일 | 어디서 | 하는 일 |
| --- | --- | --- |
| `send.sh` | PC | 지금 커밋의 `ai-server/` · `ci/probe.py` · `ci/ai.env.example`, 작업 폴더의 `deploy.sh`, 가중치를 Jetson `~/kimchi16/`로 보냄 (`src/`는 새로, 가중치는 `models/exp6_hsvs04-<sha256 앞 8자리>.onnx`로 더함) |
| `deploy.sh` | Jetson | 가중치 sha256 확인 → 이미지 만들기 (라벨 = 커밋) → 지금 컨테이너를 `kimchi-ai-previous`로 남기고 새 `kimchi-ai` 켜기 (8001, 재시작 정책 unless-stopped) → `ci/probe.py` 검사 → 실패면 이전 컨테이너로 되돌림 → 성공이면 `~/kimchi16/current`에 커밋 · 지금과 직전 것의 이미지 · 가중치만 남김 |

사진은 Jetson 메모리에서만 쓰이고 저장되지 않는다. 판정 · 저장은 PC가 한다.
가중치 `exp6_hsvs04.onnx`는 Git · 이미지에 없다: `send.sh`가 PC `ai-server/models/`에서 보내고, 컨테이너에는 `/app/models/exp6_hsvs04.onnx`로 읽기 전용 연결된다.
Jetson에서는 내용 sha256 앞 8자리를 이름에 붙여 둔다: 새 가중치가 잘못돼 되돌릴 때도 이전 컨테이너는 자기 가중치로 켜진다.

## 처음 한 번

- Jetson: Docker가 있고 켤 때 자동으로 시작함 (`docker --version`, `systemctl is-enabled docker` → `enabled`). 디스크 여유 2GB 이상 (`df -h /`)
- PC: Jetson 주소 · 계정 파일 (저장소에 넣지 않음, 값이 화면 · 셸 기록에 안 남게 입력)

```bash
mkdir -p ~/.config/kimchi16 && chmod 700 ~/.config/kimchi16
read -rp "Jetson 계정: " U && read -rsp "Jetson 주소: " I && echo && printf 'JETSON_USER=%s\nJETSON_IP=%s\n' "$U" "$I" > ~/.config/kimchi16/target && chmod 600 ~/.config/kimchi16/target && unset U I
```

- PC에서 Jetson 지문을 확인하고 한 번 접속 (`send.sh`는 확인한 지문일 때만 접속함): Jetson 터미널에서 `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`로 `SHA256:...`을 본 뒤, PC에서 아래를 치고 지문 물음에 그 `SHA256:...`을 붙여 넣음 → Jetson 비밀번호

```bash
source ~/.config/kimchi16/target && ssh -o StrictHostKeyChecking=ask "$JETSON_USER@$JETSON_IP" true
```

- 같은 Jetson에 다른 SD 카드를 꽂은 적이 있으면 같은 주소에 다른 지문이 남아 있을 수 있음: `send.sh`가 `REMOTE HOST IDENTIFICATION HAS CHANGED`로 멈추면, 위처럼 Jetson 지문을 다시 확인하고 `source ~/.config/kimchi16/target && ssh-keygen -R "$JETSON_IP"`로 옛 지문을 지운 뒤 위 접속을 다시 함
- PC Kubernetes가 Jetson을 부르게: `k8s/README.md` 순서 5-1

## 배포 (새 버전도 같음)

```bash
# PC 저장소 맨 위에서 (main 최신을 pull 한 상태로): Jetson 비밀번호를 한 번 물음
bash edge/jetson/send.sh
# Jetson 터미널에서: sudo 비밀번호를 한 번 물음, 마지막 줄 "배포 성공: <커밋>"
bash ~/kimchi16/src/deploy.sh
```

- `send.sh`가 찍는 `보낼 가중치` 이름의 8자리와 `받은 가중치 sha256 앞 8자리`가 같아야 함 (`deploy.sh`도 한 번 더 확인함)
- 이미지를 처음 만들 때는 라이브러리를 받느라 몇 분 걸림. 다음부터는 바뀐 소스만 다시 만듦
- 확인: Jetson에서 `cat ~/kimchi16/current` · `sudo docker ps`, PC Worker에서 `http://jetson-ai:8001/health` (`k8s/README.md` 「Jetson AI 서버」)
- 직전 버전으로 돌아가기: PC에서 그 커밋으로 바꿔 같은 순서 (`git switch --detach <커밋>` → `send.sh` → `deploy.sh` → `git switch main`). Jetson에 남은 직전 이미지가 있으면 빨리 끝남

## 주의

- Jetson의 8001은 같은 Wi-Fi 안에서 누구나 부를 수 있음 (인증 없음): 실습용 공유기 안에서만 씀
- Jetson을 다른 SD 카드로 켠 동안에는 PC에서 검사를 돌리지 않음: 같은 주소의 다른 서버가 답할 수 있음 (`send.sh`는 지문이 달라 멈춤)
- 공유기가 Jetson 주소를 바꾸면 (Jetson에서 `hostname -I`): PC `~/.config/kimchi16/target`의 `JETSON_IP`를 고치고 `python3 k8s/jetson_endpoint.py | k apply -f -`. 새 주소로 처음 `send.sh`를 하기 전에 위의 지문 확인 접속을 한 번 더 함
- 끌 때는 Jetson에서 `sudo shutdown -h now`. 다시 켜면 `kimchi-ai`가 저절로 켜짐 (재시작 정책 unless-stopped)
- 추론은 CPU (ONNX Runtime CPU). GPU · TensorRT는 쓰지 않음
