#!/usr/bin/env python
# -*- coding: utf-8 -*-
import json
import socket
import struct
import datetime

PLC_IP = "10.21.2.233"
PLC_PORT = 502
PLC_TIMEOUT = 5

SENSOR_MAP = {
    "voltage":              {"addr": 2000, "div": 10,  "unit": "0.1V"},
    "current":              {"addr": 2001, "div": 100, "unit": "0.01A"},
    "instantaneous_power":  {"addr": 2002, "div": 1,   "unit": "W"},
    "power_factor":         {"addr": 2003, "div": 1000,"unit": "COS"},
    "frequency":            {"addr": 2004, "div": 100, "unit": "0.01Hz"},
    "total_active_energy":  {"addr": 2005, "div": 100, "unit": "0.01kwh"},
    "water_usage":          {"addr": 2010, "div": 100, "unit": "0.01m3"},
    "humidity":             {"addr": 2020, "div": 10,  "unit": "%RH"},
    "temperature":          {"addr": 2021, "div": 10,  "unit": "°C"},
    "noise":                {"addr": 2030, "div": 1,   "unit": "dB"},
    "smoke":                {"addr": 2040, "div": 1,   "unit": "ppm"},
    "x_tilt":               {"addr": 2050, "div": 100, "unit": "°"},
    "y_tilt":               {"addr": 2051, "div": 100, "unit": "°"},
    "z_tilt":               {"addr": 2052, "div": 100, "unit": "°"},
    "length":               {"addr": 2060, "div": 10,  "unit": "mm"},
    "pressure":             {"addr": 2070, "div": 10,  "unit": "kpa"},
    "wind_speed":           {"addr": 2080, "div": 10,  "unit": "m/s"},
    "ph":                   {"addr": 2099, "div": 1,   "unit": ""},
    "illuminance":          {"addr": 2140, "div": 1,   "unit": "Lux"},
    "safety_grating":       {"addr": 2145, "div": 1,   "unit": "0/1"},
}


def _chain_context(data):
    context = {}
    for key in (
        "pose_json",
        "motion_level",
        "motion_regions",
        "person_count",
        "annotated_url",
        "annotated_ts",
        "processed_url",
        "frame_url",
        "frame_ts",
    ):
        if key in data:
            context[key] = data.get(key)
    return context


def _read_register(sock, address):
    req = struct.pack('>HHHBBHH', 1, 0, 6, 1, 3, address, 1)
    sock.send(req)
    resp = sock.recv(1024)
    if len(resp) >= 11 and resp[7] == 3:
        return struct.unpack('>H', resp[9:11])[0]
    return None


def read(data):
    """
    read接口: PLC Modbus TCP 批量读取20路传感器

    data字典数据:
        sensor_ids: str 可选，逗号分隔，空=全部

    返回:
        sensor_json: str  传感器值JSON字符串
        timestamp: str    采集时间
        count: int        成功读取数量
    """
    ids_str = (data.get("sensor_ids") or "").strip()
    target_ids = [s.strip() for s in ids_str.split(",") if s.strip()] if ids_str else list(SENSOR_MAP.keys())

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(PLC_TIMEOUT)
    readings = {}

    try:
        sock.connect((PLC_IP, PLC_PORT))
        for sid in target_ids:
            cfg = SENSOR_MAP.get(sid)
            if not cfg:
                continue
            raw = _read_register(sock, cfg["addr"])
            if raw is not None:
                readings[sid] = {"raw": raw, "value": round(raw / cfg["div"], 2), "unit": cfg["unit"]}
    finally:
        sock.close()

    sensor_json_str = json.dumps(readings, ensure_ascii=False)
    ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # 存最新传感器数据到 Redis 供大屏读取
    try:
        import functions
        r = functions.getRedisConn()
        r.set("dashboard:latest_sensors", sensor_json_str)
        # 维护最近60条历史记录供曲线图
        entry = json.dumps({"ts": ts, "sensors": readings}, ensure_ascii=False)
        r.lpush("dashboard:sensor_history", entry)
        r.ltrim("dashboard:sensor_history", 0, 59)
        functions.releaseRedisConn(r)
    except Exception:
        pass

    result_data = {
        "sensor_json": sensor_json_str,
        "timestamp": ts,
        "count": len(readings),
    }
    result_data.update(_chain_context(data))
    return {"msg": "success", "data": result_data}
