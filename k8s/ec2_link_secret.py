"""
EC2 AI 서버로 가는 터널(12-ec2-link.yaml)의 접속 정보를 Kubernetes Secret ec2-link-secret으로 만듦
PC에만 있는 값을 읽음 (Git에 안 올림): ~/.config/kimchi14/target(KEY · EC2_IP), 키 파일, ~/.ssh/known_hosts
값이 화면 · 셸 기록에 남지 않게, 결과는 파이프로 kubectl에만 넘김 (README.md 순서 5-1):

    python3 k8s/ec2_link_secret.py | k apply -f -

확인은 값 없이 키 이름만 (README.md). EC2를 다시 켜 IP가 바뀌면 target · known_hosts를 고친 뒤
같은 명령을 다시 하고 터널을 다시 켬: k -n kimchi rollout restart deployment/ec2-link
"""

import json
import subprocess
import sys
from pathlib import Path

TARGET = Path.home() / ".config" / "kimchi14" / "target"
NAMESPACE = "kimchi"
SECRET_NAME = "ec2-link-secret"
# 터널이 서버 지문을 비교할 때 쓰는 이름 (12-ec2-link.yaml HostKeyAlias). IP가 바뀌어도 그대로
HOST_ALIAS = "kimchi-ec2"


def read_target(path):
    """
    KEY=VALUE 줄만 읽음 (# 줄 · 빈 줄은 건너뜀). KEY(키 파일 경로)와 EC2_IP가 모두 있어야 함
    """
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    for key in ("KEY", "EC2_IP"):
        if not values.get(key):
            sys.exit(f"{path}에 {key} 값이 없습니다")
    return values


def host_key_line(ip):
    """
    known_hosts에서 이 IP의 ed25519 서버 지문을 찾아 HOST_ALIAS 이름의 한 줄로 만듦
    known_hosts에는 접속하며 확인한 지문만 들어 있음 (없으면 멈춤: 확인 안 된 서버에는 잇지 않음)
    """
    found = subprocess.run(
        ["ssh-keygen", "-F", ip], capture_output=True, text=True, check=False
    )
    for line in found.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3 and parts[1] == "ssh-ed25519":
            return f"{HOST_ALIAS} {parts[1]} {parts[2]}\n"
    sys.exit(
        "known_hosts에 지금 EC2 IP의 ed25519 서버 지문이 없습니다 "
        "(지문을 확인하고 한 번 접속한 뒤 다시)"
    )


def build_secret(target):
    """
    Secret 1개: ssh_key(키 파일 내용) · known_hosts(서버 지문 한 줄) · EC2_HOST(IP)
    """
    key_file = Path(target["KEY"]).expanduser()
    if not key_file.is_file():
        sys.exit(f"키 파일이 없습니다: {key_file}")
    return {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {"name": SECRET_NAME, "namespace": NAMESPACE},
        "type": "Opaque",
        "stringData": {
            "ssh_key": key_file.read_text(encoding="utf-8"),
            "known_hosts": host_key_line(target["EC2_IP"]),
            "EC2_HOST": target["EC2_IP"],
        },
    }


def main():
    if sys.stdout.isatty():
        sys.exit(
            "값이 화면에 찍히지 않게 파이프로 넘기세요: "
            "python3 k8s/ec2_link_secret.py | k apply -f -"
        )
    if not TARGET.is_file():
        sys.exit(f"{TARGET}가 없습니다 (EC2 접속 설정)")
    json.dump(build_secret(read_target(TARGET)), sys.stdout)


if __name__ == "__main__":
    main()
