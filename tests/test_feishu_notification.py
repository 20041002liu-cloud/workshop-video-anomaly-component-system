#!/usr/bin/env python
# -*- coding: utf-8 -*-
import json
import os
import sys
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_DIR = os.path.join(ROOT, "log")
if LOG_DIR not in sys.path:
    sys.path.insert(0, LOG_DIR)


class FeishuNotificationTests(unittest.TestCase):
    def setUp(self):
        import operations as log_ops

        log_ops._feishu_last_sent = {}
        log_ops._feishu_token_cache = {"token": "", "expires_at": 0}

    def test_builds_alarm_message_with_core_fields(self):
        import operations as log_ops

        text = log_ops._build_feishu_message({
            "anomaly_type": "入侵危险区",
            "severity": "高",
            "detail": "安全光栅被触发",
            "annotated_url": "http://example/frame.jpg",
        }, alert_id=16)

        self.assertIn("车间视频监测异常行为分析系统", text)
        self.assertIn("入侵危险区", text)
        self.assertIn("高", text)
        self.assertIn("安全光栅被触发", text)
        self.assertIn("http://example/frame.jpg", text)
        self.assertIn("16", text)

    def test_skips_low_severity_and_cools_down_duplicate_alarm(self):
        import operations as log_ops

        config = {
            "enabled": True,
            "app_id": "cli_test",
            "app_secret": "secret",
            "chat_id": "oc_test",
            "min_severity": "中",
            "cooldown_seconds": 60,
        }
        low = {"anomaly_type": "无人值守", "severity": "低"}
        high = {"anomaly_type": "入侵危险区", "severity": "高"}

        self.assertFalse(log_ops._should_notify_feishu(low, config, now=1000))
        self.assertTrue(log_ops._should_notify_feishu(high, config, now=1000))
        self.assertFalse(log_ops._should_notify_feishu(high, config, now=1030))
        self.assertTrue(log_ops._should_notify_feishu(high, config, now=1061))

    def test_sends_text_message_to_chat_id(self):
        import operations as log_ops

        calls = []

        def fake_post(url, payload, token=None):
            calls.append((url, payload, token))
            if "tenant_access_token" in url:
                return {"code": 0, "tenant_access_token": "tenant-token", "expire": 7200}
            return {"code": 0}

        old_post = log_ops._feishu_post
        log_ops._feishu_post = fake_post
        try:
            result = log_ops._send_feishu_message({
                "app_id": "cli_test",
                "app_secret": "secret",
                "chat_id": "oc_test",
            }, "报警内容")
        finally:
            log_ops._feishu_post = old_post

        self.assertTrue(result["sent"])
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][2], "tenant-token")
        self.assertEqual(calls[1][1]["receive_id"], "oc_test")
        self.assertEqual(calls[1][1]["msg_type"], "text")
        self.assertEqual(json.loads(calls[1][1]["content"])["text"], "报警内容")

    def test_sends_post_message_with_uploaded_image(self):
        import operations as log_ops

        calls = []

        def fake_post(url, payload, token=None):
            calls.append(("json", url, payload, token))
            if "tenant_access_token" in url:
                return {"code": 0, "tenant_access_token": "tenant-token", "expire": 7200}
            return {"code": 0}

        def fake_multipart(url, fields, files, token=None):
            calls.append(("multipart", url, fields, files, token))
            return {"code": 0, "data": {"image_key": "img_test"}}

        old_post = log_ops._feishu_post
        old_multipart = log_ops._feishu_post_multipart
        log_ops._feishu_post = fake_post
        log_ops._feishu_post_multipart = fake_multipart
        try:
            result = log_ops._send_feishu_alarm({
                "app_id": "cli_test",
                "app_secret": "secret",
                "chat_id": "oc_test",
            }, {
                "anomaly_type": "设备异常震动",
                "severity": "高",
                "detail": "设备震动幅值超过阈值",
                "image_bytes": b"fake-jpg",
                "image_filename": "frame.jpg",
            }, alert_id=17)
        finally:
            log_ops._feishu_post = old_post
            log_ops._feishu_post_multipart = old_multipart

        self.assertTrue(result["sent"])
        self.assertEqual(calls[1][0], "multipart")
        message_call = calls[2]
        self.assertEqual(message_call[2]["msg_type"], "post")
        content = json.loads(message_call[2]["content"])
        self.assertEqual(content["zh_cn"]["title"], "车间异常报警")
        flat_tags = [item for row in content["zh_cn"]["content"] for item in row]
        self.assertIn({"tag": "img", "image_key": "img_test"}, flat_tags)


if __name__ == "__main__":
    unittest.main()
