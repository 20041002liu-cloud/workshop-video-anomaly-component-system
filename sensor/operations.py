#!/usr/bin/env python
# -*- coding: utf-8 -*-
import json
import urllib.request
import numpy as np
import cv2

_prev_gray = None
_prev_url = ""
_frame_count = 0
_last_result = None


def _chain_context(data):
    context = {}
    if "landmarks_json" in data:
        context["pose_json"] = data.get("landmarks_json")
    for key in ("pose_json", "person_count", "annotated_url", "annotated_ts", "processed_url", "frame_url", "frame_ts"):
        if key in data:
            context[key] = data.get(key)
    return context


def _with_chain_fields(data, payload):
    result = dict(payload)
    result.update(_chain_context(data))
    return result


def _download_gray(url):
    resp = urllib.request.urlopen(url)
    img = cv2.imdecode(np.frombuffer(resp.read(), np.uint8), cv2.IMREAD_GRAYSCALE)
    return img


def sen(data):
    """
    sen接口: 光流法运动幅值检测（每6帧执行一次）

    data字典数据:
        processed_url: str   当前帧URL
        prev_frame_url: str  前一帧URL

    返回:
        motion_level: float     总运动幅值
        motion_regions: str     4象限幅值JSON数组
    """
    global _prev_gray, _prev_url, _frame_count, _last_result
    _frame_count += 1
    if _frame_count % 6 != 0:
        if _last_result is not None:
            return {"msg": _last_result.get("msg", "success"), "data": _with_chain_fields(data, _last_result.get("data", {}))}
        payload = {"motion_level": 0.0, "motion_regions": "[0,0,0,0]"}
        return {"msg": "success", "data": _with_chain_fields(data, payload)}

    url = data.get("processed_url")
    if not url:
        payload = {"motion_level": 0.0, "motion_regions": "[0,0,0,0]"}
        return {"msg": "缺少processed_url", "data": _with_chain_fields(data, payload)}
    gray = _download_gray(url)

    if gray is None:
        payload = {"motion_level": 0.0, "motion_regions": "[0,0,0,0]"}
        return {"msg": "图片解码失败", "data": _with_chain_fields(data, payload)}

    if _prev_gray is None or _prev_url == url:
        _prev_gray = gray
        _prev_url = url
        payload = {"motion_level": 0.0, "motion_regions": "[0,0,0,0]"}
        return {"msg": "success", "data": _with_chain_fields(data, payload)}

    flow = cv2.calcOpticalFlowFarneback(_prev_gray, gray, None, 0.5, 3, 15, 3, 5, 1.2, 0)
    mag = np.sqrt(flow[..., 0] ** 2 + flow[..., 1] ** 2)
    motion_level = round(float(np.mean(mag)), 6)

    h, w = mag.shape
    regions = [
        round(float(np.mean(mag[:h // 2, :w // 2])), 6),
        round(float(np.mean(mag[:h // 2, w // 2:])), 6),
        round(float(np.mean(mag[h // 2:, :w // 2])), 6),
        round(float(np.mean(mag[h // 2:, w // 2:])), 6),
    ]

    _prev_gray = gray
    _prev_url = url

    payload = {
        "motion_level": motion_level,
        "motion_regions": json.dumps(regions),
    }
    result = {"msg": "success", "data": _with_chain_fields(data, payload)}
    _last_result = result
    return result
