"""
서버 없이 모델(.onnx)만 단독으로 돌려 보는 확인용 스크립트
사용: python check_model.py 사진1.jpg 사진2.jpg ...  (Train · Val 사진만)
/predict/image와 같은 계산(크기 맞추기 · 추론 · 박스 정리)이라 응답의 박스 · 점수와 같게 나온다
.pt 결과와 비교는 backend 폴더에서 python manage.py compare_onnx
"""

import sys
import time

import cv2
from models.yolo_model import CLASS_NAMES, MODEL_KEY, MODEL_PATH, model, read_names
from services.predict_service import run_predict


def main(paths):
    if model is None:
        print("모델을 읽지 못했습니다:", MODEL_PATH)
        return 1
    model_input = model.get_inputs()[0]
    print("model_key:", MODEL_KEY)
    print("모델 파일:", MODEL_PATH.name)
    print("모델 Class:", read_names(model))
    print("입력:", model_input.name, model_input.shape)
    for path in paths:
        image = cv2.imread(path)
        if image is None:
            print(f"\n{path}: 사진을 읽을 수 없음")
            continue
        height, width = image.shape[:2]
        started = time.perf_counter()
        boxes = run_predict(model, image)
        took_ms = (time.perf_counter() - started) * 1000
        print(f"\n{path} ({width}x{height}, 추론 {took_ms:.0f} ms)")
        if not boxes:
            print("  검출 없음")
        for class_id, confidence, box in boxes:
            name = CLASS_NAMES.get(class_id, "?")
            print(f"  {class_id} {name} {confidence:.4f} {[round(v, 1) for v in box]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
