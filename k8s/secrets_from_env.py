"""
PC의 .env(저장소 맨 위, Git에 안 올림)에서 비밀 값만 골라 Kubernetes Secret 2개를 만듦
값이 화면 · 셸 기록에 남지 않게, 결과는 파이프로 kubectl에만 넘김 (README.md 순서):

    python3 k8s/secrets_from_env.py | k apply -f -

확인은 값 없이 키 이름 · 크기만: k -n kimchi describe secret kimchi-secret grafana-secret
.env 값을 바꾼 뒤 같은 명령을 다시 하면 Secret이 바뀜 (쓰는 Pod는 다시 켜야 새 값을 읽음)
"""

import json
import sys
from pathlib import Path

ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
NAMESPACE = "kimchi"

# Secret 이름 → .env에서 가져올 키 (compose.yaml · compose.override.yaml이 넘기던 비밀 값)
SECRETS = {
    "kimchi-secret": [
        "SECRET_KEY",
        "DB_PASSWORD",
        "POSTGRES_ADMIN_PASSWORD",
        "CAMERA_KEY",
        "SIGNAL_KEY",
    ],
    "grafana-secret": ["GRAFANA_ADMIN_PASSWORD", "DISCORD_WEBHOOK_URL"],
}

# 비워 둬도 되는 키와 그때 넣을 자리 값 (compose.override.yaml과 같음: Discord 알림만 안 감)
DEFAULTS = {"DISCORD_WEBHOOK_URL": "https://discord-webhook-not-set.invalid"}


def read_env(path):
    """
    KEY=VALUE 줄만 읽음 (# 줄 · 빈 줄은 건너뜀). 값을 감싼 따옴표 한 쌍은 뺌
    """
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[key.strip()] = value
    return values


def build_secrets(env):
    """
    Secret 2개를 kubectl이 읽는 List 하나로. 빠진 값이 있으면 그 키 이름으로 멈춤
    """
    items = []
    for name, keys in SECRETS.items():
        data = {}
        for key in keys:
            value = env.get(key) or DEFAULTS.get(key)
            if not value:
                sys.exit(f".env에 {key} 값이 없습니다 (.env.example 참고)")
            data[key] = value
        items.append(
            {
                "apiVersion": "v1",
                "kind": "Secret",
                "metadata": {"name": name, "namespace": NAMESPACE},
                "type": "Opaque",
                "stringData": data,
            }
        )
    return {"apiVersion": "v1", "kind": "List", "items": items}


def main():
    if sys.stdout.isatty():
        sys.exit(
            "값이 화면에 찍히지 않게 파이프로 넘기세요: "
            "python3 k8s/secrets_from_env.py | k apply -f -"
        )
    if not ENV_FILE.exists():
        sys.exit(f"{ENV_FILE}가 없습니다 (.env.example을 복사해 만듦)")
    json.dump(build_secrets(read_env(ENV_FILE)), sys.stdout)


if __name__ == "__main__":
    main()
