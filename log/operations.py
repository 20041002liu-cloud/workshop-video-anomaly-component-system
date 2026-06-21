#!/usr/bin/env python
# -*- coding: utf-8 -*-
import json
import os
import time
import urllib.request
import uuid

import pymysql

MYSQL_HOST = "127.0.0.1"
MYSQL_PORT = 3306
MYSQL_USER = "root"
MYSQL_PASSWORD = "root"
MYSQL_DB = "anomaly_detection"

_inited = False
_feishu_last_sent = {}
_feishu_token_cache = {"token": "", "expires_at": 0}

FEISHU_CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "feishu.local.json")
FEISHU_TOKEN_URL = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal"
FEISHU_MESSAGE_URL = "https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=chat_id"
FEISHU_IMAGE_URL = "https://open.feishu.cn/open-apis/im/v1/images"
SEVERITY_RANK = {"-": 0, "低": 1, "中": 2, "高": 3, "极高": 4}


def _ensure_table():
    global _inited
    if _inited:
        return
    conn = pymysql.connect(host=MYSQL_HOST, port=MYSQL_PORT, user=MYSQL_USER, password=MYSQL_PASSWORD, charset="utf8mb4")
    try:
        with conn.cursor() as c:
            c.execute("CREATE DATABASE IF NOT EXISTS anomaly_detection")
            c.execute("USE anomaly_detection")
            c.execute("""
                CREATE TABLE IF NOT EXISTS alert_log (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    anomaly_type VARCHAR(50) NOT NULL,
                    severity VARCHAR(10) NOT NULL,
                    detail TEXT,
                    annotated_url VARCHAR(500),
                    sensor_snapshot TEXT,
                    actions_json TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
        conn.commit()
    finally:
        conn.close()
    _inited = True


def _load_feishu_config():
    config = {}
    if os.path.exists(FEISHU_CONFIG_FILE):
        try:
            with open(FEISHU_CONFIG_FILE, "r", encoding="utf-8") as f:
                config.update(json.load(f))
        except Exception as exc:
            print(f"load feishu config failed: {exc}")

    app_id = os.getenv("FEISHU_APP_ID") or config.get("app_id", "")
    app_secret = os.getenv("FEISHU_APP_SECRET") or config.get("app_secret", "")
    chat_id = os.getenv("FEISHU_CHAT_ID") or config.get("chat_id", "")
    min_severity = os.getenv("FEISHU_NOTIFY_MIN_SEVERITY") or config.get("min_severity", "中")
    cooldown = os.getenv("FEISHU_NOTIFY_COOLDOWN_SECONDS") or config.get("cooldown_seconds", 60)
    enabled_value = os.getenv("FEISHU_ENABLED", str(config.get("enabled", "true"))).lower()

    return {
        "enabled": enabled_value not in ("0", "false", "no", "off"),
        "app_id": app_id,
        "app_secret": app_secret,
        "chat_id": chat_id,
        "min_severity": min_severity,
        "cooldown_seconds": int(cooldown),
    }


def _severity_rank(severity):
    return SEVERITY_RANK.get(str(severity), 0)


def _should_notify_feishu(data, config, now=None):
    if not config.get("enabled"):
        return False
    if not (config.get("app_id") and config.get("app_secret") and config.get("chat_id")):
        return False

    anomaly_type = data.get("anomaly_type", "")
    severity = data.get("severity", "-")
    if anomaly_type == "正常" or severity == "-":
        return False
    if _severity_rank(severity) < _severity_rank(config.get("min_severity", "中")):
        return False

    now = time.time() if now is None else float(now)
    cooldown = float(config.get("cooldown_seconds", 60))
    key = f"{anomaly_type}:{severity}"
    last_ts = _feishu_last_sent.get(key, 0)
    if now - last_ts < cooldown:
        return False
    _feishu_last_sent[key] = now
    return True


def _build_feishu_message(data, alert_id=None):
    anomaly_type = data.get("anomaly_type", "未知异常")
    severity = data.get("severity", "未知")
    detail = data.get("detail", "")
    annotated_url = data.get("annotated_url", "")
    ts = time.strftime("%Y-%m-%d %H:%M:%S")

    lines = [
        "【车间视频监测异常行为分析系统】",
        f"异常类型：{anomaly_type}",
        f"严重等级：{severity}",
        f"详情：{detail or '-'}",
        f"时间：{ts}",
    ]
    if alert_id is not None:
        lines.append(f"日志编号：{alert_id}")
    if annotated_url:
        lines.append(f"监控画面：{annotated_url}")
    return "\n".join(lines)


def _feishu_post(url, payload, token=None):
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=8) as resp:
        body = resp.read().decode("utf-8")
    return json.loads(body) if body else {}


def _feishu_post_multipart(url, fields, files, token=None):
    boundary = "----codex-feishu-" + uuid.uuid4().hex
    chunks = []

    for name, value in fields.items():
        chunks.extend([
            f"--{boundary}\r\n".encode("utf-8"),
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"),
            str(value).encode("utf-8"),
            b"\r\n",
        ])

    for name, file_info in files.items():
        filename, content, content_type = file_info
        chunks.extend([
            f"--{boundary}\r\n".encode("utf-8"),
            f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'.encode("utf-8"),
            f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"),
            content,
            b"\r\n",
        ])

    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    body = b"".join(chunks)
    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    if token:
        headers["Authorization"] = f"Bearer {token}"

    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=10) as resp:
        resp_body = resp.read().decode("utf-8")
    return json.loads(resp_body) if resp_body else {}


def _get_feishu_tenant_token(config):
    now = time.time()
    if _feishu_token_cache["token"] and now < _feishu_token_cache["expires_at"]:
        return _feishu_token_cache["token"]

    result = _feishu_post(FEISHU_TOKEN_URL, {
        "app_id": config["app_id"],
        "app_secret": config["app_secret"],
    })
    if result.get("code") != 0:
        raise RuntimeError(result.get("msg") or "get tenant_access_token failed")

    token = result.get("tenant_access_token")
    if not token:
        raise RuntimeError("tenant_access_token missing")

    expire = int(result.get("expire", 7200))
    _feishu_token_cache["token"] = token
    _feishu_token_cache["expires_at"] = now + max(expire - 60, 60)
    return token


def _send_feishu_message(config, text):
    token = _get_feishu_tenant_token(config)
    result = _feishu_post(FEISHU_MESSAGE_URL, {
        "receive_id": config["chat_id"],
        "msg_type": "text",
        "content": json.dumps({"text": text}, ensure_ascii=False),
    }, token=token)
    if result.get("code") != 0:
        raise RuntimeError(result.get("msg") or "send feishu message failed")
    return {"sent": True}


def _guess_image_content_type(filename):
    lower = filename.lower()
    if lower.endswith(".png"):
        return "image/png"
    if lower.endswith(".webp"):
        return "image/webp"
    return "image/jpeg"


def _download_image(url):
    with urllib.request.urlopen(url, timeout=8) as resp:
        content = resp.read()
    filename = url.split("?")[0].rstrip("/").split("/")[-1] or "frame.jpg"
    return content, filename


def _upload_feishu_image(config, image_bytes, filename):
    token = _get_feishu_tenant_token(config)
    result = _feishu_post_multipart(
        FEISHU_IMAGE_URL,
        fields={"image_type": "message"},
        files={"image": (filename, image_bytes, _guess_image_content_type(filename))},
        token=token,
    )
    if result.get("code") != 0:
        raise RuntimeError(result.get("msg") or "upload feishu image failed")

    image_key = (result.get("data") or {}).get("image_key")
    if not image_key:
        raise RuntimeError("image_key missing")
    return image_key


def _build_feishu_post_content(text, image_key=None):
    rows = [[{"tag": "text", "text": text}]]
    if image_key:
        rows.append([{"tag": "img", "image_key": image_key}])
    return {
        "zh_cn": {
            "title": "车间异常报警",
            "content": rows,
        }
    }


def _send_feishu_alarm(config, data, alert_id=None):
    text = _build_feishu_message(data, alert_id=alert_id)
    image_key = None

    image_bytes = data.get("image_bytes")
    image_filename = data.get("image_filename") or "frame.jpg"
    image_url = data.get("annotated_url") or data.get("frame_url")
    if image_bytes:
        image_key = _upload_feishu_image(config, image_bytes, image_filename)
    elif image_url:
        image_bytes, image_filename = _download_image(image_url)
        image_key = _upload_feishu_image(config, image_bytes, image_filename)

    if not image_key:
        return _send_feishu_message(config, text)

    token = _get_feishu_tenant_token(config)
    result = _feishu_post(FEISHU_MESSAGE_URL, {
        "receive_id": config["chat_id"],
        "msg_type": "post",
        "content": json.dumps(_build_feishu_post_content(text, image_key), ensure_ascii=False),
    }, token=token)
    if result.get("code") != 0:
        raise RuntimeError(result.get("msg") or "send feishu post message failed")
    return {"sent": True}


def _notify_feishu(data, alert_id=None):
    config = _load_feishu_config()
    if not _should_notify_feishu(data, config):
        return {"feishu_sent": False, "feishu_error": ""}

    try:
        _send_feishu_alarm(config, data, alert_id=alert_id)
        return {"feishu_sent": True, "feishu_error": ""}
    except Exception as exc:
        print(f"send feishu message failed: {exc}")
        return {"feishu_sent": False, "feishu_error": str(exc)}


def logger(data):
    """
    logger接口: 报警事件MySQL入库+声音提示

    data字典数据:
        anomaly_type: str     异常类型
        severity: str         严重度
        detail: str           详情描述
        annotated_url: str    标注图URL(可选)
        sensor_snapshot: str  传感器快照JSON(可选)
        actions_json: str     执行动作JSON(可选)

    返回:
        alert_id: int      报警记录ID
        alert_sent: bool   是否触发通知
    """
    _ensure_table()

    anomaly_type = data.get("anomaly_type", "未知")
    severity = data.get("severity", "低")
    detail = data.get("detail", "")
    annotated_url = data.get("annotated_url", "")
    sensor_snapshot = data.get("sensor_snapshot", "")
    actions_json = data.get("actions_json") or data.get("actions", "")

    conn = pymysql.connect(
        host=MYSQL_HOST, port=MYSQL_PORT,
        user=MYSQL_USER, password=MYSQL_PASSWORD,
        database=MYSQL_DB, charset="utf8mb4", autocommit=True,
    )
    try:
        with conn.cursor() as c:
            sql = (
                "INSERT INTO alert_log (anomaly_type, severity, detail, annotated_url, sensor_snapshot, actions_json) "
                "VALUES (%s, %s, %s, %s, %s, %s)"
            )
            c.execute(sql, (anomaly_type, severity, detail, annotated_url, sensor_snapshot, actions_json))
            alert_id = c.lastrowid
    finally:
        conn.close()

    try:
        import winsound
        if severity in ("极高", "高"):
            winsound.Beep(1000, 500)
    except ImportError:
        pass

    feishu_result = _notify_feishu({
        "anomaly_type": anomaly_type,
        "severity": severity,
        "detail": detail,
        "annotated_url": annotated_url,
    }, alert_id=alert_id)

    return {
        "msg": "success",
        "data": {
            "alert_id": alert_id,
            "alert_sent": True,
            "actions": actions_json,
            **feishu_result,
        }
    }
