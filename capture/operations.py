#!/usr/bin/env python
# -*- coding: utf-8 -*-
import cv2
import time
import uuid
import numpy as np
import threading
from io import BytesIO
from minio import Minio
from minio.lifecycleconfig import LifecycleConfig, Rule, Expiration, Filter

MINIO_ENDPOINT = "10.21.221.12:9000"
MINIO_ACCESS = "minioadmin"
MINIO_SECRET = "Admin@hd2019"
BUCKET = "video-frames"

_minio = Minio(MINIO_ENDPOINT, MINIO_ACCESS, MINIO_SECRET, secure=False)

if not _minio.bucket_exists(BUCKET):
    _minio.make_bucket(BUCKET)

_lifecycle_set = False


def _ensure_lifecycle():
    global _lifecycle_set
    if _lifecycle_set:
        return
    try:
        config = LifecycleConfig(
            [Rule("cleanup-1d", BUCKET, Filter(prefix=""), expiration=Expiration(days=1), status="Enabled")],
        )
        _minio.set_bucket_lifecycle(BUCKET, config)
        _lifecycle_set = True
    except Exception:
        pass

_cap = None
_cap_stream_url = None
_reader_thread = None
_reader_stop = False
_frame_lock = threading.Lock()
_latest_frame = None
_latest_frame_ts = 0.0


def _open_capture(stream_url):
    cap = cv2.VideoCapture(stream_url)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return cap


def _reader_loop(stream_url):
    global _cap, _latest_frame, _latest_frame_ts

    while not _reader_stop:
        if _cap is None:
            _cap = _open_capture(stream_url)

        ret, frame = _cap.read()
        if ret:
            with _frame_lock:
                _latest_frame = frame.copy()
                _latest_frame_ts = time.time()
            continue

        try:
            _cap.release()
        except Exception:
            pass
        _cap = None
        time.sleep(0.2)


def _ensure_reader(stream_url):
    global _cap, _cap_stream_url, _reader_thread

    if _cap_stream_url != stream_url:
        if _cap is not None:
            try:
                _cap.release()
            except Exception:
                pass
        _cap = None
        _cap_stream_url = stream_url

    if _reader_thread is None or not _reader_thread.is_alive():
        _reader_thread = threading.Thread(target=_reader_loop, args=(stream_url,), daemon=True)
        _reader_thread.start()


def _get_latest_frame(stream_url, wait_seconds=2.0):
    global _cap, _latest_frame, _latest_frame_ts

    with _frame_lock:
        if _latest_frame is not None and time.time() - _latest_frame_ts <= 5:
            return _latest_frame.copy()

    _ensure_reader(stream_url)
    deadline = time.time() + wait_seconds
    while time.time() < deadline:
        with _frame_lock:
            if _latest_frame is not None and time.time() - _latest_frame_ts <= 5:
                return _latest_frame.copy()
        time.sleep(0.03)

    cap = _cap or _open_capture(stream_url)
    ret, frame = cap.read()
    if ret:
        with _frame_lock:
            _latest_frame = frame.copy()
            _latest_frame_ts = time.time()
        return frame
    return None


def jiekou(data):
    """
    jiekou接口: RTSP视频帧采集 → MinIO, 同时存最新frame_url到Redis供大屏使用

    data字典数据:
        stream_url: str  RTSP地址

    返回:
        frame_url: str   MinIO图片URL
        timestamp: str   采集时间戳
        frame_id: str    帧唯一ID
    """
    _ensure_lifecycle()
    stream_url = data.get("stream_url", "rtsp://admin:ngsk0809@10.21.2.240:554/cam/realmonitor?channel=1&subtype=0")

    frame = _get_latest_frame(stream_url)
    if frame is None:
        return {"msg": "RTSP读取失败", "data": {"frame_url": None, "timestamp": None, "frame_id": None}}

    frame = cv2.resize(frame, (1280, 720))
    _, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])

    frame_id = uuid.uuid4().hex[:12]
    object_name = f"capture/{time.strftime('%Y%m%d')}/{frame_id}.jpg"

    _minio.put_object(BUCKET, object_name, BytesIO(jpg.tobytes()), len(jpg), content_type="image/jpeg")

    url = f"http://{MINIO_ENDPOINT}/{BUCKET}/{object_name}"

    # 存最新 frame_url 到 Redis 供大屏读取
    try:
        import functions
        r = functions.getRedisConn()
        r.set("dashboard:latest_frame", url)
        r.set("dashboard:latest_frame_ts", time.time())
        functions.releaseRedisConn(r)
    except Exception:
        pass

    return {
        "msg": "success",
        "data": {
            "frame_url": url,
            "frame_ts": time.time(),
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "frame_id": frame_id,
        }
    }
