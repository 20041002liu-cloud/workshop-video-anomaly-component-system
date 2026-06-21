#!/usr/bin/env python
# -*- coding: utf-8 -*-
import os
import sys
import time
import unittest
import importlib.util

import numpy as np


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAPTURE_DIR = os.path.join(ROOT, "capture")
if CAPTURE_DIR not in sys.path:
    sys.path.insert(0, CAPTURE_DIR)


def load_capture_operations():
    path = os.path.join(CAPTURE_DIR, "operations.py")
    spec = importlib.util.spec_from_file_location("capture_operations_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class CaptureLatestFrameTests(unittest.TestCase):
    def test_get_latest_frame_returns_cached_frame_without_reading_stale_queue(self):
        capture_ops = load_capture_operations()

        fresh = np.full((4, 4, 3), 255, dtype=np.uint8)

        class StaleCapture:
            def read(self):
                raise AssertionError("jiekou should use the latest cached frame, not read once from RTSP")

        old_cap = capture_ops._cap
        old_stream = getattr(capture_ops, "_cap_stream_url", None)
        old_latest = getattr(capture_ops, "_latest_frame", None)
        old_ts = getattr(capture_ops, "_latest_frame_ts", 0)
        capture_ops._cap = StaleCapture()
        capture_ops._cap_stream_url = "rtsp://example/live"
        capture_ops._latest_frame = fresh
        capture_ops._latest_frame_ts = time.time()
        try:
            frame = capture_ops._get_latest_frame("rtsp://example/live")
        finally:
            capture_ops._cap = old_cap
            capture_ops._cap_stream_url = old_stream
            capture_ops._latest_frame = old_latest
            capture_ops._latest_frame_ts = old_ts

        self.assertTrue(np.array_equal(frame, fresh))


if __name__ == "__main__":
    unittest.main()
