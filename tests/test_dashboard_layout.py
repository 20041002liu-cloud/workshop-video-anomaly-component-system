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
    spec = importlib.util.spec_from_file_location("serve_operations_layout_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class DashboardLayoutTests(unittest.TestCase):
    def test_dashboard_uses_tactical_glass_cockpit_style(self):
        serve_ops = load_serve_operations()

        self.assertIn("TACTICAL_GLASS_COCKPIT", serve_ops.HTML)
        self.assertIn("tactical-stage", serve_ops.HTML)
        self.assertIn("riskStrip", serve_ops.HTML)
        self.assertIn("neon-grid", serve_ops.HTML)
        self.assertIn("/api/overview", serve_ops.HTML)

    def test_dashboard_prioritizes_video_and_trend_space(self):
        serve_ops = load_serve_operations()

        self.assertIn("当前风险摘要", serve_ops.HTML)
        self.assertIn("grid-template-rows:56px minmax(0,1fr) 178px", serve_ops.HTML)
        self.assertIn(".bottom .glass{display:grid;grid-template-rows:26px minmax(0,1fr)}", serve_ops.HTML)
        self.assertIn("aspect-ratio:16 / 9", serve_ops.HTML)
        self.assertNotIn("stageHud", serve_ops.HTML)

    def test_dashboard_uses_project_title(self):
        serve_ops = load_serve_operations()

        self.assertIn("车间视频监测异常行为分析系统", serve_ops.HTML)
        self.assertNotIn("课堂安全态势监控大屏", serve_ops.HTML)

    def test_overview_endpoint_is_registered(self):
        serve_ops = load_serve_operations()

        rules = {rule.rule for rule in serve_ops.app.url_map.iter_rules()}
        self.assertIn("/api/overview", rules)

    def test_video_frame_refreshes_twice_per_second(self):
        serve_ops = load_serve_operations()

        self.assertIn("setInterval(refreshFrame,500)", serve_ops.HTML)


if __name__ == "__main__":
    unittest.main()
