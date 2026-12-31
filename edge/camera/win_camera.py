"""
검사 카메라 프로그램 (Windows PC, 다흥카메라 ME2S-2440-16U3C · USB)

[검사 시작] 뒤 Django가 회차마다 촬영을 요청하면 사진 1장을 찍어 카메라 API로 보냄
(k8s/README.md 「검사 카메라」, 사용법은 edge/camera/README.md)

  python win_camera.py --list    연결된 카메라 목록
  python win_camera.py --once    한 장만 찍어 photos/에 저장 (Django 없이, 영역 · 밝기 확인)
  python win_camera.py           1초마다 촬영 요청을 묻고, 요청이 오면 찍어서 보냄 (Ctrl+C로 멈춤)
  --sample 사진.jpg              카메라 대신 그 사진을 씀 (카메라 없이 연결 시험)

촬영 영역(ROI) · 노출 시간은 찍을 때마다 아래 ROI · EXPOSURE_US로 맞춤 (Galaxy Viewer에서 정한 값).
카메라는 전원이 끊기면(USB를 다시 꽂으면) Viewer에서 바꾼 값을 잊으므로 Viewer에 남은 값에 기대지 않음.
Gain 등 나머지는 카메라 값 그대로 쓰고 meta.json에 적음.
카메라 키는 이 파일 옆 camera.key (저장소에 넣지 않음, 화면에 찍지 않음, send_win.sh가 씀)
"""

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import time
from datetime import datetime
from io import BytesIO
from pathlib import Path

import requests
from PIL import Image

HOME = Path(__file__).resolve().parent
PHOTOS = HOME / "photos"
API = "http://127.0.0.1:18000/api/v1/camera/"  # PC Django port-forward
MODEL = "ME2S-2440-16U3C"
SENSOR = (5328, 4608)  # 센서 전체 가로 · 세로 (픽셀)
ROI = (1176, 1280, 2928, 2000)  # 촬영 영역 X · Y · W · H (Galaxy Viewer에서 정한 값)
EXPOSURE_US = 15000.0  # 노출 시간 (마이크로초, 길수록 밝음)
MAX_BYTES = 2_000_000  # 카메라 API가 받는 크기 (settings.CAMERA_MAX_BYTES)
SENT_SIDE = 1920  # 보내는 사진의 긴 변 (픽셀)
KEEP = 200  # photos/에 남길 최근 사진 폴더 수 (1분 간격이면 약 3시간)
FAIL_WAIT_SEC = 5  # 촬영 실패 뒤 같은 회차를 다시 찍기까지
NET_WAIT_SEC = 3  # 연결 오류 뒤 다시 묻기까지


# ---------- 다흥카메라 (gxipy) ----------


def devices():
    """
    다흥카메라 SDK(gxipy)를 불러와 연결된 카메라 목록을 돌려줌
    gxipy는 pip이 아니라 SDK 설치 폴더에 있음:
    이 파일 옆 gxipy-path.txt에 적힌 폴더 → 없으면 Program Files\\Daheng Imaging에서 찾음
    """
    config = HOME / "gxipy-path.txt"
    if config.is_file():
        sys.path.insert(0, config.read_text(encoding="utf-8").strip())
    if importlib.util.find_spec("gxipy") is None:
        found = set()
        for key in ("ProgramW6432", "ProgramFiles", "ProgramFiles(x86)"):
            if os.environ.get(key):
                root = Path(os.environ[key]) / "Daheng Imaging"
                if root.is_dir():
                    found.update(p.parent for p in root.rglob("gxipy/__init__.py"))
        if len(found) != 1:
            raise RuntimeError(
                f"gxipy 위치를 확인하세요 (후보 {sorted(map(str, found))}). "
                "gxipy가 든 폴더를 gxipy-path.txt에 적으면 그 폴더를 씀"
            )
        sys.path.insert(0, str(next(iter(found)).parent))
    import gxipy as gx

    manager = gx.DeviceManager()
    _, found = manager.update_device_list()
    return gx, manager, found


def choose(feature, value):
    """
    선택형 설정(모드 등)을 value로 맞추고 맞았는지 확인
    """
    if feature.get()[0] != value:
        feature.set(value)
    if feature.get()[0] != value:
        raise RuntimeError(f"카메라 설정을 바꾸지 못함 (값 {value})")


def set_roi(cam, roi):
    """
    센서에서 찍을 영역(ROI)을 맞추고 카메라에 들어간 값을 돌려줌
    크기를 먼저 바꾸면 범위를 벗어날 수 있어 시작점을 0으로 돌린 뒤 크기 → 시작점 순서
    """
    x, y, w, h = roi
    if min(x, y) < 0 or min(w, h) <= 0 or x + w > SENSOR[0] or y + h > SENSOR[1]:
        raise ValueError(f"ROI {roi}가 센서 {SENSOR} 밖입니다")
    steps = (
        ("OffsetX", 0),
        ("OffsetY", 0),
        ("Width", w),
        ("Height", h),
        ("OffsetX", x),
        ("OffsetY", y),
    )
    for name, value in steps:
        feature = getattr(cam, name)
        if int(feature.get()) != value:
            try:
                feature.set(value)
            except Exception as error:
                raise RuntimeError(
                    f"{name}={value} 설정 실패 (Viewer에서 들어가는 값인지 확인): {error}"
                ) from error
    fields = (cam.OffsetX, cam.OffsetY, cam.Width, cam.Height)
    actual = tuple(int(f.get()) for f in fields)
    if actual != tuple(roi):
        raise RuntimeError(f"ROI가 다르게 들어감: 요청 {tuple(roi)}, 카메라 {actual}")
    return actual


def set_exposure(gx, cam, exposure_us):
    """
    자동 노출을 끄고 노출 시간을 맞춤. 카메라가 받는 가장 가까운 값으로 들어가므로 1% 안쪽 차이는 그대로 씀
    """
    choose(cam.ExposureMode, gx.GxExposureModeEntry.TIMED)
    if cam.ExposureAuto.is_implemented():
        choose(cam.ExposureAuto, gx.GxAutoEntry.OFF)
    cam.ExposureTime.set(float(exposure_us))
    actual = float(cam.ExposureTime.get())
    if abs(actual - exposure_us) > max(50.0, exposure_us * 0.01):
        raise RuntimeError(
            f"노출 시간이 다르게 들어감: 요청 {exposure_us}, 카메라 {actual}"
        )
    return actual


def shoot(sn, roi, exposure_us):
    """
    카메라를 열어 ROI · 노출을 맞추고 소프트웨어 명령으로 1장 찍은 뒤 닫음
    Galaxy Viewer가 카메라를 쥐고 있으면 열리지 않음 → Viewer를 완전히 닫고 씀
    """
    gx, manager, found = devices()
    matches = [
        d["sn"]
        for d in found
        if d.get("sn") and sn in ("auto", d["sn"]) and MODEL in d.get("model_name", "")
    ]
    if len(matches) != 1:
        raise RuntimeError(
            f"{MODEL} 카메라가 {len(matches)}대 보임 "
            "(USB 확인, 여러 대면 --sn으로 고름)"
        )
    sn = matches[0]
    try:
        cam = manager.open_device_by_sn(sn)
    except Exception as error:
        raise RuntimeError(
            f"카메라를 열 수 없음 (Galaxy Viewer를 닫았는지 확인): {error}"
        ) from error
    active = False
    try:
        off, on = gx.GxSwitchEntry.OFF, gx.GxSwitchEntry.ON
        choose(cam.AcquisitionMode, gx.GxAcquisitionModeEntry.CONTINUOUS)
        selector = gx.GxTriggerSelectorEntry
        burst = getattr(selector, "FRAME_BURST_START", None)
        if burst is not None and burst in cam.TriggerSelector.get_range().values():
            choose(cam.TriggerSelector, burst)
            choose(cam.TriggerMode, off)
        choose(cam.TriggerSelector, selector.FRAME_START)
        choose(cam.TriggerMode, off)
        choose(cam.PixelFormat, gx.GxPixelFormatEntry.BAYER_RG8)
        roi = set_roi(cam, roi)
        exposure = set_exposure(gx, cam, exposure_us)
        gain = float(cam.Gain.get())
        # 소프트웨어 명령 한 번 = 사진 한 장
        choose(cam.TriggerMode, on)
        choose(cam.TriggerSource, gx.GxTriggerSourceEntry.SOFTWARE)
        cam.stream_on()
        active = True
        stream = cam.data_stream[0]
        time.sleep(0.1)
        stream.flush_queue()
        trigger_at = stamp()
        cam.TriggerSoftware.send_command()
        raw = stream.get_image(timeout=5000)
        if raw is None or raw.get_status() != gx.GxFrameStatusList.SUCCESS:
            raise RuntimeError("5초 안에 사진이 안 왔거나 프레임이 깨짐")
        frame_at = stamp()
        rgb = raw.convert("RGB")
        pixels = None if rgb is None else rgb.get_numpy_array()
        if pixels is None:
            raise RuntimeError("RGB 변환 실패")
        if (pixels.shape[1], pixels.shape[0]) != roi[2:]:
            size = f"{pixels.shape[1]}x{pixels.shape[0]}"
            raise RuntimeError(f"받은 사진 크기 {size}가 ROI 크기와 다름")
        meta = {
            "source": "usb",
            "sn": sn,
            "trigger_at": trigger_at,
            "frame_at": frame_at,
            "frame_id": int(raw.get_frame_id()),
            "roi": list(roi),
            "exposure_us": exposure,
            "gain_db": gain,
        }
        return Image.fromarray(pixels.copy()), meta
    finally:
        try:
            if active:
                cam.stream_off()
        finally:
            cam.close_device()


# ---------- 사진 저장 · 보낼 사진 만들기 ----------


def stamp():
    """
    지금 시각 (이 PC 시간대, 밀리초까지). 서버 저장 이름은 Django가 받은 시각으로 정하므로 기록용
    """
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def capture(args, name):
    """
    사진 1장 → photos/<name>/original.jpg (찍은 그대로) · sent.jpg (보낼 사진) · meta.json
    sent.jpg = 긴 변 SENT_SIDE 이하, MAX_BYTES 이하 JPEG (품질 92 → 85 → 75)
    돌려주는 값: 폴더, 보낼 사진 바이트, meta
    """
    if args.sample:
        with Image.open(args.sample) as source:
            image = source.convert("RGB")
        meta = {
            "source": "sample",
            "sample": Path(args.sample).name,
            "read_at": stamp(),
        }
    else:
        image, meta = shoot(args.sn, args.roi, args.exposure)
    folder = PHOTOS / name
    folder.mkdir(parents=True, exist_ok=True)
    image.save(folder / "original.jpg", quality=95)
    meta["original_size"] = list(image.size)
    image.thumbnail((SENT_SIDE, SENT_SIDE), Image.Resampling.LANCZOS)
    for quality in (92, 85, 75):
        buffer = BytesIO()
        image.save(buffer, "JPEG", quality=quality)
        photo = buffer.getvalue()
        if len(photo) <= MAX_BYTES:
            break
    else:
        raise RuntimeError(f"보낼 사진이 {MAX_BYTES:,}바이트보다 큼")
    (folder / "sent.jpg").write_bytes(photo)
    meta.update(
        sent_size=list(image.size),
        quality=quality,
        bytes=len(photo),
        sha256=hashlib.sha256(photo).hexdigest(),
    )
    write_meta(folder, meta)
    return folder, photo, meta


def write_meta(folder, meta):
    text = json.dumps(meta, ensure_ascii=False, indent=2)
    (folder / "meta.json").write_text(text, encoding="utf-8")


def keep_recent(keep):
    """
    photos/에 최근 keep개 폴더만 남김 (하루 종일 돌려도 디스크가 차지 않게)
    """
    folders = sorted(
        (p for p in PHOTOS.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime
    )
    for old in folders[:-keep]:
        shutil.rmtree(old, ignore_errors=True)


# ---------- Django 카메라 API ----------


def read_key():
    """
    camera.key = PC .env의 CAMERA_KEY와 같은 값 (send_win.sh가 씀). 값은 화면에 찍지 않음
    """
    path = HOME / "camera.key"
    key = path.read_text(encoding="utf-8").strip() if path.is_file() else ""
    if not key:
        sys.exit(
            "멈춤: camera.key가 없거나 비어 있음 (PC WSL에서 bash edge/camera/send_win.sh)"
        )
    return key


def run(args):
    """
    1초마다 GET capture-request/ → 200이면 찍어서 POST frames/ → 응답 sha256과 보낸 사진 비교
    1초마다 같은 줄이 쌓이지 않게: 연결 상태는 바뀔 때만 한 줄, 회차는 촬영 · 전송마다 한 줄
    """
    client = requests.Session()
    client.trust_env = False  # Windows 프록시 설정을 타지 않고 127.0.0.1로 바로
    client.headers["X-Camera-Key"] = read_key()
    source = args.sample or f"USB 카메라 (ROI {args.roi}, 노출 {args.exposure:g}µs)"
    say(f"시작: {source} → {args.api}  (Ctrl+C로 멈춤)")
    state = None
    while True:
        try:
            answer = client.get(args.api + "capture-request/", timeout=4)
        except requests.RequestException as error:
            state = change(
                state,
                "net",
                f"Django 연결 안 됨, {NET_WAIT_SEC}초마다 다시 물음 "
                f"(port-forward 18000 확인): {type(error).__name__}",
            )
            time.sleep(NET_WAIT_SEC)
            continue
        if answer.status_code == 204:
            state = change(state, "wait", "연결됨 · 촬영 요청 기다림")
            time.sleep(1)
            continue
        if answer.status_code != 200:
            state = change(
                state,
                f"http{answer.status_code}",
                f"촬영 요청 응답 {answer.status_code} {answer.text[:120]}",
            )
            time.sleep(10 if answer.status_code == 403 else NET_WAIT_SEC)
            continue
        try:
            request = answer.json()
            round_at = datetime.fromisoformat(request["round_at"])
        except (ValueError, KeyError) as error:
            state = change(state, "bad", f"촬영 요청 응답을 읽지 못함: {error!r}")
            time.sleep(NET_WAIT_SEC)
            continue
        state = "wait"  # 이번 회차를 마치면 다시 204를 기다림 (그 줄은 다시 찍지 않음)
        label = f"회차 {round_at:%H:%M:%S}"
        try:
            folder, photo, meta = capture(args, round_at.strftime("%Y%m%d-%H%M%S"))
        except Exception as error:
            say(f"{label} 촬영 실패, {FAIL_WAIT_SEC}초 뒤 다시 찍음: {error}")
            time.sleep(FAIL_WAIT_SEC)
            continue
        meta.update(round_at=request["round_at"], interval_sec=request["interval_sec"])
        try:
            sent = client.post(
                args.api + "frames/",
                files={"file": ("sent.jpg", photo, "image/jpeg")},
                timeout=10,
            )
        except requests.RequestException as error:
            meta["upload"] = {"error": type(error).__name__, "at": stamp()}
            write_meta(folder, meta)
            say(f"{label} 보내기 실패, 다시 물음: {type(error).__name__}")
            time.sleep(NET_WAIT_SEC)
            continue
        is_json = sent.headers.get("Content-Type", "").startswith("application/json")
        body = sent.json() if is_json else {}
        same = sent.status_code == 201 and body.get("sha256") == meta["sha256"]
        meta["upload"] = {"status": sent.status_code, "at": stamp(), **body}
        meta["upload"]["sha256_same"] = same
        write_meta(folder, meta)
        if sent.status_code == 201:
            say(
                f"{label} 보냄 201 {body.get('frame_ref')} {meta['bytes']:,}바이트 "
                f"sha256 {meta['sha256'][:8]} {'같음' if same else '다름'}"
            )
            keep_recent(args.keep)
        else:
            say(f"{label} 보냄 {sent.status_code} {sent.text[:120]}")
            time.sleep(NET_WAIT_SEC)


def say(text):
    print(f"{datetime.now():%H:%M:%S} {text}", flush=True)


def change(state, new, text):
    """
    상태가 바뀔 때만 한 줄 찍고 새 상태를 돌려줌
    """
    if state != new:
        say(text)
    return new


# ---------- 시작 ----------


def main():
    parser = argparse.ArgumentParser(
        description="검사 카메라 (다흥카메라 → 카메라 API)"
    )
    parser.add_argument("--list", action="store_true", help="연결된 카메라 목록")
    parser.add_argument("--once", action="store_true", help="한 장만 찍어 저장")
    parser.add_argument("--sample", metavar="JPG", help="카메라 대신 이 사진을 씀")
    parser.add_argument("--sn", default="auto", help="카메라 일련번호 (여러 대일 때)")
    parser.add_argument(
        "--roi",
        type=int,
        nargs=4,
        metavar=("X", "Y", "W", "H"),
        default=ROI,
        help=f"촬영 영역 (기본 {ROI})",
    )
    parser.add_argument(
        "--exposure",
        type=float,
        default=EXPOSURE_US,
        metavar="US",
        help=f"노출 시간 마이크로초 (기본 {EXPOSURE_US:g})",
    )
    parser.add_argument("--api", default=API, help=f"카메라 API 주소 (기본 {API})")
    parser.add_argument("--keep", type=int, default=KEEP, help="남길 사진 폴더 수")
    args = parser.parse_args()
    args.roi = tuple(args.roi)

    if args.list:
        try:
            gx, _, found = devices()
        except Exception as error:
            sys.exit(f"카메라 목록 실패: {error}")
        print("Python", sys.executable)
        print("gxipy", gx.__file__)
        print("카메라 수", len(found))
        for device in found:
            print(device.get("model_name"), "SN", device.get("sn"))
        return
    if args.once:
        name = "once-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f")[:-3]
        try:
            folder, _, meta = capture(args, name)
        except Exception as error:
            sys.exit(f"촬영 실패: {error}")
        (HOME / "last-photo.txt").write_text(folder.name, encoding="utf-8")
        width, height = meta["original_size"]
        print(f"찍음: photos\\{folder.name}  원본 {width}x{height}")
        if meta["source"] == "usb":
            print(
                f"ROI {tuple(meta['roi'])} · 노출 {meta['exposure_us']:g}µs "
                f"· Gain {meta['gain_db']:g}dB"
            )
        width, height = meta["sent_size"]
        print(
            f"보낼 사진 {width}x{height} · {meta['bytes']:,}바이트 "
            f"(품질 {meta['quality']}) · sha256 {meta['sha256'][:8]}"
        )
        return
    run(args)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        say("멈춤 (Ctrl+C)")
