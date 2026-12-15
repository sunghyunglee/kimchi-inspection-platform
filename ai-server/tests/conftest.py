"""
테스트 공통: 진짜 가중치 없이 가짜 모델로 돌린다 (CI에는 .pt 파일이 없음)
"""

import main
import pytest
from fastapi.testclient import TestClient
from models import yolo_model


class FakeModel:
    """YOLO 대신 쓰는 가짜 모델: 부를 때 받은 설정만 적어 둠"""

    names = {i: f"c{i}" for i in range(7)}

    def __init__(self):
        self.calls = []

    def predict(self, image, **kwargs):
        self.calls.append(kwargs)
        return []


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
