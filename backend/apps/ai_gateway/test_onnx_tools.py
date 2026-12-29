"""
PC 전용 도구(export_onnx · compare_onnx) 테스트
PyTorch · Ultralytics · ONNX Runtime 없이 돎 (CI와 같음): 모델과 AI 서버 호출은 가짜로 바꿔 씀
"""

import sys
import tempfile
import types
from io import StringIO
from pathlib import Path
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, override_settings

from .onnx_tools import collect_photos, load_yolo, match_boxes
from .services import PredictResult

COMMANDS = "apps.ai_gateway.management.commands"


class Values(list):
    """torch 값 대신 (tolist()만 씀)"""

    def tolist(self):
        return list(self)


def fake_yolo(rows):
    """
    Ultralytics YOLO 대신: rows = [(class_id, 점수, [x1, y1, x2, y2]), ...]
    predict()가 받은 설정을 calls에 남김
    """
    model = types.SimpleNamespace(names={i: f"c{i}" for i in range(7)}, calls=[])

    def predict(source, **kwargs):
        model.calls.append(kwargs)
        boxes = types.SimpleNamespace(
            cls=Values(row[0] for row in rows),
            conf=Values(row[1] for row in rows),
            xyxy=Values(row[2] for row in rows),
        )
        return [types.SimpleNamespace(boxes=boxes)]

    model.predict = predict
    return model


def ai_response(detections, elapsed_ms=30):
    return PredictResult(
        http_status=200,
        response_payload={
            "model_key": "kimchi-yolo11n-640-tmp1",
            "detections": [
                {
                    "class_id": class_id,
                    "class_name": f"c{class_id}",
                    "box_confidence": score,
                    "bbox": bbox,
                }
                for class_id, score, bbox in detections
            ],
            "frame_quality": "ok",
            "elapsed_ms": elapsed_ms,
        },
    )


class PhotoFolderMixin:
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ("train/a.jpg", "train/sub/b.JPG", "train/notes.txt", "val/c.png"):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"photo")


class CollectPhotosTest(PhotoFolderMixin, SimpleTestCase):
    def test_folders_give_photos_only(self):
        groups = collect_photos([self.root / "train", self.root / "val"])
        self.assertEqual(
            [[p.name for p in files] for _, files in groups],
            [["a.jpg", "b.JPG"], ["c.png"]],
        )

    def test_test_and_bridge_folders_refused(self):
        for name in ("test", "Bridge"):
            folder = self.root / name
            folder.mkdir()
            (folder / "x.jpg").write_bytes(b"photo")
            with self.subTest(name=name), self.assertRaisesMessage(
                CommandError, "Test · Bridge 사진은 쓰지 않습니다"
            ):
                collect_photos([folder])

    def test_missing_or_empty_folder_refused(self):
        (self.root / "empty").mkdir()
        with self.assertRaisesMessage(CommandError, "없는 경로입니다"):
            collect_photos([self.root / "nope"])
        with self.assertRaisesMessage(CommandError, "사진이 없습니다"):
            collect_photos([self.root / "empty"])


class MatchBoxesTest(SimpleTestCase):
    def test_pairs_by_class_and_overlap_not_order(self):
        pt = [(1, 0.80, [0, 0, 10, 10]), (1, 0.79, [100, 100, 110, 110])]
        # 점수가 거의 같은 두 박스는 순서가 바뀔 수 있음 → 순서가 아니라 겹침으로 짝지음
        ai = [(1, 0.7901, [100, 100, 110, 110]), (1, 0.8, [0, 0, 10, 10.1])]
        pairs, pt_only, ai_only = match_boxes(pt, ai)
        self.assertEqual([(p[2][0], a[2][0]) for p, a in pairs], [(0, 0), (100, 100)])
        self.assertEqual((pt_only, ai_only), ([], []))

    def test_other_class_or_place_is_not_a_pair(self):
        pt = [(1, 0.9, [0, 0, 10, 10]), (2, 0.6, [50, 50, 60, 60])]
        ai = [(2, 0.9, [0, 0, 10, 10]), (2, 0.6, [80, 80, 90, 90])]
        pairs, pt_only, ai_only = match_boxes(pt, ai)
        self.assertEqual(pairs, [])
        self.assertEqual(len(pt_only), 2)
        self.assertEqual(len(ai_only), 2)


class LoadYoloTest(SimpleTestCase):
    def test_missing_pt_file(self):
        with self.assertRaisesMessage(CommandError, ".pt 파일이 없습니다"):
            load_yolo(Path("/없는/폴더/w.pt"))

    def test_without_ultralytics_tells_how_to_install(self):
        with tempfile.NamedTemporaryFile(suffix=".pt") as weight:
            # None이면 import가 ImportError (CI처럼 설치 안 된 경우)
            with mock.patch.dict(sys.modules, {"ultralytics": None}):
                with self.assertRaisesMessage(CommandError, "requirements-export.txt"):
                    load_yolo(Path(weight.name))


@override_settings(AI_USE_MOCK=False, AI_SERVER_URL="http://ai-server:8001")
class CompareOnnxTest(PhotoFolderMixin, SimpleTestCase):
    def run_compare(self, pt_rows, ai_rows):
        model = fake_yolo(pt_rows)
        out = StringIO()
        with mock.patch(
            f"{COMMANDS}.compare_onnx.load_yolo", return_value=model
        ), mock.patch(
            f"{COMMANDS}.compare_onnx.call_predict",
            return_value=ai_response(ai_rows),
        ) as call:
            try:
                call_command(
                    "compare_onnx",
                    str(self.root / "train"),
                    ai_url="http://127.0.0.1:18002/",
                    stdout=out,
                )
            finally:
                self.output = out.getvalue()
        return model, call

    def test_same_results(self):
        model, call = self.run_compare(
            [(1, 0.91234, [100.04, 50.0, 300.06, 260.0])],
            # AI 서버는 점수 4자리 · 좌표 0.1px로 반올림해 돌려줌
            [(1, 0.9123, [100.0, 50.0, 300.1, 260.0])],
        )
        self.assertIn("사진 2장", self.output)
        self.assertIn("결과: 사진 2장 모두 같음", self.output)
        # .pt는 AI 서버와 같은 설정으로 CPU에서 추론
        self.assertEqual(
            model.calls[0],
            {"imgsz": 640, "conf": 0.25, "iou": 0.7, "device": "cpu", "verbose": False},
        )
        # AI 서버는 Worker와 같은 call_predict로, 받은 주소로 부름
        self.assertEqual(call.call_count, 2)
        photo, fields = call.call_args.args
        self.assertEqual(photo.name, "b.JPG")
        self.assertEqual(fields["device_code"], "COMPARE")

    def test_edge_box_only_on_one_side_is_same(self):
        # 0.25 바로 위 박스는 한쪽에만 있어도 같음 (경계에서 갈린 것)
        self.run_compare(
            [(1, 0.9, [0, 0, 10, 10]), (2, 0.2504, [50, 50, 60, 60])],
            [(1, 0.9, [0, 0, 10, 10])],
        )
        self.assertIn("0.25 경계에서 한쪽만 2개", self.output)
        self.assertIn("모두 같음", self.output)

    def test_different_class_fails(self):
        with self.assertRaisesMessage(CommandError, "다름: 사진 2장"):
            self.run_compare([(1, 0.9, [0, 0, 10, 10])], [(2, 0.9, [0, 0, 10, 10])])
        self.assertIn("다름 a.jpg", self.output)

    def test_score_difference_over_limit_fails(self):
        with self.assertRaisesMessage(CommandError, "다름"):
            self.run_compare([(1, 0.9, [0, 0, 10, 10])], [(1, 0.95, [0, 0, 10, 10])])

    @override_settings(AI_USE_MOCK=True)
    def test_mock_mode_refused(self):
        with self.assertRaisesMessage(CommandError, "AI_USE_MOCK=True"):
            call_command("compare_onnx", str(self.root / "train"))


class ExportOnnxTest(SimpleTestCase):
    def test_export_moves_file_to_ai_server_folder(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            pt = temp / "weights" / "w.pt"
            pt.parent.mkdir()
            pt.write_bytes(b"pt")
            output = temp / "ai-server" / "models" / "w.onnx"
            model = fake_yolo([])

            def export(**kwargs):
                model.export_args = kwargs
                exported = pt.with_suffix(".onnx")  # Ultralytics는 .pt 옆에 만듦
                exported.write_bytes(b"onnx")
                return str(exported)

            model.export = export
            out = StringIO()
            with mock.patch(
                f"{COMMANDS}.export_onnx.load_yolo", return_value=model
            ), mock.patch(
                f"{COMMANDS}.export_onnx.Command.check_onnx",
                return_value=(["batch", 3, "height", "width"], model.names),
            ):
                call_command("export_onnx", pt=pt, output=output, stdout=out)
            self.assertEqual(output.read_bytes(), b"onnx")
            self.assertFalse(pt.with_suffix(".onnx").exists())
        self.assertEqual(
            model.export_args,
            {
                "format": "onnx",
                "imgsz": 640,
                "dynamic": True,
                "simplify": True,
                "opset": 18,
                "device": "cpu",
            },
        )
        self.assertIn("변환 끝", out.getvalue())
