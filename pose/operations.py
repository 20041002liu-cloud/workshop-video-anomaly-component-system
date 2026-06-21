#!/usr/bin/env python
# -*- coding: utf-8 -*-
import json
import os
import time
import uuid
import urllib.request
import numpy as np
import cv2
from io import BytesIO
from minio import Minio
import mediapipe as mp

MINIO_ENDPOINT = "10.21.221.12:9000"
MINIO_ACCESS = "minioadmin"
MINIO_SECRET = "Admin@hd2019"
BUCKET = "video-frames"

def _find_model_path():
    """找模型文件"""
    for base in [os.path.expanduser("~"), os.getcwd()]:
        p = os.path.join(base, "pose_landmarker.task")
        if os.path.exists(p):
            return p
    return ""

_model_path = _find_model_path()
_minio = Minio(MINIO_ENDPOINT, MINIO_ACCESS, MINIO_SECRET, secure=False)

_detector = None

_frame_count = 0
_last_result = None

CONNECTIONS = [
    (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
    (11, 23), (12, 24), (23, 24),
    (23, 25), (25, 27), (24, 26), (26, 28),
]

FORBIDDEN_ZONE = {"x": 0.65, "y": 0.0, "w": 0.35, "h": 1.0}
FALL_SHOULDER_HIP_DIFF = 0.05


def _with_chain_fields(data, payload):
    result = dict(payload)
    for key in ("frame_url", "frame_ts", "processed_url"):
        if key in data:
            result[key] = data.get(key)
    return result


def _get_detector():
    global _detector
    if _detector is None:
        from mediapipe.tasks import python as mp_py
        from mediapipe.tasks.python import vision
        base = mp_py.BaseOptions(model_asset_path=_model_path)
        opts = vision.PoseLandmarkerOptions(
            base_options=base,
            running_mode=vision.RunningMode.IMAGE,
            num_poses=1,
            min_pose_detection_confidence=0.5,
        )
        _detector = vision.PoseLandmarker.create_from_options(opts)
    return _detector


def _draw_skeleton(img, landmarks):
    h, w = img.shape[:2]
    pts = {}
    for i, lm in enumerate(landmarks):
        if lm["v"] > 0.5:
            pts[i] = (int(lm["x"] * w), int(lm["y"] * h))

    for i, j in CONNECTIONS:
        if i in pts and j in pts:
            cv2.line(img, pts[i], pts[j], (0, 255, 0), 2)

    for i, p in pts.items():
        cv2.circle(img, p, 3, (0, 0, 255), -1)


def _person_box_and_label(lm_dict, width, height, index):
    visible = [
        pt for pt in lm_dict.values()
        if isinstance(pt, dict) and pt.get("v", 0) > 0.5
    ]
    if not visible:
        return None, f"Person {index} / Unknown"

    xs = [min(max(pt["x"], 0), 1) for pt in visible]
    ys = [min(max(pt["y"], 0), 1) for pt in visible]
    pad_x = 0.035
    pad_y = 0.05
    x1 = int(max(0, (min(xs) - pad_x) * width))
    y1 = int(max(0, (min(ys) - pad_y) * height))
    x2 = int(min(width - 1, (max(xs) + pad_x) * width))
    y2 = int(min(height - 1, (max(ys) + pad_y) * height))

    cx = sum(xs) / len(xs)
    cy = sum(ys) / len(ys)
    zone = FORBIDDEN_ZONE
    if zone["x"] < cx < zone["x"] + zone["w"] and zone["y"] < cy < zone["y"] + zone["h"]:
        pose = "Intrusion"
    elif "pt11" in lm_dict and "pt23" in lm_dict:
        shoulder_y = (lm_dict["pt11"]["y"] + lm_dict.get("pt12", lm_dict["pt11"])["y"]) / 2
        hip_y = (lm_dict["pt23"]["y"] + lm_dict.get("pt24", lm_dict["pt23"])["y"]) / 2
        pose = "Fall Suspect" if abs(shoulder_y - hip_y) < FALL_SHOULDER_HIP_DIFF else "Standing"
    else:
        pose = "Detected"

    return (x1, y1, x2, y2), f"Person {index} / {pose}"


def _draw_person_box(img, box, label):
    if box is None:
        return
    x1, y1, x2, y2 = box
    color = (0, 0, 255) if "Intrusion" in label or "Fall" in label else (0, 180, 255)
    cv2.rectangle(img, (x1, y1), (x2, y2), color, 3)
    label_y = max(24, y1 - 8)
    (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.72, 2)
    cv2.rectangle(img, (x1, label_y - th - 8), (x1 + tw + 12, label_y + 6), color, -1)
    cv2.putText(img, label, (x1 + 6, label_y), cv2.FONT_HERSHEY_SIMPLEX, 0.72, (255, 255, 255), 2)


def _download_color_image(url):
    resp = urllib.request.urlopen(url)
    return cv2.imdecode(np.frombuffer(resp.read(), np.uint8), cv2.IMREAD_COLOR)


def digieye(data):
    """
    digieye接口: MediaPipe 人体姿态关键点检测（每6帧执行一次AI推理）

    data字典数据:
        processed_url: str  预处理图URL

    返回:
        person_count: int      检测到的人数
        landmarks_json: str    33个关键点JSON
        annotated_url: str     骨架标注图URL
    """
    global _frame_count, _last_result
    _frame_count += 1
    if _frame_count % 6 != 0:
        if _last_result is not None:
            return {"msg": _last_result.get("msg", "success"), "data": _with_chain_fields(data, _last_result.get("data", {}))}
        payload = {"person_count": 0, "landmarks_json": "[]", "annotated_url": None}
        return {"msg": "success", "data": _with_chain_fields(data, payload)}

    url = data.get("processed_url")
    if not url:
        payload = {"person_count": 0, "landmarks_json": "[]", "annotated_url": None}
        return {"msg": "缺少processed_url", "data": _with_chain_fields(data, payload)}
    img = _download_color_image(url)

    if img is None:
        payload = {"person_count": 0, "landmarks_json": "[]", "annotated_url": None}
        return {"msg": "图片解码失败", "data": _with_chain_fields(data, payload)}

    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    detector = _get_detector()
    results = detector.detect(mp_image)

    landmarks_list = []
    person_boxes = []
    pose_labels = []
    person_count = 0
    draw_img = _download_color_image(data.get("frame_url")) if data.get("frame_url") else img.copy()
    if draw_img is None:
        draw_img = img.copy()

    if results.pose_landmarks:
        for idx, pose_lm in enumerate(results.pose_landmarks):
            lm_dict = {}
            for i, pt in enumerate(pose_lm):
                lm_dict[f"pt{i}"] = {
                    "x": round(pt.x, 4),
                    "y": round(pt.y, 4),
                    "z": round(pt.z, 4),
                    "v": round(pt.visibility, 3),
                }
            landmarks_list.append(lm_dict)
            person_count += 1
            _draw_skeleton(draw_img, list(lm_dict.values()))
            h, w = draw_img.shape[:2]
            box, label = _person_box_and_label(lm_dict, w, h, idx)
            _draw_person_box(draw_img, box, label)
            if box:
                person_boxes.append({"index": idx, "box": box, "label": label})
            pose_labels.append(label)

    _, jpg = cv2.imencode(".jpg", draw_img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    obj = f"pose/{time.strftime('%Y%m%d')}/{uuid.uuid4().hex[:12]}.jpg"
    _minio.put_object(BUCKET, obj, BytesIO(jpg.tobytes()), len(jpg), content_type="image/jpeg")

    payload = {
        "person_count": person_count,
        "landmarks_json": json.dumps(landmarks_list, ensure_ascii=False),
        "annotated_url": f"http://{MINIO_ENDPOINT}/{BUCKET}/{obj}",
        "annotated_ts": time.time(),
        "person_boxes_json": json.dumps(person_boxes, ensure_ascii=False),
        "pose_label": "; ".join(pose_labels),
    }
    result = {"msg": "success", "data": _with_chain_fields(data, payload)}
    _last_result = result
    return result
