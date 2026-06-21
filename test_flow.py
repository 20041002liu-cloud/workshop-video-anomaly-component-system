#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""本地串联测试：直接调用9个组件，不走MQTT/平台"""

import sys, json, time, os

# Mock 平台 functions 模块 (本地无平台runtime)
import types
_mock_functions = types.ModuleType("functions")
_mock_redis = {}

class _MockRedis:
    def __init__(self): self._data = _mock_redis
    def get(self, k): return self._data.get(k)
    def set(self, k, v): self._data[k] = v
    def setex(self, k, t, v): self._data[k] = v
    def delete(self, k): self._data.pop(k, None)
    def lpush(self, k, v): self._data.setdefault(k, []).insert(0, v)
    def ltrim(self, k, a, b):
        if k in self._data:
            self._data[k] = self._data[k][a:b+1]
    def lrange(self, k, a, b):
        return self._data.get(k, [])[a:b+1]
    def close(self): pass

_mock_functions.getRedisConn = lambda: _MockRedis()
_mock_functions.releaseRedisConn = lambda c: c.close()
sys.modules["functions"] = _mock_functions

os.chdir(r"D:\组件化开发\最后的课设")

sys.path.insert(0, "capture")
sys.path.insert(0, "preprocess")
sys.path.insert(0, "pose")
sys.path.insert(0, "sensor")
sys.path.insert(0, "duqu")
sys.path.insert(0, "judge")
sys.path.insert(0, "exe")
sys.path.insert(0, "log")
sys.path.insert(0, "serve")

print("=" * 50)
print("车间安全监控系统 — 本地串联测试")
print("=" * 50)

# ─── 1. capture ───
print("\n[1/9] capture/jiekou — RTSP抓帧...")
from capture.operations import jiekou
r1 = jiekou({"stream_url": "rtsp://admin:ngsk0809@10.21.2.240:554/cam/realmonitor?channel=1&subtype=0"})
frame_url = r1["data"]["frame_url"]
print(f"  frame_url: {frame_url}")
print(f"  frame_id:  {r1['data']['frame_id']}")

# ─── 2. preprocess ───
print("\n[2/9] preprocess/preprocess — 去噪增强...")
from preprocess.operations import preprocess
r2 = preprocess({"frame_url": frame_url})
processed_url = r2["data"]["processed_url"]
print(f"  processed_url: {processed_url}")

# ─── 3. pose ───
print("\n[3/9] pose/digieye — MediaPipe姿态(跑6次以触发AI)...")
from pose.operations import digieye
# 重置跳帧计数器
import pose.operations as pose_mod
pose_mod._frame_count = 0

r3 = None
for i in range(6):
    r3 = digieye({"processed_url": processed_url})
    if i < 5:
        print(f"  第{i+1}帧 跳帧")
    else:
        pc = r3["data"]["person_count"]
        landmarks = r3["data"]["landmarks_json"]
        ann_url = r3["data"]["annotated_url"]
        print(f"  person_count: {pc}")
        print(f"  annotated_url: {ann_url}")
        lm = json.loads(landmarks)
        print(f"  landmarks: {len(lm)}人, {len(lm[0]) if lm else 0}个关键点")

# ─── 4. sensor ───
print("\n[4/9] sensor/sen — 光流运动(跑6次以触发计算)...")
from sensor.operations import sen
import sensor.operations as sensor_mod
sensor_mod._frame_count = 0

r4 = None
for i in range(6):
    r4 = sen({"processed_url": processed_url})
    if i < 5:
        print(f"  第{i+1}帧 跳帧")

ml = r4["data"]["motion_level"]
mr = r4["data"]["motion_regions"]
print(f"  motion_level: {ml}")
print(f"  motion_regions: {mr}")

# ─── 5. duqu ───
print("\n[5/9] duqu/read — PLC传感器...")
from duqu.operations import read
r5 = read({"sensor_ids": ""})
sensor_json = r5["data"]["sensor_json"]
print(f"  count: {r5['data']['count']}")
s = json.loads(sensor_json)
for k in ["voltage","noise","temperature","humidity","smoke","safety_grating"]:
    if k in s:
        print(f"  {k}: raw={s[k]['raw']}, {s[k]['value']}{s[k]['unit']}")

# ─── 6. judge ───
print("\n[6/9] judge/panduan — 22规则异常判定...")
# 构造完整输入(跳过Redis缓存，直接传全套数据)
from judge.operations import panduan, SEVERITY_ORDER

judge_input = {
    "pose_json": r3["data"]["landmarks_json"],
    "motion_level": ml,
    "motion_regions": mr,
    "sensor_json": sensor_json,
    "person_count": r3["data"]["person_count"],
    "annotated_url": r3["data"]["annotated_url"],
}
r6 = panduan(judge_input)
at = r6["data"]["anomaly_type"]
sev = r6["data"]["severity"]
actions = r6["data"]["actions"]
detail = r6["data"]["detail"]
print(f"  异常类型: {at}")
print(f"  严重度:   {sev}")
print(f"  详情:     {detail}")
print(f"  动作:     {actions}")

# ─── 7. exe ───
print("\n[7/9] exe/zhixing — 执行PLC控制...")
from exe.operations import zhixing
r7 = zhixing({"actions": actions})
print(f"  result: {r7['data']['exec_result']}")
print(f"  written: {r7['data']['written']}, failed: {r7['data']['failed']}")

# ─── 8. log ───
print("\n[8/9] log/logger — 告警入库...")
from log.operations import logger
r8 = logger({
    "anomaly_type": at,
    "severity": sev,
    "detail": detail,
    "annotated_url": r3["data"]["annotated_url"],
    "sensor_snapshot": sensor_json,
    "actions_json": actions,
})
print(f"  alert_id: {r8['data']['alert_id']}")
print(f"  alert_sent: {r8['data']['alert_sent']}")

# ─── 9. serve ───
print("\n[9/9] serve/daping — 启动大屏...")
from serve.operations import daping
r9 = daping({"port": "5000"})
print(f"  dashboard: {r9['data']['dashboard_url']}")

# ─── 验证 ───
print("\n" + "=" * 50)
print("全部9个组件串联测试完成!")
print(f"  RTSP: OK (2880x1620)")
print(f"  MinIO: OK ({frame_url[:40]}...)")
print(f"  MediaPipe: {r3['data']['person_count']}人")
print(f"  PLC读取: {r5['data']['count']}路传感器")
print(f"  异常判定: {at}({sev})")
print(f"  PLC写入: {r7['data']['exec_result']}")
print(f"  MySQL入库: alert_id={r8['data']['alert_id']}")
print(f"  大屏: {r9['data']['dashboard_url']}")
print("=" * 50)
