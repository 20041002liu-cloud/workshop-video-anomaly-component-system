#!/usr/bin/env python
# -*- coding: utf-8 -*-
import os
import sys
import unittest
import importlib.util


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVE_DIR = os.path.join(ROOT, "serve")
if SERVE_DIR not in sys.path:
    sys.path.insert(0, SERVE_DIR)


def load_serve_operations():
    path = os.path.join(SERVE_DIR, "operations.py")
    spec = importlib.util.spec_from_file_location("serve_operations_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DashboardRedisTests(unittest.TestCase):
    def test_dashboard_redis_pool_uses_password(self):
        serve_ops = load_serve_operations()

        old_pool = serve_ops._redis_pool
        serve_ops._redis_pool = None
        try:
            client = serve_ops._get_redis()
            kwargs = client.connection_pool.connection_kwargs
        finally:
            serve_ops._redis_pool = old_pool

        self.assertEqual(kwargs.get("password"), "ngsk0809")

    def test_latest_frame_prefers_annotated_pose_url(self):
        serve_ops = load_serve_operations()

        class FakeRedis:
            def get(self, key):
                values = {
                    "anomaly:latest:annotated_url": b'"http://example/annotated.jpg"',
                    "anomaly:latest:annotated_ts": b"101.0",
                    "dashboard:latest_frame": b"http://example/raw.jpg",
                    "dashboard:latest_frame_ts": b"101.5",
                }
                return values.get(key)

        old_get_redis = serve_ops._get_redis
        serve_ops._get_redis = lambda: FakeRedis()
        try:
            with serve_ops.app.test_client() as client:
                response = client.get("/api/latest-frame")
        finally:
            serve_ops._get_redis = old_get_redis

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["url"], "http://example/annotated.jpg")

    def test_latest_frame_falls_back_to_raw_when_annotated_is_stale(self):
        serve_ops = load_serve_operations()

        class FakeRedis:
            def get(self, key):
                values = {
                    "anomaly:latest:annotated_url": b'"http://example/old-annotated.jpg"',
                    "anomaly:latest:annotated_ts": b"90.0",
                    "dashboard:latest_frame": b"http://example/raw.jpg",
                    "dashboard:latest_frame_ts": b"101.0",
                }
                return values.get(key)

        old_get_redis = serve_ops._get_redis
        serve_ops._get_redis = lambda: FakeRedis()
        try:
            with serve_ops.app.test_client() as client:
                response = client.get("/api/latest-frame")
        finally:
            serve_ops._get_redis = old_get_redis

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["url"], "http://example/raw.jpg")

    def test_latest_frame_falls_back_to_raw_when_annotated_has_no_timestamp(self):
        serve_ops = load_serve_operations()

        class FakeRedis:
            def get(self, key):
                values = {
                    "anomaly:latest:annotated_url": b'"http://example/annotated-without-ts.jpg"',
                    "dashboard:latest_frame": b"http://example/raw.jpg",
                    "dashboard:latest_frame_ts": b"101.0",
                }
                return values.get(key)

        old_get_redis = serve_ops._get_redis
        serve_ops._get_redis = lambda: FakeRedis()
        try:
            with serve_ops.app.test_client() as client:
                response = client.get("/api/latest-frame")
        finally:
            serve_ops._get_redis = old_get_redis

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["url"], "http://example/raw.jpg")


if __name__ == "__main__":
    unittest.main()
