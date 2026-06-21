#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""RAG 智能安全助手引擎 — 基于风险识别的检索增强生成"""

import os
import json
import re
import urllib.request
import pymysql

MYSQL_HOST = "127.0.0.1"
MYSQL_PORT = 3306
MYSQL_USER = "root"
MYSQL_PASSWORD = "root"
MYSQL_DB = "anomaly_detection"

REDIS_HOST = "10.21.221.12"
REDIS_PORT = 6379
REDIS_PASSWORD = "ngsk0809"
REDIS_DB = 0

_KNOWLEDGE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "rag_knowledge")
LLM_CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "llm.local.json")
DEFAULT_LLM_BASE_URL = "https://api.siliconflow.cn/v1"
DEFAULT_LLM_MODEL = "Qwen/Qwen2.5-7B-Instruct"


# ── 知识库加载 ──────────────────────────────────────

def load_knowledge_base():
    """加载所有 Markdown 知识库文件，返回 [{"title": ..., "content": ...}, ...]"""
    docs = []
    if not os.path.isdir(_KNOWLEDGE_DIR):
        return docs
    for filename in os.listdir(_KNOWLEDGE_DIR):
        if filename.endswith(".md"):
            filepath = os.path.join(_KNOWLEDGE_DIR, filename)
            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read()
            title = filename.replace(".md", "")
            docs.append({"title": title, "content": content, "filename": filename})
    return docs


# ── 风险上下文构建 ───────────────────────────────────

def _get_mysql_conn():
    return pymysql.connect(
        host=MYSQL_HOST, port=MYSQL_PORT,
        user=MYSQL_USER, password=MYSQL_PASSWORD,
        database=MYSQL_DB, charset="utf8mb4",
    )


def build_risk_context():
    """从 MySQL / Redis 构建当前风险上下文"""
    context = {
        "latest_alert": {},
        "sensor_snapshot": {},
        "actions": [],
        "recent_alerts": [],
        "frame_url": "",
    }

    try:
        conn = _get_mysql_conn()
        try:
            with conn.cursor() as c:
                # 最新一条报警
                c.execute(
                    "SELECT anomaly_type, severity, detail, annotated_url, sensor_snapshot, "
                    "actions_json, created_at FROM alert_log ORDER BY id DESC LIMIT 1"
                )
                row = c.fetchone()
                if row:
                    context["latest_alert"] = {
                        "anomaly_type": row[0] or "",
                        "severity": row[1] or "",
                        "detail": row[2] or "",
                        "annotated_url": row[3] or "",
                        "created_at": str(row[6]) if row[6] else "",
                    }
                    # 解析传感器快照
                    if row[4]:
                        try:
                            context["sensor_snapshot"] = json.loads(row[4])
                        except (json.JSONDecodeError, TypeError):
                            pass
                    # 解析 PLC 动作
                    if row[5]:
                        try:
                            context["actions"] = json.loads(row[5])
                        except (json.JSONDecodeError, TypeError):
                            pass

                # 最近 20 条报警
                c.execute(
                    "SELECT anomaly_type, severity, detail, created_at "
                    "FROM alert_log ORDER BY id DESC LIMIT 20"
                )
                context["recent_alerts"] = [
                    {
                        "anomaly_type": r[0] or "",
                        "severity": r[1] or "",
                        "detail": r[2] or "",
                        "created_at": str(r[3]) if r[3] else "",
                    }
                    for r in c.fetchall()
                ]
        finally:
            conn.close()
    except Exception:
        pass

    # 从 Redis 获取最新帧
    try:
        import redis
        r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, password=REDIS_PASSWORD, db=REDIS_DB,
                        socket_connect_timeout=2, socket_timeout=2)

        # 帧地址
        frame = r.get("dashboard:latest_frame")
        if frame:
            context["frame_url"] = frame.decode() if isinstance(frame, bytes) else frame

        # 如果 MySQL 没有传感器快照，尝试从 Redis 读 judge 缓存
        if not context["sensor_snapshot"]:
            sensor_raw = r.get("anomaly:latest:sensor_json")
            if sensor_raw:
                try:
                    context["sensor_snapshot"] = json.loads(
                        sensor_raw.decode() if isinstance(sensor_raw, bytes) else sensor_raw
                    )
                except (json.JSONDecodeError, TypeError):
                    pass
        r.close()
    except Exception:
        pass

    return context


# ── 文档检索 ───────────────────────────────────────

def retrieve_documents(question, context=None, limit=3):
    """关键词检索，返回 Top-N 相关文档 [{"title": ..., "content": ..., "filename": ..., "score": ...}, ...]"""
    if context is None:
        context = {}

    docs = load_knowledge_base()
    if not docs:
        return []

    # 提取检索关键词
    keywords = set()

    # 用户问题分词
    for w in re.findall(r"[\u4e00-\u9fa5a-zA-Z0-9]+", question):
        if len(w) >= 2:
            keywords.add(w)

    # 异常类型
    alert = context.get("latest_alert", {})
    anomaly_type = alert.get("anomaly_type", "")
    severity = alert.get("severity", "")
    detail = alert.get("detail", "")
    if anomaly_type:
        keywords.add(anomaly_type)

    # 传感器字段
    sensor_snapshot = context.get("sensor_snapshot", {})
    sensor_fields = list(sensor_snapshot.keys()) if isinstance(sensor_snapshot, dict) else []

    # PLC 动作地址
    actions = context.get("actions", [])
    action_addrs = [a.get("addr", "") for a in actions] if isinstance(actions, list) else []

    # 评分
    scored = []
    for doc in docs:
        title = doc["title"]
        content = doc["content"]
        score = 0

        # 标题精确匹配异常类型：+8
        if anomaly_type and anomaly_type in title:
            score += 8
        # 正文匹配异常类型：+5
        if anomaly_type and anomaly_type in content:
            score += 5
        # 正文匹配传感器字段：+2/个
        for sf in sensor_fields:
            if sf in content:
                score += 2
        # 正文匹配 PLC 地址：+2/个
        for addr in action_addrs:
            if addr in content:
                score += 2
        # 问题关键词匹配：+1/个
        for kw in keywords:
            if kw in content or kw in title:
                score += 1

        if score > 0:
            scored.append({"title": title, "content": content, "filename": doc["filename"], "score": score})

    scored.sort(key=lambda d: d["score"], reverse=True)
    return scored[:limit]


# ── 回答生成 ───────────────────────────────────────

def _load_llm_config():
    """读取大模型配置，默认使用硅基流动 OpenAI 兼容接口"""
    local_config = {}
    if os.path.exists(LLM_CONFIG_FILE):
        try:
            with open(LLM_CONFIG_FILE, "r", encoding="utf-8-sig") as f:
                local_config = json.load(f)
        except Exception as exc:
            print(f"load llm config failed: {exc}")

    api_key = (
        os.getenv("SILICONFLOW_API_KEY")
        or os.getenv("LLM_API_KEY")
        or local_config.get("api_key", "")
    )
    base_url = (
        os.getenv("LLM_BASE_URL")
        or local_config.get("base_url")
        or DEFAULT_LLM_BASE_URL
    ).rstrip("/")
    model = os.getenv("LLM_MODEL") or local_config.get("model") or DEFAULT_LLM_MODEL
    timeout = os.getenv("LLM_TIMEOUT") or local_config.get("timeout") or "20"
    return {
        "enabled": bool(api_key),
        "api_key": api_key,
        "base_url": base_url,
        "model": model,
        "timeout": float(timeout),
    }


def _compact_context_for_llm(context):
    alert = context.get("latest_alert", {})
    return {
        "latest_alert": alert,
        "sensor_snapshot": context.get("sensor_snapshot", {}),
        "actions": context.get("actions", []),
        "recent_alerts": context.get("recent_alerts", [])[:10],
        "frame_url": context.get("frame_url", ""),
    }


def _build_llm_messages(question, context, docs):
    knowledge = [
        {
            "title": doc.get("title", ""),
            "content": doc.get("content", "")[:1800],
        }
        for doc in docs
    ]
    user_payload = {
        "question": question,
        "risk_context": _compact_context_for_llm(context),
        "retrieved_knowledge": knowledge,
    }
    return [
        {
            "role": "system",
            "content": (
                "你是车间安全风险助手，只能基于风险上下文和检索知识回答。"
                "只输出简体中文，不要输出乱码、重复字符、Markdown 表格、代码块或无关符号。"
                "不要编造未出现的传感器、PLC动作或处置结果。"
                "按以下短段落输出，每段 1 到 3 句："
                "当前异常、原因分析、处置步骤、系统联动、历史参考、引用知识。"
                "处置步骤最多 5 条，语言要适合监控大屏展示。"
            ),
        },
        {
            "role": "user",
            "content": json.dumps(user_payload, ensure_ascii=False),
        },
    ]


def _call_llm_chat(config, messages):
    payload = {
        "model": config["model"],
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 520,
    }
    req = urllib.request.Request(
        config["base_url"] + "/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {config['api_key']}",
            "Content-Type": "application/json; charset=utf-8",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=config["timeout"]) as resp:
        body = resp.read().decode("utf-8")
    result = json.loads(body)
    return result["choices"][0]["message"]["content"].strip()


def _generate_template_answer(question, context, docs):
    """基于上下文和检索文档生成模板回答"""
    alert = context.get("latest_alert", {})
    anomaly_type = alert.get("anomaly_type", "未知")
    severity = alert.get("severity", "未知")
    detail = alert.get("detail", "")
    actions = context.get("actions", [])
    sensor_snapshot = context.get("sensor_snapshot", {})
    recent_alerts = context.get("recent_alerts", [])

    same_type_count = sum(
        1 for a in recent_alerts if a.get("anomaly_type") == anomaly_type
    )

    parts = []
    parts.append(f"当前异常判断：")
    parts.append(f"系统当前识别到【{anomaly_type}】，严重等级为【{severity}】。")
    if detail:
        parts.append(f"详情：{detail}。")

    parts.append("")
    parts.append("原因分析：")
    main_doc = docs[0] if docs else None
    if main_doc:
        parts.append(f"根据当前异常详情和传感器快照，结合知识库《{main_doc['title']}》，该类异常与设备运行状态、传感器数据和现场环境有关。")
    elif sensor_snapshot:
        parts.append("根据当前传感器快照，请关注以下关键数值：")
        for k, v in sensor_snapshot.items():
            if isinstance(v, dict):
                parts.append(f"  - {k}: raw={v.get('raw', v)}, value={v.get('value', v)}")
            else:
                parts.append(f"  - {k}: {v}")

    parts.append("")
    parts.append("建议处置：")
    if main_doc:
        steps = re.findall(r"^\d+\.\s*(.+)$", main_doc["content"], re.MULTILINE)
        if steps:
            for s in steps[:5]:
                parts.append(f"  {s}")
        else:
            parts.append("  请参考知识库《" + main_doc["title"] + "》中的处置流程。")
    else:
        parts.append("  未找到匹配的处置规程，请人工确认现场情况。")
        parts.append("  建议：查看实时画面，确认现场状态，必要时手动触发声光报警。")

    parts.append("")
    parts.append("系统联动：")
    if actions:
        action_desc = []
        for a in actions:
            addr = a.get("addr", "")
            val = a.get("value", 0)
            addr_map = {
                "D2500": "黄色预警灯",
                "D2501": "绿色通行灯",
                "D2502": "红色报警灯",
                "D2503": "蜂鸣器",
                "D2510": "电机联锁",
                "D2520": "紧急报警",
            }
            desc = addr_map.get(addr, addr)
            state = "已触发" if val == 1 else "已关闭"
            action_desc.append(f"{desc}({addr}) {state}")
        parts.append("当前 PLC 动作为：" + "、".join(action_desc) + "。")
    else:
        parts.append("当前无 PLC 动作记录。")

    parts.append("")
    parts.append("历史参考：")
    parts.append(f"最近 20 条报警中，同类异常【{anomaly_type}】出现 {same_type_count} 次。")

    parts.append("")
    parts.append("引用知识：")
    citations = [d["title"] for d in docs]
    if citations:
        parts.append("、".join(citations))
    else:
        parts.append("未找到相关知识库文档，请扩充知识库内容。")

    answer = "\n".join(parts)
    return answer, citations


def generate_answer(question, context, docs):
    """基于上下文和检索文档生成结构化回答"""
    citations = [d["title"] for d in docs]
    config = _load_llm_config()
    if config["enabled"]:
        try:
            messages = _build_llm_messages(question, context, docs)
            answer = _call_llm_chat(config, messages)
            return answer, citations, True
        except Exception as exc:
            print(f"llm generation failed, fallback to template: {exc}")

    answer, citations = _generate_template_answer(question, context, docs)
    return answer, citations, False


# ── 主入口 ─────────────────────────────────────────

def ask_assistant(question):
    """智能助手问答主入口

    返回: {"answer": ..., "citations": [...], "related_alerts": int, "context": {...}}
    """
    if not question or not question.strip():
        return {
            "answer": "请输入你的问题，例如「当前为什么报警？」、「怎么处置？」、「PLC执行了什么动作？」",
            "citations": [],
            "related_alerts": 0,
            "context": {},
        }

    context = build_risk_context()
    docs = retrieve_documents(question, context, limit=3)

    alert = context.get("latest_alert", {})
    if not alert or not alert.get("anomaly_type"):
        return {
            "answer": "当前无法读取完整风险上下文，请检查 MySQL 或 Redis 服务是否正常。如果系统刚开始运行，请等待第一条报警产生后再提问。",
            "citations": [],
            "related_alerts": 0,
            "context": context,
        }

    answer, citations, used_llm = generate_answer(question, context, docs)

    same_type_count = sum(
        1 for a in context.get("recent_alerts", [])
        if a.get("anomaly_type") == alert.get("anomaly_type", "")
    )

    return {
        "answer": answer,
        "citations": citations,
        "related_alerts": same_type_count,
        "context": {
            "anomaly_type": alert.get("anomaly_type"),
            "severity": alert.get("severity"),
            "detail": alert.get("detail"),
            "actions": context.get("actions"),
            "sensor_snapshot": context.get("sensor_snapshot"),
            "frame_url": context.get("frame_url"),
            "knowledge_count": len(load_knowledge_base()),
            "used_llm": used_llm,
            "llm_model": _load_llm_config()["model"],
        },
    }
