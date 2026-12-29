"""
테스트 공통: 진짜 가중치 없이 가짜 ONNX 세션으로 돌린다 (CI에는 .onnx 파일이 없음)
"""

import types

import main
import numpy as np
import pytest
from fastapi.testclient import TestClient
from models import yolo_model


class FakeSession:
    """
    ONNX Runtime 세션 대신
    rows = [[가운데 x, 가운데 y, 너비, 높이, class_id, 점수], ...] (모델 입력 사진의 픽셀)
    run()은 진짜 모델과 같은 모양 (1, 4 + 종류 수, 후보 수)으로 돌려주고, 받은 입력 모양을 calls에 남김
    """

    def __init__(self, rows=(), error=None, classes=7, input_size=("height", "width")):
        self.rows, self.error, self.calls = list(rows), error, []
        self.classes = classes
        self.names = {i: f"c{i}" for i in range(classes)}
        self.input_shape = ["batch", 3, *input_size]

    def get_inputs(self):
        return [types.SimpleNamespace(name="images", shape=self.input_shape)]

    def get_modelmeta(self):
        return types.SimpleNamespace(custom_metadata_map={"names": str(self.names)})

    def run(self, output_names, feed):
        (data,) = feed.values()
        self.calls.append(data.shape)
        if self.error:
            raise self.error
        output = np.zeros((1, 4 + self.classes, len(self.rows) + 1), dtype=np.float32)
        for i, (center_x, center_y, width, height, class_id, score) in enumerate(
            self.rows
        ):
            output[0, :4, i] = (center_x, center_y, width, height)
            output[0, 4 + class_id, i] = score
        return [output]


@pytest.fixture
def client(monkeypatch):
    # 진짜 가중치가 있는 PC에서도 테스트는 가짜 세션만 씀 (켤 때는 모델 없음으로 시작)
    monkeypatch.setattr(yolo_model, "model", None)
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture
def use_model(monkeypatch):
    def use(fake):
        monkeypatch.setattr(yolo_model, "model", fake)
        return fake

    return use
