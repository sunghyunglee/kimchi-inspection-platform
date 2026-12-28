# Kubernetes 실행 (Minikube)

Docker Compose로 돌리던 김치 검사 플랫폼을 Minikube 클러스터 `kimchi-k8s`의 namespace `kimchi`에서 실행합니다.
이미지는 다시 빌드하지 않고 Compose가 쓰던 이미지를 그대로 넣어 씁니다.

## 준비

- Minikube 클러스터 `kimchi-k8s`가 켜져 있음 (`minikube -p kimchi-k8s status`)
- 이미지 6개를 넣어 둠: `kimchi-backend:1.0` · `kimchi-ai-server:1.0-cpu` · `postgres:16` · `redis:7.4` · `prom/prometheus:v3.5.0` · `grafana/grafana:12.1.1-ubuntu`
  (`minikube -p kimchi-k8s image load --daemon <이미지>`)
- 저장소 맨 위에 `.env`가 있음 (Compose와 같은 파일, 비밀 값을 여기서 읽음)
- 명령은 저장소 맨 위 폴더에서, 클러스터와 같은 판의 kubectl을 쓰는 `k` 함수로 실행 (터미널마다 한 번)

```bash
k() { minikube -p kimchi-k8s kubectl -- --context=kimchi-k8s "$@"; }
```

## 파일

| 파일 | 만드는 것 |
|---|---|
| `00-namespace.yaml` | namespace `kimchi` |
| `01-config.yaml` | ConfigMap `kimchi-config`: 비밀이 아닌 설정 (`.env.example`과 같은 값) |
| `secrets_from_env.py` | Secret `kimchi-secret` · `grafana-secret`: `.env`의 비밀 값 (Git에 안 올림) |
| `02-storage.yaml` | PVC 5개: `postgres-data` · `media` · `ai-models` · `prometheus-data` · `grafana-data` |
| `03-postgres.yaml` | PostgreSQL Service · Deployment (`postgres:5432`) |
| `04-redis.yaml` | Redis Service · Deployment (`redis:6379`) |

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
```

비밀 값은 화면에 찍지 않습니다. 확인은 키 이름만 봅니다:

```bash
k -n kimchi get secret kimchi-secret grafana-secret -o go-template='{{range .items}}{{.metadata.name}}: {{range $k, $v := .data}}{{$k}} {{end}}{{"\n"}}{{end}}'
```

## 상태 보기

- Kubernetes Dashboard: `minikube -p kimchi-k8s dashboard --url` (켜 둔 채로 나온 주소를 브라우저에서 엶, 위쪽 namespace에서 `kimchi`)
- Pod가 Running이 아니면: `k -n kimchi describe pod -l app=<이름>` · `k -n kimchi logs deployment/<이름> --tail=50`
- 클러스터 끄기: `minikube stop -p kimchi-k8s` (지우는 `minikube delete`는 PVC 데이터까지 지움)
