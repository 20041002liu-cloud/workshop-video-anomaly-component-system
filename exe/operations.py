#!/usr/bin/env python
# -*- coding: utf-8 -*-
import json
import os
import socket
import struct
import sys
import threading
import time

PLC_IP = "10.21.2.233"
PLC_PORT = 502
PLC_TIMEOUT = 5

_monitor_lock = threading.Lock()
_monitor_thread = None
_monitor_started = False


def _write_register(sock, address, value):
    req = struct.pack('>HHHBBHH', 1, 0, 6, 1, 6, address, value)
    sock.send(req)
    resp = sock.recv(1024)
    return len(resp) >= 12 and resp[7] == 6


def _ensure_project_root():
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if project_root not in sys.path:
        sys.path.insert(0, project_root)


def _result_data(result):
    if isinstance(result, dict):
        return result.get("data") or {}
    return {}


def _write_actions(actions_value):
    actions = json.loads(actions_value) if isinstance(actions_value, str) else actions_value

    if not actions:
        return {"exec_result": "success", "written": 0, "failed": 0}

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(PLC_TIMEOUT)
    ok, fail = 0, 0

    try:
        sock.connect((PLC_IP, PLC_PORT))
        for act in actions:
            addr_str = act["addr"]
            address = int(addr_str[1:])  # "D2502" -> 2502
            value = int(act["value"])
            if _write_register(sock, address, value):
                ok += 1
            else:
                fail += 1
    finally:
        sock.close()

    if ok == len(actions):
        result = "success"
    elif ok > 0:
        result = "partial"
    else:
        result = "failed"

    return {"exec_result": result, "written": ok, "failed": fail}


def _run_monitor_once():
    _ensure_project_root()
    from capture import operations as capture_ops
    from duqu import operations as duqu_ops
    from judge import operations as judge_ops
    from log import operations as log_ops
    from pose import operations as pose_ops
    from preprocess import operations as preprocess_ops
    from sensor import operations as sensor_ops

    capture_data = _result_data(capture_ops.jiekou({}))
    preprocess_data = _result_data(preprocess_ops.preprocess(capture_data))
    pose_data = _result_data(pose_ops.digieye(preprocess_data))
    sensor_data = _result_data(sensor_ops.sen(pose_data))
    plc_data = _result_data(duqu_ops.read(sensor_data))
    judge_data = _result_data(judge_ops.panduan(plc_data))

    try:
        log_ops.logger(judge_data)
    except Exception as exc:
        print(f"monitor logger failed: {exc}")

    return _write_actions(judge_data.get("actions", "[]"))


def _monitor_loop(interval):
    while True:
        try:
            _run_monitor_once()
        except Exception as exc:
            print(f"monitor loop failed: {exc}")
        time.sleep(interval)


def _start_monitor(interval=0.5):
    global _monitor_thread, _monitor_started

    with _monitor_lock:
        if _monitor_started and _monitor_thread is not None and _monitor_thread.is_alive():
            return True

        _monitor_started = True
        _monitor_thread = threading.Thread(target=_monitor_loop, args=(float(interval),), daemon=True)
        _monitor_thread.start()
        return True


def zhixing(data):
    """
    zhixing接口: PLC Modbus TCP 写入执行器寄存器

    data字典数据:
        actions: str  JSON数组 [{"addr":"D2502","value":1},...]

    返回:
        exec_result: str  "success"|"partial"|"failed"
        written: int      成功写入数
        failed: int       失败数
    """
    actions_str = data.get("actions") or data.get("actions_json") or "[]"
    interval = float(data.get("monitor_interval", 0.5))
    monitor_started = _start_monitor(interval)
    result_data = _write_actions(actions_str)
    result_data["monitor_started"] = monitor_started
    return {"msg": "success", "data": result_data}
