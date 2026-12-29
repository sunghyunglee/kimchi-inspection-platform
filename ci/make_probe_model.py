"""
CI 검사용 가짜 7종 모델(.onnx) 만들기

진짜 가중치는 저장소 · 이미지 · 아티팩트에 넣지 않는다 (공개 저장소라 누구나 받을 수 있음).
그래서 CI에서는 진짜와 모양이 같은 가짜 모델을 만들어 AI 서버에 연결하고,
사진 크기 맞추기 → ONNX Runtime 실행 → 겹친 박스 정리 → 원본 크기로 되돌리기까지 실제 추론 길을 검사한다.

가짜 모델이 하는 일 (학습한 모델이 아님)
- 모델 입력을 32x32 칸으로 나누고, 칸마다 빨간 정도(R - (G + B) / 2의 평균)를 insect(3번) 점수로 냄
- 박스는 그 칸 자리 그대로 (가운데 x · y, 너비 · 높이 32), 다른 종류 점수는 0
- 진짜 모델과 같은 점: 입력 (1, 3, 세로, 가로) 크기 자유, 출력 (1, 4 + 7, 후보 수), 파일 안 Class 번호 0~6
ci/probe.py --probe-model이 빨간 네모를 그린 사진을 보내 insect 박스가 네모 자리에 오는지 확인한다

실행 (onnx 패키지 필요: CI는 pip install, PC는 backend .venv에 있음)
  python ci/make_probe_model.py /tmp/kimchi-probe/exp6_hsvs04.onnx
"""

import sys
from pathlib import Path

import numpy as np
import onnx
from onnx import TensorProto, helper, numpy_helper

# 칸 크기: AI 서버가 사진을 늘 32의 배수 크기로 맞춰 넣음 (models/yolo_model.py STRIDE)
CELL = 32
# 점수를 낼 종류 번호 (insect)
INSECT = 3
# AI 서버가 확인하는 Class 번호 0~6 (이름은 서버가 쓰지 않음)
NAMES = {
    0: "leaf_paper",
    1: "plastic_stone_metal",
    2: "twig",
    3: "insect",
    4: "rubber_glove",
    5: "disease_browning",
    6: "green_onion_pepper",
}
# 진짜 모델 변환과 같은 opset (backend export_onnx)
OPSET = 18


def const(name, value, dtype=np.float32):
    """숫자 하나 또는 목록을 모델 안 상수로"""
    array = np.array(value, dtype=dtype)
    return helper.make_node(
        "Constant", [], [name], value=numpy_helper.from_array(array, name)
    )


def node(op, inputs, outputs, **attrs):
    return helper.make_node(op, inputs, outputs, **attrs)


def build_model():
    nodes = [
        # 1. 빨간 정도: 입력은 RGB 0~1. R - (G + B) / 2 → 빨강 1, 회색 0, 파랑 -0.5
        node("Split", ["images"], ["red", "green", "blue"], axis=1, num_outputs=3),
        node("Add", ["green", "blue"], ["green_blue"]),
        const("half", 0.5),
        node("Mul", ["green_blue", "half"], ["green_blue_half"]),
        node("Sub", ["red", "green_blue_half"], ["redness"]),
        # 2. 32x32 칸마다 평균 → (1, 1, 칸 줄 수, 칸 칸 수) = insect 점수
        node(
            "AveragePool",
            ["redness"],
            ["cell_score"],
            kernel_shape=[CELL, CELL],
            strides=[CELL, CELL],
        ),
        const("squeeze_axes", [0, 1], np.int64),
        node("Squeeze", ["cell_score", "squeeze_axes"], ["score_2d"]),
        # 3. 칸 가운데 좌표: (번호 + 0.5) x 32. 사진 크기가 요청마다 달라 모양에서 칸 수를 읽음
        node("Shape", ["score_2d"], ["grid_shape"]),
        const("index_0", 0, np.int64),
        const("index_1", 1, np.int64),
        node("Gather", ["grid_shape", "index_0"], ["rows"], axis=0),
        node("Gather", ["grid_shape", "index_1"], ["cols"], axis=0),
        const("start", 0, np.int64),
        const("step", 1, np.int64),
        node("Range", ["start", "rows", "step"], ["row_index"]),
        node("Range", ["start", "cols", "step"], ["col_index"]),
        node("Cast", ["row_index"], ["row_float"], to=TensorProto.FLOAT),
        node("Cast", ["col_index"], ["col_float"], to=TensorProto.FLOAT),
        const("cell", float(CELL)),
        node("Add", ["row_float", "half"], ["row_middle"]),
        node("Add", ["col_float", "half"], ["col_middle"]),
        node("Mul", ["row_middle", "cell"], ["center_y_1d"]),
        node("Mul", ["col_middle", "cell"], ["center_x_1d"]),
        const("axis_1", [1], np.int64),
        const("axis_0", [0], np.int64),
        node("Unsqueeze", ["center_y_1d", "axis_1"], ["center_y_col"]),
        node("Unsqueeze", ["center_x_1d", "axis_0"], ["center_x_row"]),
        # 4. 칸마다 한 값씩 (칸 줄 수, 칸 칸 수)로 맞춤: 0, 32, 가운데 x, 가운데 y
        const("zero", 0.0),
        node("Mul", ["score_2d", "zero"], ["zero_2d"]),
        node("Add", ["zero_2d", "cell"], ["size_2d"]),
        node("Add", ["zero_2d", "center_x_row"], ["center_x_2d"]),
        node("Add", ["zero_2d", "center_y_col"], ["center_y_2d"]),
        # 5. 한 줄로 펴서 (1, 1, 후보 수) → [가운데 x, 가운데 y, 너비, 높이, 종류 7개 점수] 순으로 이어 붙임
        const("flat_shape", [1, 1, -1], np.int64),
        node("Reshape", ["center_x_2d", "flat_shape"], ["center_x"]),
        node("Reshape", ["center_y_2d", "flat_shape"], ["center_y"]),
        node("Reshape", ["size_2d", "flat_shape"], ["size"]),
        node("Reshape", ["zero_2d", "flat_shape"], ["zeros"]),
        node("Reshape", ["score_2d", "flat_shape"], ["insect_score"]),
    ]
    class_scores = [
        "insect_score" if class_id == INSECT else "zeros" for class_id in NAMES
    ]
    nodes.append(
        node(
            "Concat",
            ["center_x", "center_y", "size", "size", *class_scores],
            ["output0"],
            axis=1,
        )
    )
    graph = helper.make_graph(
        nodes,
        "kimchi_ci_probe",
        # 진짜 모델과 같은 입력 이름 · 모양 (크기 자유)
        [
            helper.make_tensor_value_info(
                "images", TensorProto.FLOAT, ["batch", 3, "height", "width"]
            )
        ],
        [
            helper.make_tensor_value_info(
                "output0", TensorProto.FLOAT, [1, 4 + len(NAMES), "anchors"]
            )
        ],
    )
    model = helper.make_model(
        graph,
        opset_imports=[helper.make_opsetid("", OPSET)],
        producer_name="kimchi-ci",
    )
    model.ir_version = 9
    # AI 서버가 읽는 Class 이름표 (Ultralytics가 진짜 파일에 적는 것과 같은 모양)
    helper.set_model_props(
        model, {"names": str(NAMES), "description": "CI probe model (not trained)"}
    )
    onnx.checker.check_model(model, full_check=True)
    return model


def main():
    if len(sys.argv) != 2:
        print("사용: python ci/make_probe_model.py 저장할경로.onnx")
        return 1
    path = Path(sys.argv[1])
    path.parent.mkdir(parents=True, exist_ok=True)
    onnx.save(build_model(), path)
    print(
        f"가짜 모델: {path} ({path.stat().st_size} B, Class {len(NAMES)}개, 학습 안 됨)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
