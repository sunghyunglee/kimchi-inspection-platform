#!/usr/bin/env bash
# 검사 카메라 프로그램(win_camera.py · requirements.txt)을 같은 PC의 Windows 폴더로 복사하고 camera.key를 씀 (PC WSL, 저장소 어디서든)
#   bash edge/camera/send_win.sh <Windows 폴더 이름>   예: 사용자 폴더 아래 kimchi-camera면 kimchi-camera
# camera.key = 저장소 .env의 CAMERA_KEY (값은 화면에 찍지 않음). 키를 바꾸면 다시 실행
set -euo pipefail

name="${1:-}"
if [ -z "$name" ]; then
  echo "멈춤: Windows 폴더 이름을 적어 주세요 (사용자 폴더 아래, 그 안에 .venv). 예: bash edge/camera/send_win.sh kimchi-camera"
  exit 1
fi
cd "$(dirname "$0")/../.."

# Windows 사용자 폴더 (C:\Users\<이름>) → WSL 경로 (/mnt/c/Users/<이름>)
profile=$(cd /mnt/c && powershell.exe -NoProfile -Command '$env:USERPROFILE' | tr -d '\r')
dest="$(wslpath "$profile")/$name"
if [ ! -d "$dest" ]; then
  echo "멈춤: Windows 폴더가 없음: $profile\\$name"
  exit 1
fi

key=$(sed -n 's/^CAMERA_KEY=//p' .env 2>/dev/null | tail -n 1)
if [ -z "$key" ]; then
  echo "멈춤: .env에 CAMERA_KEY 값이 없음 (k8s/README.md 「검사 카메라」의 키 만들기)"
  exit 1
fi

cp edge/camera/win_camera.py edge/camera/requirements.txt "$dest/"
printf '%s' "$key" > "$dest/camera.key"
unset key

echo "복사함: $profile\\$name\\win_camera.py (sha256 앞 8자리 $(sha256sum "$dest/win_camera.py" | cut -c1-8))"
echo "camera.key 씀 (값은 찍지 않음)"
