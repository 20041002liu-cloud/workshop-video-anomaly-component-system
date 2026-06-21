#!/usr/bin/env python
# -*- coding: utf-8 -*-
import json
import cv2
import os
import struct
import sys
import unittest
import numpy as np


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


class SerialMonitorTests(unittest.TestCase):
    def test_pose_builds_person_box_and_label_from_landmarks(self):
        import pose.operations as pose_ops

        landmarks = {
            "pt0": {"x": 0.50, "y": 0.10, "v": 0.9},
            "pt11": {"x": 0.45, "y": 0.30, "v": 0.9},
            "pt12": {"x": 0.55, "y": 0.30, "v": 0.9},
            "pt23": {"x": 0.44, "y": 0.65, "v": 0.9},
            "pt24": {"x": 0.56, "y": 0.65, "v": 0.9},
            "pt27": {"x": 0.46, "y": 0.92, "v": 0.9},
            "pt28": {"x": 0.54, "y": 0.92, "v": 0.9},
        }

        box, label = pose_ops._person_box_and_label(landmarks, 1280, 720, 0)

        self.assertEqual(label, "Person 0 / Standing")
        self.assertLessEqual(box[0], 576)
        self.assertGreaterEqual(box[2], 716)
        self.assertLessEqual(box[1], 72)
        self.assertGreaterEqual(box[3], 662)

    def test_pose_labels_intrusion_when_center_enters_forbidden_area(self):
        import pose.operations as pose_ops

        landmarks = {
            "pt11": {"x": 0.72, "y": 0.32, "v": 0.9},
            "pt12": {"x": 0.78, "y": 0.32, "v": 0.9},
            "pt23": {"x": 0.72, "y": 0.68, "v": 0.9},
            "pt24": {"x": 0.78, "y": 0.68, "v": 0.9},
        }

        _, label = pose_ops._person_box_and_label(landmarks, 1280, 720, 0)

        self.assertEqual(label, "Person 0 / Intrusion")

    def test_pose_draws_annotation_on_raw_color_frame_when_available(self):
        import pose.operations as pose_ops

        old_count = pose_ops._frame_count
        old_last = pose_ops._last_result
        old_download = pose_ops._download_color_image
        old_detector = pose_ops._get_detector
        old_put = pose_ops._minio.put_object

        class FakePoint:
            def __init__(self, x, y, visibility=0.9):
                self.x = x
                self.y = y
                self.z = 0
                self.visibility = visibility

        class FakeResult:
            pose_landmarks = [[FakePoint(0.5, 0.5) for _ in range(33)]]

        class FakeDetector:
            def detect(self, image):
                return FakeResult()

        captured = {}

        def fake_download(url):
            if url == "http://example/processed.jpg":
                return np.zeros((8, 8, 3), dtype=np.uint8)
            if url == "http://example/raw.jpg":
                img = np.zeros((8, 8, 3), dtype=np.uint8)
                img[:, :, 2] = 255
                return img
            return None

        def fake_put(bucket, obj, data, length, content_type):
            captured["bytes"] = data.read()

        pose_ops._frame_count = 5
        pose_ops._last_result = None
        pose_ops._download_color_image = fake_download
        pose_ops._get_detector = lambda: FakeDetector()
        pose_ops._minio.put_object = fake_put
        try:
            result = pose_ops.digieye({
                "processed_url": "http://example/processed.jpg",
                "frame_url": "http://example/raw.jpg",
            })
        finally:
            pose_ops._frame_count = old_count
            pose_ops._last_result = old_last
            pose_ops._download_color_image = old_download
            pose_ops._get_detector = old_detector
            pose_ops._minio.put_object = old_put

        self.assertEqual(result["data"]["person_count"], 1)
        self.assertIn("bytes", captured)
        annotated = cv2.imdecode(np.frombuffer(captured["bytes"], np.uint8), cv2.IMREAD_COLOR)
        self.assertIsNotNone(annotated)
        self.assertGreater(float(annotated[:, :, 2].mean()), float(annotated[:, :, 0].mean()) + 40)

    def test_pose_preserves_processed_url_when_skipping_frame(self):
        import pose.operations as pose_ops

        pose_ops._frame_count = 0
        pose_ops._last_result = None
        result = pose_ops.digieye({
            "frame_url": "http://example/raw.jpg",
            "processed_url": "http://example/processed.jpg",
        })

        data = result["data"]
        self.assertEqual(data["person_count"], 0)
        self.assertEqual(data["landmarks_json"], "[]")
        self.assertEqual(data["processed_url"], "http://example/processed.jpg")
        self.assertEqual(data["frame_url"], "http://example/raw.jpg")

    def test_sensor_preserves_pose_fields_when_skipping_frame(self):
        import sensor.operations as sensor_ops

        sensor_ops._frame_count = 0
        sensor_ops._last_result = None
        result = sensor_ops.sen({
            "processed_url": "http://example/processed.jpg",
            "landmarks_json": "[{\"pt0\": {}}]",
            "person_count": 1,
            "annotated_url": "http://example/pose.jpg",
        })

        data = result["data"]
        self.assertEqual(data["pose_json"], "[{\"pt0\": {}}]")
        self.assertEqual(data["person_count"], 1)
        self.assertEqual(data["annotated_url"], "http://example/pose.jpg")
        self.assertEqual(data["processed_url"], "http://example/processed.jpg")

    def test_plc_reader_preserves_upstream_analysis_fields(self):
        import duqu.operations as duqu_ops

        class FakeSocket:
            def settimeout(self, timeout):
                self.timeout = timeout

            def connect(self, address):
                self.address = address

            def send(self, request):
                self.request = request

            def recv(self, size):
                return (b"\x00" * 7) + b"\x03\x02" + struct.pack(">H", 2350)

            def close(self):
                pass

        old_socket = duqu_ops.socket.socket
        duqu_ops.socket.socket = lambda *args, **kwargs: FakeSocket()
        try:
            result = duqu_ops.read({
                "sensor_ids": "voltage",
                "pose_json": "[]",
                "motion_level": 0.12,
                "motion_regions": "[1,2,3,4]",
                "person_count": 2,
                "annotated_url": "http://example/pose.jpg",
            })
        finally:
            duqu_ops.socket.socket = old_socket

        data = result["data"]
        self.assertIn("sensor_json", data)
        self.assertEqual(data["pose_json"], "[]")
        self.assertEqual(data["motion_level"], 0.12)
        self.assertEqual(data["motion_regions"], "[1,2,3,4]")
        self.assertEqual(data["person_count"], 2)
        self.assertEqual(data["annotated_url"], "http://example/pose.jpg")

    def test_logger_preserves_actions_for_writer(self):
        import log.operations as log_ops

        class FakeCursor:
            lastrowid = 42

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def execute(self, sql, params=None):
                self.sql = sql
                self.params = params

        class FakeConnection:
            def cursor(self):
                return FakeCursor()

            def close(self):
                pass

        old_ensure = log_ops._ensure_table
        old_connect = log_ops.pymysql.connect
        log_ops._ensure_table = lambda: None
        log_ops.pymysql.connect = lambda **kwargs: FakeConnection()
        try:
            result = log_ops.logger({
                "anomaly_type": "正常",
                "severity": "低",
                "detail": "ok",
                "actions": "[{\"addr\":\"D2501\",\"value\":1}]",
            })
        finally:
            log_ops._ensure_table = old_ensure
            log_ops.pymysql.connect = old_connect

        self.assertEqual(result["data"]["alert_id"], 42)
        self.assertEqual(result["data"]["actions"], "[{\"addr\":\"D2501\",\"value\":1}]")

    def test_writer_uses_explicit_monitor_interval(self):
        import exe.operations as exe_ops

        if hasattr(exe_ops, "_monitor_started"):
            exe_ops._monitor_started = False

        calls = []
        old_start = getattr(exe_ops, "_start_monitor", None)
        exe_ops._start_monitor = lambda interval=3.0: calls.append(interval) or True
        try:
            result = exe_ops.zhixing({"actions": "[]", "monitor_interval": 3})
        finally:
            if old_start is None:
                delattr(exe_ops, "_start_monitor")
            else:
                exe_ops._start_monitor = old_start

        data = result["data"]
        self.assertEqual(data["exec_result"], "success")
        self.assertTrue(data["monitor_started"])
        self.assertEqual(calls, [3.0])

    def test_writer_defaults_monitor_interval_to_half_second(self):
        import exe.operations as exe_ops

        if hasattr(exe_ops, "_monitor_started"):
            exe_ops._monitor_started = False

        calls = []
        old_start = getattr(exe_ops, "_start_monitor", None)
        exe_ops._start_monitor = lambda interval=0.5: calls.append(interval) or True
        try:
            result = exe_ops.zhixing({"actions": "[]"})
        finally:
            if old_start is None:
                delattr(exe_ops, "_start_monitor")
            else:
                exe_ops._start_monitor = old_start

        self.assertEqual(result["data"]["exec_result"], "success")
        self.assertEqual(calls, [0.5])


if __name__ == "__main__":
    unittest.main()
