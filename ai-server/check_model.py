"""
서버 없이 모델만 단독으로 돌려 보는 확인용 스크립트
사용: python check_model.py 사진1.jpg 사진2.jpg ...  (Train · Val 사진만)
여기서 나온 박스 · 점수를 /predict/image 응답과 나란히 비교한다
"""

import sys

from models.yolo_model import (
    CLASS_NAMES,
    IMGSZ,
    MODEL_KEY,
    MODEL_PATH,
    NMS_IOU,
    PREDICT_CONF,
    model,
)


def main(paths):
    if model is None:
        print("모델을 읽지 못했습니다:", MODEL_PATH)
        return 1
    print("model_key:", MODEL_KEY)
    print("모델 Class:", model.names)
    for path in paths:
        result = model.predict(
            path, imgsz=IMGSZ, conf=PREDICT_CONF, iou=NMS_IOU, verbose=False
        )[0]
        height, width = result.orig_shape
        print(f"\n{path} ({width}x{height}, 추론 {result.speed['inference']:.0f} ms)")
        if len(result.boxes) == 0:
            print("  검출 없음")
        for class_id, confidence, box in zip(
            result.boxes.cls.tolist(),
            result.boxes.conf.tolist(),
            result.boxes.xyxy.tolist(),
        ):
            name = CLASS_NAMES.get(int(class_id), "?")
            print(
                f"  {int(class_id)} {name} {confidence:.4f} {[round(v, 1) for v in box]}"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
