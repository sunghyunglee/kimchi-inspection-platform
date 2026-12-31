# 검사 카메라 프로그램 (Windows, 다흥카메라 USB)

[검사 시작] 뒤 Django가 회차마다 촬영을 요청하면, Windows의 `win_camera.py`가 다흥카메라(ME2S-2440-16U3C)로 1장을 찍어 카메라 API로 보낸다.
그 뒤는 지금 검사 흐름 그대로다 (Beat 검사 접수 → Worker → Jetson AI 서버 → 판정 · 저장).

```text
Windows win_camera.py ─(1초마다 GET capture-request/)→ PC Django (port-forward 127.0.0.1:18000)
   200 {round_at, interval_sec} → 카메라 1장 → sent.jpg (긴 변 1920, 2,000,000바이트 이하)
   ─(POST frames/, multipart file)→ 201 {frame_ref, bytes, sha256} → frames/YYYY/MM/DD/HHMMSS.jpg
```

| 파일 | 어디서 | 하는 일 |
| --- | --- | --- |
| `win_camera.py` | Windows | 카메라 목록(`--list`) · 한 장 찍기(`--once`) · 촬영 요청을 받아 찍고 보내기(옵션 없이) |
| `requirements.txt` | Windows | `win_camera.py`가 쓰는 라이브러리 (gxipy는 다흥카메라 SDK에 들어 있음) |
| `send_win.sh` | PC WSL | 위 두 파일을 같은 PC의 Windows 폴더로 복사하고, `.env`의 `CAMERA_KEY`를 그 폴더의 `camera.key`로 씀 (값은 화면에 안 찍음) |

- 서버 쪽 API · 카메라 키 만들기는 `k8s/README.md` 「검사 카메라」
- 카메라 키(`camera.key`) · 찍은 사진(`photos/`)은 Windows 폴더에만 있고 저장소에 넣지 않는다

## 처음 한 번

- Windows에 다흥카메라 SDK(Galaxy) 설치, 카메라는 PC 본체의 USB 3.x 포트에 바로 꽂음 (WSL로 넘기지 않음)
- Galaxy Viewer에서 카메라가 보이고 실시간 화면이 나오는지 확인 → 촬영 영역(ROI: OffsetX · OffsetY · Width · Height)과 노출 시간(ExposureTime, µs)을 정함 → `win_camera.py` 맨 위 `ROI` · `EXPOSURE_US`에 같은 값 → **Viewer를 완전히 닫음** (Viewer가 카메라를 쥐고 있으면 프로그램이 카메라를 못 엶)
- Windows PowerShell에서 사용자 폴더 아래 작업 폴더를 만들고 그 안에 가상환경 (예: `kimchi-camera`)

```powershell
New-Item -ItemType Directory -Force (Join-Path $HOME 'kimchi-camera') | Out-Null
Set-Location (Join-Path $HOME 'kimchi-camera')
py -3.12 -m venv .venv
$py = '.\.venv\Scripts\python.exe'
```

- PC WSL 저장소 맨 위에서 파일 · 키 보내기 (Windows 폴더 이름을 적음). 프로그램을 고치거나 키를 바꾸면 다시 실행

```bash
bash edge/camera/send_win.sh kimchi-camera
```

- Windows PowerShell (작업 폴더에서): 라이브러리 설치 → 카메라 확인 (`카메라 수 1`) → 한 장 찍어 영역 · 밝기 확인

```powershell
& $py -m pip install -r requirements.txt
& $py .\win_camera.py --list
& $py .\win_camera.py --once
Invoke-Item ".\photos\$(Get-Content .\last-photo.txt)\original.jpg"
```

- `gxipy 위치를 확인하세요`가 나오면: SDK 폴더에서 `gxipy`가 든 폴더 경로를 `gxipy-path.txt` 한 줄로 적음
- 영역 · 밝기만 바꿔 시험할 때: `--once --roi X Y W H` · `--once --exposure 12000`. 정해지면 맨 위 값을 고쳐 커밋하고 `send_win.sh`로 다시 보냄

## 검사 (매번)

1. PC: Kubernetes(Django · Worker · Beat) · Django port-forward 18000 · Jetson AI 서버가 켜져 있음 (`k8s/README.md`, `edge/jetson/README.md`)
2. Windows PowerShell (작업 폴더에서, 새 창이면 `$py`부터): `& $py .\win_camera.py` → `연결됨 · 촬영 요청 기다림`
3. 브라우저 `http://127.0.0.1:18000/inspection/` → [검사 시작] → 곧 `회차 HH:MM:SS 보냄 201 frames/... sha256 xxxxxxxx 같음`, 그 뒤 검사 간격마다 한 줄
4. 감시 카메라가 따로 없으면 PC에서 감시 카메라 값만 시뮬레이터로: `k -n kimchi exec deployment/django -- python manage.py simulate_line --monitor-only`
5. 끝: 브라우저 [검사 종료 · 종료 보고] → [종료 확정] → Windows에서 Ctrl+C (`멈춤 (Ctrl+C)`)

- 사진: Windows 작업 폴더 `photos/<회차 YYYYMMDD-HHMMSS>/` 안에 `original.jpg`(찍은 그대로) · `sent.jpg`(보낸 사진) · `meta.json`(회차 · ROI · 노출 · Gain · 크기 · sha256 · 서버 응답). 최근 200개 폴더만 남김 (`--keep`)
- 서버 저장 사진 이름은 Django가 받은 시각(한국 시간)이다. 같은 사진인지는 `sha256` 앞 8자리로 맞춰 봄

## 이럴 때

| 화면 | 뜻 · 할 일 |
| --- | --- |
| `Django 연결 안 됨, 3초마다 다시 물음` | port-forward 18000이 끊김 → PC에서 다시 켜면 저절로 이어짐 |
| `촬영 요청 응답 403` | `camera.key`가 서버 키와 다름 → PC에서 `send_win.sh`를 다시 실행 |
| `회차 ... 촬영 실패, 5초 뒤 다시 찍음` | 카메라를 못 열거나 사진이 안 옴 (Viewer가 켜져 있음 · USB 빠짐) → 고치면 같은 회차를 다시 찍음. 5분 넘게 사진이 없으면 화면에 검사 공백 경보 |
| `카메라를 열 수 없음` | Galaxy Viewer를 완전히 닫았는지 확인 |
| `Width=... 설정 실패` | 카메라가 받는 간격이 아닌 ROI 값 → Viewer에서 들어가는 값으로 |

- 카메라는 전원이 끊기면(USB를 다시 꽂으면) Viewer에서 바꾼 값을 잊는다: 그래서 프로그램이 찍을 때마다 `ROI` · `EXPOSURE_US`를 다시 맞춘다. Gain 등 나머지는 카메라 값 그대로 쓰고 `meta.json`에 적는다
