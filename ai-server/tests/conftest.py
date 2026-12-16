"""
테스트 공통: 진짜 가중치 없이 가짜 모델로 돌린다 (CI에는 .pt 파일이 없음)
"""

import main
import numpy as np
import pytest
from fastapi.testclient import TestClient
from models import yolo_model


class FakeBoxes:
    def __init__(self, rows):
        data = np.array(rows, dtype=float).reshape(-1, 6)
        self.xyxy, self.conf, self.cls = data[:, :4], data[:, 4], data[:, 5]

    def __len__(self):
        return len(self.cls)


class FakeResult:
    def __init__(self, rows):
        self.boxes = FakeBoxes(rows)


class FakeModel:
    """YOLO 대신: rows = [[x1, y1, x2, y2, conf, class_id], ...]"""

    names = {i: f"c{i}" for i in range(7)}

    def __init__(self, rows=(), error=None):
        self.rows, self.error, self.calls = list(rows), error, []

    def predict(self, image, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return [FakeResult(self.rows)]


@pytest.fixture
def client(monkeypatch):
    # 진짜 가중치가 있는 PC에서도 테스트는 가짜 모델만 씀 (켤 때는 모델 없음으로 시작)
    monkeypatch.setattr(yolo_model, "model", None)
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture
def use_model(monkeypatch):
    def use(fake):
        monkeypatch.setattr(yolo_model, "model", fake)
        return fake

    return use
