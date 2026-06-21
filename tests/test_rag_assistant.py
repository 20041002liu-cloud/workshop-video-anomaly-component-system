#!/usr/bin/env python
# -*- coding: utf-8 -*-
import json
import os
import sys
import unittest


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVE_DIR = os.path.join(ROOT, "serve")
if SERVE_DIR not in sys.path:
    sys.path.insert(0, SERVE_DIR)


class RagAssistantTests(unittest.TestCase):
    def test_loads_knowledge_base(self):
        """知识库加载应返回至少 6 篇文档"""
        from rag_engine import load_knowledge_base
        docs = load_knowledge_base()
        self.assertGreaterEqual(len(docs), 6)

    def test_retrieves_vibration_document(self):
        """设备异常震动检索应返回对应处置规程"""
        from rag_engine import retrieve_documents
        context = {
            "latest_alert": {
                "anomaly_type": "设备异常震动",
                "severity": "高",
                "detail": "设备震动幅值超过阈值"
            },
            "sensor_snapshot": {"noise": 675},
            "actions": [{"addr": "D2500", "value": 1}]
        }
        docs = retrieve_documents("这个异常怎么处理？", context)
        titles = [d["title"] for d in docs]
        self.assertTrue(
            any("设备异常震动处置规程" in t for t in titles),
            "应检索到设备异常震动处置规程，实际检索结果：" + str(titles)
        )

    def test_generates_answer_with_citations(self):
        """ask_assistant 返回结果应包含 answer 和 citations"""
        import rag_engine

        old_build = rag_engine.build_risk_context
        rag_engine.build_risk_context = lambda: {
            "latest_alert": {
                "anomaly_type": "设备异常震动",
                "severity": "高",
                "detail": "设备震动幅值超过阈值",
            },
            "sensor_snapshot": {"noise": {"raw": 675, "value": 675}},
            "actions": [{"addr": "D2500", "value": 1}],
            "recent_alerts": [{"anomaly_type": "设备异常震动", "severity": "高"}],
            "frame_url": "http://example/frame.jpg",
        }
        try:
            result = rag_engine.ask_assistant("当前为什么报警？")
        finally:
            rag_engine.build_risk_context = old_build

        self.assertIn("answer", result)
        self.assertIn("citations", result)
        self.assertIn("related_alerts", result)
        self.assertIn("context", result)

    def test_empty_question_returns_prompt(self):
        """空问题应返回输入提示"""
        from rag_engine import ask_assistant
        result = ask_assistant("")
        self.assertIn("请输入你的问题", result["answer"])

    def test_retrieve_documents_respects_limit(self):
        """检索结果应遵守 limit 参数"""
        from rag_engine import retrieve_documents
        context = {
            "latest_alert": {"anomaly_type": "设备异常震动", "severity": "高", "detail": ""},
            "sensor_snapshot": {},
            "actions": []
        }
        docs = retrieve_documents("测试", context, limit=2)
        self.assertLessEqual(len(docs), 2)

    def test_redis_client_uses_configured_password(self):
        """构建风险上下文时 Redis 连接应携带密码"""
        import rag_engine

        calls = []

        class FakeRedis:
            def __init__(self, **kwargs):
                calls.append(kwargs)

            def get(self, key):
                return None

            def close(self):
                pass

        class FakeRedisModule:
            Redis = FakeRedis

        old_get_mysql_conn = rag_engine._get_mysql_conn
        old_import = __import__

        def fake_import(name, *args, **kwargs):
            if name == "redis":
                return FakeRedisModule
            return old_import(name, *args, **kwargs)

        rag_engine._get_mysql_conn = lambda: (_ for _ in ()).throw(RuntimeError("skip mysql"))
        try:
            import builtins
            old_builtin_import = builtins.__import__
            builtins.__import__ = fake_import
            try:
                rag_engine.build_risk_context()
            finally:
                builtins.__import__ = old_builtin_import
        finally:
            rag_engine._get_mysql_conn = old_get_mysql_conn

        self.assertTrue(calls)
        self.assertEqual(calls[0].get("password"), "ngsk0809")

    def test_dashboard_uses_safe_assistant_answer_rendering(self):
        """前端助手回答不应把服务端 answer 直接注入 innerHTML"""
        from pathlib import Path

        html = Path(os.path.join(SERVE_DIR, "dashboard_template.html")).read_text(encoding="utf-8")
        self.assertIn("renderAssistantAnswer", html)
        self.assertNotIn("$('astAnswer').innerHTML=d.answer", html)

    def test_llm_config_defaults_to_siliconflow(self):
        """大模型配置应默认使用硅基流动 OpenAI 兼容接口"""
        import rag_engine
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            old_file = rag_engine.LLM_CONFIG_FILE
            old_env = {k: os.environ.get(k) for k in ("SILICONFLOW_API_KEY", "LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL")}
            rag_engine.LLM_CONFIG_FILE = os.path.join(td, "missing-llm.local.json")
            for key in old_env:
                os.environ.pop(key, None)
            try:
                config = rag_engine._load_llm_config()
            finally:
                rag_engine.LLM_CONFIG_FILE = old_file
                for key, value in old_env.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value

        self.assertEqual(config["base_url"], "https://api.siliconflow.cn/v1")
        self.assertEqual(config["model"], "Qwen/Qwen2.5-7B-Instruct")
        self.assertFalse(config["enabled"])

    def test_llm_config_can_load_local_file(self):
        """大模型配置支持从 llm.local.json 读取"""
        import rag_engine
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "llm.local.json"
            cfg.write_text(
                json.dumps({
                    "api_key": "local-key",
                    "base_url": "https://example.com/v1",
                    "model": "local-model",
                    "timeout": 33,
                }, ensure_ascii=False),
                encoding="utf-8",
            )

            old_file = rag_engine.LLM_CONFIG_FILE
            old_env = {k: os.environ.get(k) for k in ("SILICONFLOW_API_KEY", "LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL")}
            rag_engine.LLM_CONFIG_FILE = str(cfg)
            for key in old_env:
                os.environ.pop(key, None)
            try:
                config = rag_engine._load_llm_config()
            finally:
                rag_engine.LLM_CONFIG_FILE = old_file
                for key, value in old_env.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value

        self.assertTrue(config["enabled"])
        self.assertEqual(config["api_key"], "local-key")
        self.assertEqual(config["base_url"], "https://example.com/v1")
        self.assertEqual(config["model"], "local-model")
        self.assertEqual(config["timeout"], 33)

    def test_llm_config_can_load_utf8_bom_file(self):
        """本地大模型配置兼容 PowerShell 写出的 UTF-8 BOM 文件"""
        import rag_engine
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "llm.local.json"
            cfg.write_text(
                json.dumps({
                    "api_key": "bom-key",
                    "base_url": "https://example.com/v1",
                    "model": "bom-model",
                    "timeout": 44,
                }, ensure_ascii=False),
                encoding="utf-8-sig",
            )

            old_file = rag_engine.LLM_CONFIG_FILE
            old_env = {k: os.environ.get(k) for k in ("SILICONFLOW_API_KEY", "LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "LLM_TIMEOUT")}
            rag_engine.LLM_CONFIG_FILE = str(cfg)
            for key in old_env:
                os.environ.pop(key, None)
            try:
                config = rag_engine._load_llm_config()
            finally:
                rag_engine.LLM_CONFIG_FILE = old_file
                for key, value in old_env.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value

        self.assertTrue(config["enabled"])
        self.assertEqual(config["api_key"], "bom-key")
        self.assertEqual(config["model"], "bom-model")
        self.assertEqual(config["timeout"], 44)

    def test_generate_answer_uses_llm_when_configured(self):
        """配置 API key 后应调用大模型生成回答"""
        import rag_engine

        calls = []

        def fake_chat(config, messages):
            calls.append((config, messages))
            return "LLM 生成的风险处置建议"

        context = {
            "latest_alert": {"anomaly_type": "设备异常震动", "severity": "高", "detail": "震动超阈值"},
            "sensor_snapshot": {"noise": {"raw": 675}},
            "actions": [{"addr": "D2500", "value": 1}],
            "recent_alerts": [{"anomaly_type": "设备异常震动"}],
        }
        docs = [{"title": "设备异常震动处置规程", "content": "处置步骤\n1. 检查设备固定结构。"}]

        old_chat = rag_engine._call_llm_chat
        old_env = os.environ.get("SILICONFLOW_API_KEY")
        rag_engine._call_llm_chat = fake_chat
        os.environ["SILICONFLOW_API_KEY"] = "test-key"
        try:
            answer, citations, used_llm = rag_engine.generate_answer("怎么处理？", context, docs)
        finally:
            rag_engine._call_llm_chat = old_chat
            if old_env is None:
                os.environ.pop("SILICONFLOW_API_KEY", None)
            else:
                os.environ["SILICONFLOW_API_KEY"] = old_env

        self.assertTrue(used_llm)
        self.assertEqual(answer, "LLM 生成的风险处置建议")
        self.assertEqual(citations, ["设备异常震动处置规程"])
        self.assertEqual(calls[0][0]["base_url"], "https://api.siliconflow.cn/v1")
        self.assertIn("设备异常震动", json.dumps(calls[0][1], ensure_ascii=False))

    def test_llm_messages_require_clean_plain_chinese(self):
        """大模型提示词应约束为干净中文，避免大屏出现乱码和冗余符号"""
        import rag_engine

        context = {
            "latest_alert": {"anomaly_type": "无人值守", "severity": "低", "detail": "无人>60s"},
            "sensor_snapshot": {"temperature": {"value": 30.5, "unit": "°C"}},
            "actions": [{"addr": "D2501", "value": 1}],
            "recent_alerts": [{"anomaly_type": "无人值守"}],
        }
        docs = [{"title": "无人值守异常说明", "content": "1. 查看实时画面。\n2. 通知值班人员。"}]

        messages = rag_engine._build_llm_messages("怎么处理？", context, docs)
        prompt_text = json.dumps(messages, ensure_ascii=False)

        self.assertIn("只输出简体中文", prompt_text)
        self.assertIn("不要输出乱码", prompt_text)
        self.assertIn("当前异常", prompt_text)
        self.assertIn("处置步骤", prompt_text)

    def test_generate_answer_falls_back_when_llm_fails(self):
        """大模型接口异常时应回退模板回答"""
        import rag_engine

        def failing_chat(config, messages):
            raise RuntimeError("api failed")

        context = {
            "latest_alert": {"anomaly_type": "设备异常震动", "severity": "高", "detail": "震动超阈值"},
            "sensor_snapshot": {},
            "actions": [],
            "recent_alerts": [],
        }
        docs = [{"title": "设备异常震动处置规程", "content": "1. 检查设备固定结构。"}]

        old_chat = rag_engine._call_llm_chat
        old_env = os.environ.get("SILICONFLOW_API_KEY")
        rag_engine._call_llm_chat = failing_chat
        os.environ["SILICONFLOW_API_KEY"] = "test-key"
        try:
            answer, citations, used_llm = rag_engine.generate_answer("怎么处理？", context, docs)
        finally:
            rag_engine._call_llm_chat = old_chat
            if old_env is None:
                os.environ.pop("SILICONFLOW_API_KEY", None)
            else:
                os.environ["SILICONFLOW_API_KEY"] = old_env

        self.assertFalse(used_llm)
        self.assertIn("当前异常判断", answer)
        self.assertEqual(citations, ["设备异常震动处置规程"])


if __name__ == "__main__":
    unittest.main()
