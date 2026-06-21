#!/usr/bin/env python
# -*- coding: utf-8 -*-
import cv2
import time
import uuid
import numpy as np
import urllib.request
from io import BytesIO
from minio import Minio

MINIO_ENDPOINT = "10.21.221.12:9000"
MINIO_ACCESS = "minioadmin"
MINIO_SECRET = "Admin@hd2019"
BUCKET = "video-frames"

_minio = Minio(MINIO_ENDPOINT, MINIO_ACCESS, MINIO_SECRET, secure=False)


def preprocess(data):
    """
    preprocess接口: 视频帧预处理(去噪+增强)

    data字典数据:
        frame_url: str  原始帧URL
        roi: str        可选 "x,y,w,h"

    返回:
        processed_url: str  预处理后图片URL
    """
    frame_url = data.get("frame_url")
    roi = data.get("roi")

    if not frame_url:
        return {"msg": "缺少frame_url", "data": {"processed_url": None}}

    resp = urllib.request.urlopen(frame_url)
    img = cv2.imdecode(np.frombuffer(resp.read(), np.uint8), cv2.IMREAD_COLOR)

    if img is None:
        return {"msg": "图片解码失败", "data": {"processed_url": None}}

    img = cv2.GaussianBlur(img, (5, 5), 0)

    if roi:
        x, y, w, h = map(int, roi.split(","))
        img = img[y:y + h, x:x + w]

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    eq = cv2.equalizeHist(gray)
    img = cv2.cvtColor(eq, cv2.COLOR_GRAY2BGR)

    _, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    obj_name = f"processed/{time.strftime('%Y%m%d')}/{uuid.uuid4().hex[:12]}.jpg"
    _minio.put_object(BUCKET, obj_name, BytesIO(jpg.tobytes()), len(jpg), content_type="image/jpeg")

    return {
        "msg": "success",
        "data": {
            "frame_url": frame_url,
            "frame_ts": data.get("frame_ts"),
            "processed_url": f"http://{MINIO_ENDPOINT}/{BUCKET}/{obj_name}",
        }
    }
