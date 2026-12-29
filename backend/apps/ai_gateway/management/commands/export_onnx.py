import ast
import shutil
from pathlib import Path

from apps.ai_gateway.onnx_tools import (
    CLASS_IDS,
    IMGSZ,
    ONNX_OPSET,
    ONNX_PATH,
    PT_PATH,
    file_summary,
    load_yolo,
)
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    """
    .pt(PyTorch) → .onnx 변환 (PC 전용, backend .venv에 requirements-export.txt 필요)
    AI 서버 결과가 .pt와 같게: 입력 크기 자유(dynamic) · opset 18 · onnxslim 정리 · CPU
    만든 파일은 ai-server/models/ (Git · 이미지에 안 넣음, AI 서버에 읽기 전용으로 연결)
    끝에 ONNX Runtime으로 다시 읽어 AI 서버와 같은 확인(Class 0~6 · 입력 크기 자유)을 함
    예: python manage.py export_onnx
    """

    help = ".pt → .onnx 변환 (PC 전용)"

    def add_arguments(self, parser):
        parser.add_argument(
            "--pt", type=Path, default=PT_PATH, help=f".pt 파일 (기본 {PT_PATH})"
        )
        parser.add_argument(
            "--output",
            type=Path,
            default=ONNX_PATH,
            help=f"만들 .onnx 파일 (기본 {ONNX_PATH})",
        )

    def handle(self, *args, pt, output, **options):
        model = load_yolo(pt)
        # Ultralytics는 .pt 옆(backend/weights/)에 .onnx를 만들고 그 경로를 돌려줌 → AI 서버 자리로 옮김
        exported = Path(
            model.export(
                format="onnx",
                imgsz=IMGSZ,
                dynamic=True,
                simplify=True,
                opset=ONNX_OPSET,
                device="cpu",
            )
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(exported, output)
        input_shape, names = self.check_onnx(output)
        self.stdout.write("")
        self.stdout.write(f".pt   : {pt} ({file_summary(pt)})")
        self.stdout.write(f".onnx : {output} ({file_summary(output)})")
        self.stdout.write(f"입력  : {input_shape}")
        self.stdout.write(f"Class : {names}")
        self.stdout.write(self.style.SUCCESS("변환 끝"))

    def check_onnx(self, path):
        """만든 파일을 ONNX Runtime으로 다시 읽어 Class 번호 · 입력 크기 확인 (AI 서버가 켤 때 하는 확인과 같음)"""
        import onnxruntime as ort  # PC 전용 (requirements-export.txt), CI에는 없음

        session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        metadata = session.get_modelmeta().custom_metadata_map
        names = ast.literal_eval(metadata.get("names", "{}"))
        input_shape = session.get_inputs()[0].shape
        if sorted(names) != CLASS_IDS:
            raise CommandError(
                f"만든 .onnx의 Class 번호가 0~6이 아닙니다: {sorted(names)}"
            )
        if isinstance(input_shape[2], int) or isinstance(input_shape[3], int):
            raise CommandError(f"만든 .onnx의 입력 크기가 고정됨: {input_shape}")
        return input_shape, names
