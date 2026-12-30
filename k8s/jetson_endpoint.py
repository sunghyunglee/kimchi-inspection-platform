"""
Jetson AI 서버 주소를 EndpointSlice jetson-ai-1로 만듦: 13-jetson.yaml의 Service jetson-ai가 이 주소의 8001로 보냄
PC에만 있는 값을 읽음 (Git에 안 올림): ~/.config/kimchi16/target의 JETSON_IP
주소가 화면 · 셸 기록에 남지 않게, 결과는 파이프로 kubectl에만 넘김 (README.md 순서 5-1):

    python3 k8s/jetson_endpoint.py | k apply -f -

Jetson 주소가 바뀌면 target을 고친 뒤 같은 명령을 다시 함 (Service 이름은 그대로라 Worker · Prometheus는 다시 켜지 않음)
"""

import ipaddress
import json
import sys
from pathlib import Path

TARGET = Path.home() / ".config" / "kimchi16" / "target"
NAMESPACE = "kimchi"
SERVICE = "jetson-ai"
# Jetson AI 서버 컨테이너가 여는 포트 (edge/jetson/deploy.sh), Service 포트 이름 http와 맞춤
PORT = 8001


def read_jetson_ip(path):
    """
    KEY=VALUE 줄에서 JETSON_IP를 읽음 (# 줄 · 빈 줄은 건너뜀)
    같은 공유기 안 사설 IPv4 주소만 받음 (오타로 다른 곳을 부르지 않게). 틀려도 주소는 찍지 않음
    """
    value = ""
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line.startswith("JETSON_IP="):
            value = line.split("=", 1)[1].strip().strip("'\"")
    if not value:
        sys.exit(f"{path}에 JETSON_IP 값이 없습니다")
    try:
        ip = ipaddress.IPv4Address(value)
    except ValueError:
        sys.exit(f"{path}의 JETSON_IP가 IPv4 주소 모양이 아닙니다")
    if not ip.is_private or ip.is_loopback:
        sys.exit(f"{path}의 JETSON_IP가 공유기 안 사설 주소가 아닙니다")
    return str(ip)


def build_endpoint_slice(ip):
    """
    셀렉터 없는 Service jetson-ai에 붙는 EndpointSlice 1개 (라벨 kubernetes.io/service-name으로 연결)
    managed-by를 따로 적어 Kubernetes가 이 주소 목록을 지우거나 바꾸지 않게 함
    """
    return {
        "apiVersion": "discovery.k8s.io/v1",
        "kind": "EndpointSlice",
        "metadata": {
            "name": f"{SERVICE}-1",
            "namespace": NAMESPACE,
            "labels": {
                "kubernetes.io/service-name": SERVICE,
                "endpointslice.kubernetes.io/managed-by": "kimchi-pc",
            },
        },
        "addressType": "IPv4",
        "ports": [{"name": "http", "port": PORT, "protocol": "TCP"}],
        "endpoints": [{"addresses": [ip]}],
    }


def main():
    if sys.stdout.isatty():
        sys.exit(
            "주소가 화면에 찍히지 않게 파이프로 넘기세요: "
            "python3 k8s/jetson_endpoint.py | k apply -f -"
        )
    if not TARGET.is_file():
        sys.exit(f"{TARGET}가 없습니다 (edge/jetson/README.md 처음 한 번)")
    json.dump(build_endpoint_slice(read_jetson_ip(TARGET)), sys.stdout)


if __name__ == "__main__":
    main()
