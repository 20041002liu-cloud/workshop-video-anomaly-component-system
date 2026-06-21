#!/usr/bin/env python
# -*- coding: utf-8 -*-
import json
import os
import subprocess
import sys
import argparse
from pathlib import Path


ROOT = Path(__file__).resolve().parent

COMPONENTS = [
    {"dir": "capture", "id": "3123008187_capture", "name": "video_capture", "cid": "2062827070062931964"},
    {"dir": "preprocess", "id": "3123008187_pre", "name": "video_preprocess", "cid": "2062827070062931965"},
    {"dir": "pose", "id": "3123008187_MediaPipe", "name": "pose_analyzer", "cid": "2062827070062931966"},
    {"dir": "sensor", "id": "3123008187_sensor", "name": "detect", "cid": "2062827070062931967"},
    {"dir": "duqu", "id": "3123008187_duqu", "name": "plc_reader", "cid": "2062827070062931968"},
    {"dir": "judge", "id": "3123008187_judge", "name": "anomaly_engine", "cid": "2062827070062931970"},
    {"dir": "log", "id": "3123008187_log", "name": "alert_logger", "cid": "2062827070062931971"},
    {"dir": "exe", "id": "3123008187_exe", "name": "plc_writer", "cid": "2062827070062931972"},
    {"dir": "serve", "id": "3123008187_serve", "name": "dashboard", "cid": "2062827070062931973"},
]


def build_env(component):
    env = os.environ.copy()
    env["ISDP_JSON"] = json.dumps(
        {
            "isdp.instance-id": component["id"],
            "isdp.nacos-namespace": "component",
            "isdp.instance-name": component["name"],
            "isdp.component-id": component["cid"],
            "isdp.nacos": "10.21.221.12:8848",
            "isdp.ip": "10.21.221.12",
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return env


def start_component(component):
    cwd = ROOT / component["dir"]
    out_path = cwd / "run.live.log"
    err_path = cwd / "run.live.err.log"
    pid_path = cwd / "run.live.pid"

    out_file = open(out_path, "w", encoding="utf-8")
    err_file = open(err_path, "w", encoding="utf-8")

    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)

    proc = subprocess.Popen(
        [sys.executable, "-u", "init.py"],
        cwd=str(cwd),
        env=build_env(component),
        stdout=out_file,
        stderr=err_file,
        creationflags=creationflags,
    )
    pid_path.write_text(str(proc.pid), encoding="utf-8")
    return proc.pid


def main():
    parser = argparse.ArgumentParser(description="Start component instances.")
    parser.add_argument("components", nargs="*", help="Component dirs to start, empty means all.")
    args = parser.parse_args()
    selected = set(args.components)

    for component in COMPONENTS:
        if selected and component["dir"] not in selected and component["id"] not in selected:
            continue
        pid = start_component(component)
        print(f"START {component['id']} pid={pid} dir={component['dir']}")


if __name__ == "__main__":
    main()
