# Kubernetes 실행 (Minikube)

Docker Compose로 돌리던 김치 검사 플랫폼을 Minikube 클러스터 `kimchi-k8s`의 namespace `kimchi`에서 실행합니다.
이미지는 다시 빌드하지 않고 Compose가 쓰던 이미지를 그대로 넣어 씁니다.

## 준비

- Minikube 클러스터 `kimchi-k8s`가 켜져 있음 (`minikube -p kimchi-k8s status`)
- 이미지 6개를 넣어 둠: `kimchi-backend:1.0` · `kimchi-ai-server:2.0` · `postgres:16` · `redis:7.4` · `prom/prometheus:v3.5.0` · `grafana/grafana:12.1.1-ubuntu`
  (`minikube -p kimchi-k8s image load --daemon <이미지>`)
- 저장소 맨 위에 `.env`가 있음 (Compose와 같은 파일, 비밀 값을 여기서 읽음)
- 같은 Wi-Fi(공유기)의 Jetson에 AI 서버 컨테이너 `kimchi-ai`가 켜져 있고 (`edge/jetson/README.md`), PC에 Jetson 설정 파일 `~/.config/kimchi16/target`(Jetson 주소 · 계정)이 있음 (값은 Git에 없음)
- AI 가중치 `ai-server/models/exp6_hsvs04.onnx`가 PC에 있음 (Git · 이미지에는 없음, backend 폴더에서 `python manage.py export_onnx`로 만듦)
- 명령은 저장소 맨 위 폴더에서, 클러스터와 같은 판의 kubectl을 쓰는 `k` 함수로 실행 (터미널마다 한 번)

```bash
k() { minikube -p kimchi-k8s kubectl -- --context=kimchi-k8s "$@"; }
```

## 파일

| 파일 | 만드는 것 |
|---|---|
| `00-namespace.yaml` | namespace `kimchi` |
| `01-config.yaml` | ConfigMap `kimchi-config`: 비밀이 아닌 설정 (`.env.example`과 같은 값, AI 주소만 Jetson `http://jetson-ai:8001`) |
| `secrets_from_env.py` | Secret `kimchi-secret` · `grafana-secret`: `.env`의 비밀 값 (Git에 안 올림) |
| `02-storage.yaml` | PVC 5개: `postgres-data` · `media` · `ai-models` · `prometheus-data` · `grafana-data` |
| `03-postgres.yaml` | PostgreSQL Service · Deployment (`postgres:5432`) |
| `04-redis.yaml` | Redis Service · Deployment (`redis:6379`) |
| `tools/ai-models-copy.yaml` | 가중치를 PVC `ai-models`에 넣을 때만 잠깐 쓰는 Pod |
| `05-ai.yaml` | 로컬 AI 서버 Service · Deployment (`ai-server:8001`, ONNX Runtime CPU): Jetson 대신 쓸 때 (되돌리기) |
| `06-migrate.yaml` | Job `migrate`: DB 표 만들기 + AI 모델 fixture 2개 |
| `07-django.yaml` | Django Service · Deployment (`django:8000`) |
| `08-worker.yaml` | Celery Worker · Beat Deployment |
| `09-prometheus.yaml` | Prometheus (`prometheus:9090`, 2일 보관) + 수집 설정 (AI 서버는 Jetson `jetson-ai:8001`, Worker는 Pod마다) + Pod마다 수집할 주소 `ai-server-metrics` · `worker-metrics` |
| `10-grafana.yaml` | Grafana (`grafana:3000`): 데이터 소스 · 대시보드 · 알림은 `monitoring/grafana` 파일을 ConfigMap으로 읽음 |
| `11-hpa.yaml` | 로컬 AI 서버 자동 늘리기 (1~2개, CPU 50%): 실험할 때만 apply, 끝나면 delete |
| `12-ec2-link.yaml` | EC2 AI 서버로 가는 SSH 터널 Service · Deployment (`ec2-link:8001` → EC2 안 `127.0.0.1:8001`): 지금은 replicas 0, EC2로 되돌릴 때 1 |
| `ec2_link_secret.py` | Secret `ec2-link-secret`: 터널의 키 · EC2 IP · 서버 지문 (PC 설정 파일에서 읽음, Git에 안 올림) |
| `../docker/ec2-link/Dockerfile` | 터널 이미지 `kimchi-ec2-link:1.0` (SSH 클라이언트만, 일반 사용자) |
| `13-jetson.yaml` | Jetson AI 서버를 부르는 이름 Service `jetson-ai:8001` (셀렉터 없음, 같은 Wi-Fi의 Jetson 8001로 감) |
| `jetson_endpoint.py` | EndpointSlice `jetson-ai-1`: Jetson 주소 (PC 설정 파일에서 읽음, Git에 안 올림) |

## 순서

한 번에 `k apply -f k8s/`로 올리지 않고, 앞 단계가 준비된 것을 보고 다음으로 갑니다.

```bash
# 1. 공간 · 설정 · 비밀 값
k apply -f k8s/00-namespace.yaml
k apply -f k8s/01-config.yaml
python3 k8s/secrets_from_env.py | k apply -f -
# PostgreSQL 처음 만들기 스크립트 (docker/postgres/init 그대로)
k -n kimchi create configmap postgres-init --from-file=docker/postgres/init/ --dry-run=client -o yaml | k apply -f -

# 2. 저장공간 (5개 모두 Bound)
k apply -f k8s/02-storage.yaml
k -n kimchi get pvc

# 3. PostgreSQL · Redis
k apply -f k8s/03-postgres.yaml -f k8s/04-redis.yaml
k -n kimchi rollout status deployment/postgres --timeout=300s
k -n kimchi rollout status deployment/redis --timeout=300s
k -n kimchi get pods

# 4. AI 가중치를 PVC에 넣기 (AI 서버보다 먼저: 파일이 없을 때 AI를 켜면 그 자리에 빈 폴더가 생김)
k apply -f k8s/tools/ai-models-copy.yaml
k -n kimchi wait --for=condition=Ready pod/ai-models-copy --timeout=120s
k cp ai-server/models/exp6_hsvs04.onnx kimchi/ai-models-copy:/models/exp6_hsvs04.onnx
sha256sum ai-server/models/exp6_hsvs04.onnx
k -n kimchi exec ai-models-copy -- sha256sum /models/exp6_hsvs04.onnx
k -n kimchi delete pod ai-models-copy --now

# 5. AI 서버 (모델을 읽으면 Ready)
k apply -f k8s/05-ai.yaml
k -n kimchi rollout status deployment/ai-server --timeout=300s

# 5-1. Jetson AI 서버 주소 (Worker보다 먼저: Worker가 부르는 AI 주소가 http://jetson-ai:8001)
#      Jetson AI 서버 kimchi-ai가 켜져 있어야 응답 (edge/jetson/README.md). EC2 터널(12-ec2-link.yaml)은 지금 쓰지 않음
k apply -f k8s/13-jetson.yaml
python3 k8s/jetson_endpoint.py | k apply -f -
k -n kimchi exec deployment/ai-server -- python -c "import urllib.request; print(urllib.request.urlopen('http://jetson-ai:8001/health', timeout=5).read().decode())"

# 6. DB 표 · AI 모델 (Complete가 되면 다음)
k apply -f k8s/06-migrate.yaml
k -n kimchi wait --for=condition=complete job/migrate --timeout=300s

# 7. Django · Worker · Beat
k apply -f k8s/07-django.yaml -f k8s/08-worker.yaml
k -n kimchi rollout status deployment/django --timeout=300s
k -n kimchi rollout status deployment/worker --timeout=300s
k -n kimchi rollout status deployment/beat --timeout=300s

# 8. 관리자 계정 (새 DB일 때 한 번, 아이디 · 성명 · 비밀번호를 직접 입력)
k -n kimchi exec -it deployment/django -- python manage.py createsuperuser

# 9. Prometheus (수집 대상: prometheus · ai-server · worker · pipeline, AI · Worker는 Pod마다)
k apply -f k8s/09-prometheus.yaml
k -n kimchi rollout status deployment/prometheus --timeout=300s

# 10. Grafana: Compose와 같은 설정 파일 4폴더를 ConfigMap 4개로 → Grafana
k -n kimchi create configmap grafana-datasources --from-file=monitoring/grafana/provisioning/datasources/ --dry-run=client -o yaml | k apply -f -
k -n kimchi create configmap grafana-dashboards-provider --from-file=monitoring/grafana/provisioning/dashboards/ --dry-run=client -o yaml | k apply -f -
k -n kimchi create configmap grafana-alerting --from-file=monitoring/grafana/provisioning/alerting/ --dry-run=client -o yaml | k apply -f -
k -n kimchi create configmap grafana-dashboards --from-file=monitoring/grafana/dashboards/ --dry-run=client -o yaml | k apply -f -
k apply -f k8s/10-grafana.yaml
k -n kimchi rollout status deployment/grafana --timeout=300s

# 11. Pod CPU · 메모리 값 (k top · Dashboard의 CPU 칸 · 11-hpa.yaml에 필요)
minikube -p kimchi-k8s addons enable metrics-server
k -n kube-system rollout status deployment/metrics-server --timeout=300s
k -n kimchi top pods
```

Grafana 설정 파일(`monitoring/grafana/...`)이나 `09-prometheus.yaml`을 고친 뒤에는 다시 읽게 합니다:

```bash
# Grafana: 고친 폴더의 ConfigMap을 10번 줄로 다시 만든 뒤 (알림 · 데이터 소스 설정은 켤 때만 읽음)
k -n kimchi rollout restart deployment/grafana
# Prometheus
k apply -f k8s/09-prometheus.yaml
k -n kimchi rollout restart deployment/prometheus
```

비밀 값은 화면에 찍지 않습니다. 확인은 키 이름만 봅니다:

```bash
k -n kimchi get secret kimchi-secret grafana-secret -o go-template='{{range .items}}{{.metadata.name}}: {{range $k, $v := .data}}{{$k}} {{end}}{{"\n"}}{{end}}'
```

## 화면 · 카메라

- PC 브라우저로 열 때: 화면마다 터미널 하나에 port-forward를 켜 둠 (끄면 연결만 끊기고 Pod는 그대로)

| 화면 | 터미널에 켜 둘 명령 | 주소 |
|---|---|---|
| Django | `k -n kimchi port-forward service/django 18000:8000` | http://127.0.0.1:18000 |
| Prometheus | `k -n kimchi port-forward service/prometheus 19090:9090` | http://127.0.0.1:19090/targets |
| Grafana | `k -n kimchi port-forward service/grafana 13000:3000` | http://127.0.0.1:13000 (admin, 비밀번호는 `.env`의 `GRAFANA_ADMIN_PASSWORD`) |

- Compose의 Grafana와 같이 켜면 같은 알림이 Discord에 두 번 감 → Kubernetes를 쓰는 동안 Compose는 `docker compose stop`
- 새 DB면 관리자로 로그인 → 카메라 관리(/dashboard/devices/)에서 검사 카메라 `CAM-01` · 감시 카메라 `MON-01`을 등록하고 [사용 중 지정]
- 실제 검사 카메라가 없을 때 사진은 개발용 시뮬레이터가 만듦 (DEBUG=True일 때만): `k -n kimchi exec deployment/django -- python manage.py simulate_line --minutes 3`. 실제 검사 카메라는 아래 「검사 카메라」
- AI 시험 스위치(모니터링 실험): `k -n kimchi set env deployment/ai-server AI_TEST_DELAY_MS=2000` → AI Pod가 새로 켜짐, 끝나면 0으로 되돌림

## 검사 카메라

- 검사 카메라 프로그램(Windows, 카메라는 USB, `edge/camera/README.md`)이 1초마다 `GET /api/v1/camera/capture-request/`로 물어봄: 가동 중인 검사가 있고 이번 회차에 요청도 사진도 아직 없으면 200 (`round_at` 회차 시각 · `interval_sec` 검사 간격), 아니면 204. [검사 시작] 직후 첫 회차를 바로 찍고, 그 뒤에는 검사 간격마다 1장
- 찍은 사진은 `POST /api/v1/camera/frames/` (multipart 칸 `file`, JPEG 2,000,000바이트 이하) → 201 (`frame_ref` 저장 경로 · `bytes` · `sha256`). Django가 받은 시각으로 `frames/YYYY/MM/DD/HHMMSS.jpg`에 저장하고, 그 뒤는 시뮬레이터 사진과 같음 (Beat 검사 접수 → Worker → Jetson)
- 사람 로그인 대신 머리글 `X-Camera-Key` = `.env`의 `CAMERA_KEY`. 키가 틀리거나 비어 있으면 403, 가동 중인 검사가 없으면 409, 큰 사진 413, JPEG가 아니면 400 (403 말고는 Django 로그 `frame.rejected`, 저장은 `frame.saved`)
- Windows에서 부르는 주소: Django port-forward `http://127.0.0.1:18000` (끊기면 카메라 프로그램이 연결 오류를 보이고 다시 물어봄)
- 이때 감시 카메라 값만 시뮬레이터로 씀 (실제 감시 카메라가 없으면 30초 뒤 끊김 경보): `k -n kimchi exec deployment/django -- python manage.py simulate_line --monitor-only`
- 카메라 키 만들기 (값을 화면에 찍지 않음, `.env`에 `CAMERA_KEY` 줄이 있으면 새 값으로 바꿈) → Secret → Django 다시 켜기. 키를 바꾸면 카메라 PC의 키 파일도 같은 값으로 바꿈

```bash
sed -i '/^CAMERA_KEY=/d' .env && python3 -c "import secrets; print('CAMERA_KEY=' + secrets.token_urlsafe(32))" >> .env
python3 k8s/secrets_from_env.py | k apply -f -
k -n kimchi rollout restart deployment/django
```

## Jetson AI 서버

- Worker는 AI 서버를 `http://jetson-ai:8001`로 부름 → Service `jetson-ai`(셀렉터 없음)가 EndpointSlice의 Jetson 주소 8001로 보냄. 사진은 Jetson 메모리에서만 쓰이고 결과 JSON만 돌아옴
- Prometheus의 `ai-server` 수집도 같은 이름 (대시보드 · 알림 식 그대로). Jetson이 꺼지거나 Wi-Fi가 끊기면 AI 패널이 비고, 검사가 이어서 실패하면 AI_Job_Failures 알림
- Jetson의 8001은 같은 Wi-Fi 안에서 누구나 부를 수 있음 (인증 없음): 실습용 공유기 안에서만 씀
- 상태: Worker에서 `k -n kimchi exec deployment/worker -- python -c "import urllib.request; print(urllib.request.urlopen('http://jetson-ai:8001/health', timeout=5).read().decode())"` (`{"status":"ok",...}`), Jetson 안에서 `sudo docker ps` · `sudo docker logs --tail 20 kimchi-ai`
- Jetson AI 서버 새 버전은 손으로 배포 (`edge/jetson/README.md`): 컨테이너를 바꾸는 몇 초 동안 검사는 AI 재시도를 함 → 검사 중이 아닐 때 배포 권장
- 공유기가 Jetson 주소를 바꾸면 (Jetson 터미널에서 `hostname -I`로 확인): PC의 `~/.config/kimchi16/target`의 `JETSON_IP`를 고친 다음 (Worker · Prometheus는 다시 켜지 않아도 됨)

```bash
python3 k8s/jetson_endpoint.py | k apply -f -
```

## 신호등

- 라즈베리파이 신호등(`edge/raspberry/README.md`)이 1초마다 `GET /api/v1/signal/status/`로 지금 값을 읽음: 서버 시각 `now`, 감시 카메라 최종 수신 시각 `monitor`, 가장 최근 세션 `session`, 오늘 가장 최근 사진 시각 `frame_at`, 가장 최근 검사 요청 `job`(상태 · 시각만, `?job=번호`면 그 요청), 열린 경보 수 `open_alerts`, 오늘 재검수 대기 수 `pending_reviews`
- 읽기만 하고 아무것도 바꾸지 않음 (쓰는 요청은 405, 새 로그 없음). 켜짐 · 꺼짐 판단(초록 · 빨강)은 Pi가 함
- 사람 로그인 대신 머리글 `X-Signal-Key` = `.env`의 `SIGNAL_KEY` (카메라 키와 다른 값). 틀리거나 비어 있으면 403
- Pi에서 부르는 주소: Pi 안 `http://127.0.0.1:18000` = SSH 터널로 이 PC의 Django port-forward 18000 (터널이나 port-forward가 끊기면 켜짐 확인 1번 플랫폼이 빨강)
- 신호등 키 만들기 (값을 화면에 찍지 않음, `.env`에 `SIGNAL_KEY` 줄이 있으면 새 값으로 바꿈) → Secret → Django 다시 켜기. 키를 바꾸면 Pi에도 다시 보냄 (`edge/raspberry/send.sh`)

```bash
sed -i '/^SIGNAL_KEY=/d' .env && python3 -c "import secrets; print('SIGNAL_KEY=' + secrets.token_urlsafe(32))" >> .env
python3 k8s/secrets_from_env.py | k apply -f -
k -n kimchi rollout restart deployment/django
```

## 다른 AI 서버로 되돌리기

- EC2 (터널): EC2를 켜고 PC의 `~/.config/kimchi14/target` IP와 `~/.ssh/known_hosts`(서버 지문을 확인한 뒤)를 고친 다음, `01-config.yaml`의 `AI_SERVER_URL`을 `http://ec2-link:8001`로, `09-prometheus.yaml`의 `ai-server` 수집을 `ec2-link:8001`로, `12-ec2-link.yaml`의 `replicas`를 1로 바꿈. 터널 이미지 `kimchi-ec2-link:1.0`이 없으면 `docker build -t kimchi-ec2-link:1.0 docker/ec2-link` → `minikube -p kimchi-k8s image load --daemon kimchi-ec2-link:1.0`

```bash
python3 k8s/ec2_link_secret.py | k apply -f -
k apply -f k8s/12-ec2-link.yaml -f k8s/01-config.yaml -f k8s/09-prometheus.yaml
k -n kimchi rollout status deployment/ec2-link --timeout=120s
k -n kimchi rollout restart deployment/worker deployment/prometheus
```

- EC2 AI 서버 새 버전은 자동 배포 (`deploy/README.md`): 컨테이너를 바꾸는 몇 초 동안 터널 Pod가 잠깐 0/1이 될 수 있고, 터널은 다시 켜지 않아도 이어짐
- 로컬 AI 서버 (클러스터 안 `05-ai.yaml`): `01-config.yaml`의 `AI_SERVER_URL`을 `http://ai-server:8001`로, `09-prometheus.yaml`의 `ai-server` 수집을 주석의 `dns_sd_configs`로 바꾼 뒤

```bash
k apply -f k8s/01-config.yaml -f k8s/09-prometheus.yaml
k -n kimchi rollout restart deployment/worker deployment/prometheus
```

## 상태 보기

- Kubernetes Dashboard: `minikube -p kimchi-k8s dashboard --url` (켜 둔 채로 나온 주소를 브라우저에서 엶, 위쪽 namespace에서 `kimchi`)
- Pod가 Running이 아니면: `k -n kimchi describe pod -l app=<이름>` · `k -n kimchi logs deployment/<이름> --tail=50`
- migrate Job을 다시 돌릴 때: `k -n kimchi delete job migrate` 뒤 6번 다시
- 클러스터 끄기: `minikube stop -p kimchi-k8s` (지우는 `minikube delete`는 PVC 데이터까지 지움)
