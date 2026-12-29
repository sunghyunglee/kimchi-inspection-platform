# EC2 AI 서버로 가는 SSH 터널 이미지: SSH 클라이언트만 든 작은 이미지 (k8s/12-ec2-link.yaml)
# 클러스터 안 Pod가 ssh -L로 ec2-link:8001 → EC2 안 127.0.0.1:8001(AI 서버 컨테이너)을 이어 줌
# 바탕은 AI 서버 · Django 이미지(python:3.11-slim)와 같은 Debian 13
FROM debian:trixie-slim

# SSH 클라이언트만 설치, 받은 패키지 목록은 지워 이미지를 작게
RUN apt-get update \
    && apt-get install -y --no-install-recommends openssh-client \
    && rm -rf /var/lib/apt/lists/*

# 관리자(root)가 아닌 일반 사용자로 실행 (uid 1000 = 12-ec2-link.yaml의 runAsUser)
RUN useradd --uid 1000 --create-home link
USER 1000

# 접속 옵션 · EC2 주소는 12-ec2-link.yaml의 args로 넘김
ENTRYPOINT ["ssh"]
