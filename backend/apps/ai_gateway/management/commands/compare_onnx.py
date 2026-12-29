from datetime import UTC, datetime
from pathlib import Path

from apps.ai_gateway.onnx_tools import (
    IMGSZ,
    NMS_IOU,
    PREDICT_CONF,
    PT_PATH,
    box_differences,
    collect_photos,
    load_yolo,
    match_boxes,
)
from apps.ai_gateway.services import call_predict
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    """
    .pt(PyTorch) 결과와 AI 서버(.onnx) 결과를 사진마다 비교 (PC 전용, backend .venv에 requirements-export.txt 필요)
    AI 서버는 Worker와 같은 call_predict로 불러 응답 그대로 비교. Train · Val 사진만 씀 (Test · Bridge 폴더는 거절)
    같음 = 사진마다 박스 수 · 종류가 같고, 짝지은 박스의 점수 차 · 좌표 차가 기준 안
    (0.25 바로 위 박스는 한쪽에만 있어도 같음으로 봄: 점수 차가 기준 안이면 경계에서 갈린 것뿐)
    예: python manage.py compare_onnx --ai-url http://127.0.0.1:18002 사진폴더1 사진폴더2
    """

    help = ".pt 결과와 AI 서버(.onnx) 결과를 사진마다 비교 (PC 전용)"

    def add_arguments(self, parser):
        parser.add_argument(
            "photos", nargs="+", type=Path, help="사진 파일이나 폴더 (Train · Val만)"
        )
        parser.add_argument(
            "--pt", type=Path, default=PT_PATH, help=f".pt 파일 (기본 {PT_PATH})"
        )
        parser.add_argument("--ai-url", help="AI 서버 주소 (없으면 설정 AI_SERVER_URL)")
        parser.add_argument(
            "--max-score-diff",
            type=float,
            default=0.001,
            help="같다고 볼 점수 차 (기본 0.001)",
        )
        parser.add_argument(
            "--max-box-diff",
            type=float,
            default=1.0,
            help="같다고 볼 좌표 차, 픽셀 (기본 1)",
        )

    def handle(
        self, *args, photos, pt, ai_url, max_score_diff, max_box_diff, **options
    ):
        if settings.AI_USE_MOCK:
            raise CommandError(
                "AI_USE_MOCK=True면 AI 서버를 부르지 않습니다. AI_USE_MOCK=False로 실행하세요."
            )
        if ai_url:
            settings.AI_SERVER_URL = ai_url.rstrip("/")
        groups = collect_photos(photos)
        files = [photo for _, group in groups for photo in group]
        model = load_yolo(pt)
        self.stdout.write(
            f".pt {pt.name} vs AI 서버 {settings.AI_SERVER_URL} · 사진 {len(files)}장"
        )
        for path, group in groups:
            self.stdout.write(f"  {path}: {len(group)}장")

        counts = {"pt": 0, "ai": 0, "pairs": 0, "edge": 0}
        worst_score = worst_box = 0.0
        elapsed = []
        different = []
        for number, photo in enumerate(files, 1):
            pt_boxes = self.predict_pt(model, photo)
            result = call_predict(photo, self.form_fields(number, photo))
            if result.http_status != 200:
                different.append(f"{photo.name}: AI 서버 응답 {result.error}")
                continue
            elapsed.append(result.response_payload["elapsed_ms"])
            ai_boxes = [
                (box["class_id"], box["box_confidence"], box["bbox"])
                for box in result.response_payload["detections"]
            ]
            pairs, pt_only, ai_only = match_boxes(pt_boxes, ai_boxes)
            # 한쪽에만 있는 박스: 점수가 0.25 바로 위면 경계에서 갈린 것 (같음), 아니면 다름
            edge = [
                b for b in pt_only + ai_only if b[1] - PREDICT_CONF <= max_score_diff
            ]
            missing = [b for b in pt_only + ai_only if b not in edge]
            score_diff, box_diff = box_differences(pairs)
            counts["pt"] += len(pt_boxes)
            counts["ai"] += len(ai_boxes)
            counts["pairs"] += len(pairs)
            counts["edge"] += len(edge)
            worst_score = max(worst_score, score_diff)
            worst_box = max(worst_box, box_diff)
            if missing or score_diff > max_score_diff or box_diff > max_box_diff:
                different.append(
                    f"{photo.name}: .pt {len(pt_boxes)}개 · AI {len(ai_boxes)}개 · "
                    f"한쪽만 {[(b[0], round(b[1], 4)) for b in missing]} · "
                    f"점수 차 {score_diff:.6f} · 좌표 차 {box_diff:.2f}px"
                )
            if number % 100 == 0:
                self.stdout.write(f"  {number}/{len(files)}장 비교")

        for line in different:
            self.stdout.write(self.style.WARNING(f"  다름 {line}"))
        self.stdout.write(
            f"박스: .pt {counts['pt']}개 · AI 서버 {counts['ai']}개 · 짝 {counts['pairs']}개"
            f" · 0.25 경계에서 한쪽만 {counts['edge']}개"
        )
        self.stdout.write(
            f"짝지은 박스: 점수 차 최대 {worst_score:.6f} · 좌표 차 최대 {worst_box:.2f}px"
        )
        if elapsed:
            self.stdout.write(
                f"AI 서버 처리 시간 (elapsed_ms): 평균 {sum(elapsed) / len(elapsed):.0f}ms"
                f" · 최대 {max(elapsed)}ms"
            )
        rule = f"점수 차 ≤ {max_score_diff} · 좌표 차 ≤ {max_box_diff}px"
        if different:
            raise CommandError(f"다름: 사진 {len(different)}장 ({rule})")
        self.stdout.write(
            self.style.SUCCESS(f"결과: 사진 {len(files)}장 모두 같음 ({rule})")
        )

    def predict_pt(self, model, photo):
        """.pt로 AI 서버와 같은 설정의 추론 (CPU). 박스 = (class_id, 점수, [x1, y1, x2, y2]) 원본 픽셀"""
        result = model.predict(
            str(photo),
            imgsz=IMGSZ,
            conf=PREDICT_CONF,
            iou=NMS_IOU,
            device="cpu",
            verbose=False,
        )[0]
        return [
            (int(class_id), float(score), box)
            for class_id, score, box in zip(
                result.boxes.cls.tolist(),
                result.boxes.conf.tolist(),
                result.boxes.xyxy.tolist(),
            )
        ]

    def form_fields(self, number, photo):
        """AI 서버가 받는 폼 4칸 (로그로 요청을 찾는 데만 쓰임)"""
        return {
            "request_key": f"compare-onnx-{number}",
            "device_code": "COMPARE",
            "frame_ref": photo.name,
            "captured_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
