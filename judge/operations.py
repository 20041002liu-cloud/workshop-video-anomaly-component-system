#!/usr/bin/env python
# -*- coding: utf-8 -*-
import json
import time

REDIS_PREFIX = "anomaly:"

# ─── 阈值常量 ───
STILL_DISP_THRESHOLD = 0.01
STILL_DURATION = 30
FALL_SHOULDER_HIP_DIFF = 0.05
NOISE_THRESHOLD = 800
TEMP_THRESHOLD = 400
HUMIDITY_THRESHOLD = 900
VOLTAGE_LOW = 2000
VOLTAGE_HIGH = 2500
POWER_FACTOR_LOW = 500
FREQUENCY_NOMINAL = 5000
FREQUENCY_DRIFT = 200
ILLUMINANCE_DROP = 0.5
UNATTENDED_DURATION = 60
CONFLICT_DIST = 0.05
CONFLICT_MOTION = 0.005

SEVERITY_ORDER = {"极高": 4, "高": 3, "中": 2, "低": 1}


def _get_redis():
    import functions
    return functions.getRedisConn()


def _r_get_json(r, key, default=None):
    v = r.get(REDIS_PREFIX + key)
    return json.loads(v) if v else default


def _r_set_json(r, key, obj, ttl=300):
    r.setex(REDIS_PREFIX + key, ttl, json.dumps(obj, ensure_ascii=False))


def _push(r, key, value, max_len=60):
    hist = _r_get_json(r, key) or []
    hist.append({"ts": time.time(), "v": value})
    if len(hist) > max_len:
        hist = hist[-max_len:]
    _r_set_json(r, key, hist)
    return hist


def _mean_std(hist):
    if len(hist) < 3:
        return None, None
    vals = [h["v"] for h in hist]
    mean = sum(vals) / len(vals)
    std = (sum((v - mean) ** 2 for v in vals) / len(vals)) ** 0.5
    return mean, std


# ═════════════════════════════════════════════════
#  视频维度 8 条
# ═════════════════════════════════════════════════

def _check_video(pose_json, motion_level, person_count, r):
    anomalies = []
    lm_list = json.loads(pose_json) if isinstance(pose_json, str) else (pose_json or [])

    centers = []
    for i, lm in enumerate(lm_list):
        # ── 1. 人员静止 ──
        prev_key = f"prev_lm_{i}"
        prev = _r_get_json(r, prev_key)
        if prev:
            disp_sum = 0
            cnt = 0
            for k in lm:
                if k in prev:
                    dx = lm[k]["x"] - prev[k]["x"]
                    dy = lm[k]["y"] - prev[k]["y"]
                    disp_sum += (dx ** 2 + dy ** 2) ** 0.5
                    cnt += 1
            avg_disp = disp_sum / cnt if cnt else 1
            still_key = f"still_{i}"
            still_hist = _r_get_json(r, still_key) or []
            if avg_disp < STILL_DISP_THRESHOLD:
                still_hist.append(time.time())
            else:
                still_hist = []
            still_hist = still_hist[-10:]
            _r_set_json(r, still_key, still_hist)
            if len(still_hist) > 0 and (time.time() - still_hist[0]) > STILL_DURATION:
                anomalies.append({"type": "人员静止", "severity": "中", "detail": f"人员{i}静止>{STILL_DURATION}s"})
        _r_set_json(r, prev_key, lm)

        # ── 2. 人员倒地 ──
        if "pt11" in lm and "pt23" in lm:
            sy = (lm["pt11"]["y"] + lm.get("pt12", lm["pt11"])["y"]) / 2
            hy = (lm["pt23"]["y"] + lm.get("pt24", lm["pt23"])["y"]) / 2
            if abs(sy - hy) < FALL_SHOULDER_HIP_DIFF:
                anomalies.append({"type": "人员倒地", "severity": "高", "detail": f"人员{i}可能倒地"})

        # ── 7. 违规攀爬 ──
        if "pt0" in lm:
            hy = lm["pt0"]["y"]
            hist = _push(r, "head_y", hy)
            mean, std = _mean_std(hist)
            if mean and std and std > 0 and hy < mean - 2 * std:
                anomalies.append({"type": "违规攀爬", "severity": "高", "detail": f"人员{i}可能攀爬"})

        # 骨架中心
        xs = [lm[k]["x"] for k in lm if isinstance(lm[k], dict) and lm[k].get("v", 0) > 0.5]
        ys = [lm[k]["y"] for k in lm if isinstance(lm[k], dict) and lm[k].get("v", 0) > 0.5]
        if xs and ys:
            centers.append((sum(xs) / len(xs), sum(ys) / len(ys)))

    # ── 3. 人员奔跑 ──
    prev_centers = _r_get_json(r, "centers")
    if prev_centers and centers:
        hist = _r_get_json(r, "speed_hist") or []
        for i, (cx, cy) in enumerate(centers):
            if i < len(prev_centers):
                px, py = prev_centers[i]
                speed = ((cx - px) ** 2 + (cy - py) ** 2) ** 0.5
                hist.append({"ts": time.time(), "v": speed})
                if len(hist) > 60:
                    hist = hist[-60:]
        if hist:
            mean, std = _mean_std(hist)
            latest = hist[-1]["v"]
            if mean and std and std > 0 and latest > mean + 2 * std:
                anomalies.append({"type": "人员奔跑", "severity": "中", "detail": f"速度{latest:.4f}>均值{mean:.4f}+2σ"})
            _r_set_json(r, "speed_hist", hist)
    _r_set_json(r, "centers", centers)

    # ── 4. 区域入侵 ──
    forbidden = [{"x": 0.65, "y": 0.0, "w": 0.35, "h": 1.0}]
    for i, (cx, cy) in enumerate(centers):
        for f in forbidden:
            if f["x"] < cx < f["x"] + f["w"] and f["y"] < cy < f["y"] + f["h"]:
                anomalies.append({"type": "区域入侵", "severity": "高", "detail": f"人员{i}进入禁入区"})

    # ── 5. 多人冲突 ──
    if len(centers) >= 2:
        for i in range(len(centers)):
            for j in range(i + 1, len(centers)):
                dist = ((centers[i][0] - centers[j][0]) ** 2 + (centers[i][1] - centers[j][1]) ** 2) ** 0.5
                if dist < CONFLICT_DIST and motion_level > CONFLICT_MOTION:
                    anomalies.append({"type": "多人冲突", "severity": "高", "detail": f"人员{i}和{j}距离{dist:.3f}+高运动量"})

    # ── 6. 无人值守 ──
    if person_count == 0:
        start = _r_get_json(r, "unattended")
        if start is None:
            _r_set_json(r, "unattended", time.time())
        elif time.time() - start > UNATTENDED_DURATION:
            anomalies.append({"type": "无人值守", "severity": "低", "detail": f"无人>{UNATTENDED_DURATION}s"})
    else:
        r.delete(REDIS_PREFIX + "unattended")

    # ── 8. 设备震动 ──
    hist = _push(r, "motion_hist", motion_level)
    mean, std = _mean_std(hist)
    if mean and std and std > 0 and motion_level > mean + 3 * std:
        anomalies.append({"type": "设备震动", "severity": "中", "detail": f"幅值{motion_level:.4f}>均值{mean:.4f}+3σ"})

    return anomalies


# ═════════════════════════════════════════════════
#  PLC 环境维度 10 条
# ═════════════════════════════════════════════════

def _check_plc(sensor_json, r):
    anomalies = []
    s = json.loads(sensor_json) if isinstance(sensor_json, str) else (sensor_json or {})

    def raw(sid):
        return s.get(sid, {}).get("raw", 0)

    # 9. 火警
    if raw("smoke") > 0:
        anomalies.append({"type": "火警", "severity": "极高", "detail": f"烟感={raw('smoke')}ppm"})

    # 10. 入侵危险区
    if raw("safety_grating") == 0:
        anomalies.append({"type": "入侵危险区", "severity": "高", "detail": "安全光栅被触发"})

    # 11. 噪音超标
    if raw("noise") > NOISE_THRESHOLD:
        anomalies.append({"type": "噪音超标", "severity": "中", "detail": f"噪音={raw('noise')}dB"})

    # 12. 温度过热
    if raw("temperature") > TEMP_THRESHOLD:
        anomalies.append({"type": "温度过热", "severity": "中", "detail": f"温度={raw('temperature')/10:.1f}°C"})

    # 13. 湿度过高
    if raw("humidity") > HUMIDITY_THRESHOLD:
        anomalies.append({"type": "湿度过高", "severity": "低", "detail": f"湿度={raw('humidity')/10:.1f}%RH"})

    # 14. 电压异常
    v = raw("voltage")
    if v < VOLTAGE_LOW or v > VOLTAGE_HIGH:
        anomalies.append({"type": "电压异常", "severity": "中", "detail": f"电压={v/10:.1f}V"})

    # 15. 电流突变
    curr = raw("current")
    hist = _push(r, "current_hist", curr)
    mean, std = _mean_std(hist)
    if mean and std and std > 0 and abs(curr - mean) > 3 * std:
        anomalies.append({"type": "电流突变", "severity": "中", "detail": f"电流={curr/100:.2f}A"})

    # 16. 功率因数低
    pf = raw("power_factor")
    if pf < POWER_FACTOR_LOW:
        anomalies.append({"type": "功率因数低", "severity": "低", "detail": f"功率因数={pf/1000:.3f}"})

    # 17. 光照骤降
    illum = raw("illuminance")
    prev_illum = _r_get_json(r, "prev_illum")
    if prev_illum is not None and illum < prev_illum * ILLUMINANCE_DROP:
        anomalies.append({"type": "光照骤降", "severity": "低", "detail": f"光照{prev_illum}→{illum}Lux"})
    _r_set_json(r, "prev_illum", illum)

    # 18. 频率偏移
    freq = raw("frequency")
    if abs(freq - FREQUENCY_NOMINAL) > FREQUENCY_DRIFT:
        anomalies.append({"type": "频率偏移", "severity": "中", "detail": f"频率={freq/100:.2f}Hz"})

    return anomalies


# ═════════════════════════════════════════════════
#  交叉验证维度 4 条
# ═════════════════════════════════════════════════

def _check_cross(pose_json, sensor_json, video_a, plc_a, r):
    anomalies = []
    s = json.loads(sensor_json) if isinstance(sensor_json, str) else (sensor_json or {})

    smoke = s.get("smoke", {}).get("raw", 0)
    grating = s.get("safety_grating", {}).get("raw", 1)
    has_running = any(a["type"] == "人员奔跑" for a in video_a)
    has_intrusion = any(a["type"] == "区域入侵" for a in video_a)
    has_noise = any(a["type"] == "噪音超标" for a in plc_a)
    has_vibration = any(a["type"] == "设备震动" for a in video_a)

    # 19. 确认火灾
    if smoke > 0 and has_running:
        anomalies.append({"type": "确认火灾", "severity": "极高", "detail": "烟感报警+人员奔逃,确认火灾"})

    # 20. 确认入侵
    if grating == 0 and has_intrusion:
        anomalies.append({"type": "确认入侵", "severity": "极高", "detail": "光栅触发+禁入区有人"})

    # 21. 设备故障
    if has_noise and has_vibration:
        anomalies.append({"type": "设备故障", "severity": "高", "detail": "噪音+震动双异常,疑似设备故障"})

    # 22. 产线事故 — 光栅触发+电机运行中才判定
    motor_running = s.get("instantaneous_power", {}).get("raw", 0) > 100
    if grating == 0 and motor_running:
        anomalies.append({"type": "产线事故", "severity": "极高", "detail": "光栅触发+电机运行中,需立即停机"})

    return anomalies


# ═════════════════════════════════════════════════
#  响应策略
# ═════════════════════════════════════════════════

def _gen_actions(anomaly_type, severity):
    if severity == "极高":
        actions = [
            {"addr": "D2502", "value": 1},
            {"addr": "D2503", "value": 1},
            {"addr": "D2520", "value": 1},
        ]
        if anomaly_type in ("产线事故", "确认入侵"):
            actions.append({"addr": "D2510", "value": 0})
    elif severity == "高":
        actions = [
            {"addr": "D2500", "value": 1},
            {"addr": "D2503", "value": 1},
        ]
    elif severity == "中":
        actions = [{"addr": "D2500", "value": 1}]
    else:
        actions = [{"addr": "D2501", "value": 1}]
    return actions


# ═════════════════════════════════════════════════
#  主函数
# ═════════════════════════════════════════════════

def panduan(data):
    """
    panduan接口: 多维异常融合判定引擎(22条规则)

    支持多源碎片数据: 将各上游发来的字段缓存到Redis, 每次合并最新完整数据再判定。

    data字典数据(任一字段可缺省):
        pose_json: str        姿态关键点JSON
        motion_level: float   运动幅值
        motion_regions: str   4象限运动分布
        sensor_json: str      PLC传感器JSON
        person_count: int     人数

    返回:
        anomaly_type: str  异常类型
        severity: str      严重度(极高/高/中/低)
        actions: str        PLC控制指令JSON数组
        detail: str         异常详情
    """
    r = _get_redis()
    try:
        # ── 缓存各来源最新非空值到 Redis ──
        latest_fields = {
            "pose_json":       "pose_json",
            "motion_level":    "motion_level",
            "motion_regions":  "motion_regions",
            "sensor_json":     "sensor_json",
            "person_count":    "person_count",
            "annotated_url":   "annotated_url",
            "annotated_ts":    "annotated_ts",
        }
        for field, redis_key in latest_fields.items():
            val = data.get(field)
            if val is not None and val != "":
                _r_set_json(r, f"latest:{redis_key}", val)

        # ── 从 Redis 读取所有最新值合并 ──
        pose_json       = _r_get_json(r, "latest:pose_json") or "[]"
        motion_level    = float(_r_get_json(r, "latest:motion_level") or 0)
        motion_regions  = _r_get_json(r, "latest:motion_regions") or "[0,0,0,0]"
        sensor_json_val = _r_get_json(r, "latest:sensor_json") or "{}"
        person_count    = int(_r_get_json(r, "latest:person_count") or 0)
        annotated_url   = _r_get_json(r, "latest:annotated_url") or ""

        # ── 执行三组判定 ──
        video_a = _check_video(pose_json, motion_level, person_count, r)
        plc_a   = _check_plc(sensor_json_val, r)
        cross_a = _check_cross(pose_json, sensor_json_val, video_a, plc_a, r)

        all_a = cross_a + plc_a + video_a

        if not all_a:
            return {"msg": "success", "data": {"anomaly_type": "正常", "severity": "-", "actions": "[]", "actions_json": "[]", "detail": "系统运行正常", "annotated_url": annotated_url, "sensor_snapshot": sensor_json_val}}

        worst = max(all_a, key=lambda a: SEVERITY_ORDER.get(a["severity"], 0))
        actions = _gen_actions(worst["type"], worst["severity"])
        actions_str = json.dumps(actions, ensure_ascii=False)

        return {
            "msg": "success",
            "data": {
                "anomaly_type": worst["type"],
                "severity": worst["severity"],
                "actions": actions_str,
                "actions_json": actions_str,
                "detail": worst["detail"],
                "annotated_url": annotated_url,
                "sensor_snapshot": sensor_json_val,
            }
        }
    finally:
        import functions
        functions.releaseRedisConn(r)
