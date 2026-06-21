#!/usr/bin/env python
# -*- coding: utf-8 -*-
import os
import json
import threading
import pymysql
import redis
from flask import Flask, render_template_string, request

MYSQL_HOST = "127.0.0.1"
MYSQL_PORT = 3306
MYSQL_USER = "root"
MYSQL_PASSWORD = "root"

REDIS_HOST = "10.21.221.12"
REDIS_PORT = 6379
REDIS_PASSWORD = "ngsk0809"
REDIS_DB = 0

_redis_pool = None


def _get_redis():
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = redis.ConnectionPool(host=REDIS_HOST, port=REDIS_PORT, password=REDIS_PASSWORD, db=REDIS_DB, max_connections=10)
    return redis.Redis(connection_pool=_redis_pool)

_static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
app = Flask(__name__, static_folder=_static_dir, static_url_path="/static")
_started = False


def _load_dashboard_html():
    template_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dashboard_template.html")
    try:
        with open(template_path, "r", encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""

HTML = r"""<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>车间视频监测异常行为分析系统</title>
<script src="/static/echarts.min.js"></script>
<style>
:root{--bg:#07111d;--panel:#0d1d2f;--panel2:#102842;--line:#1d4f77;--text:#e7f5ff;--muted:#82a7bf;--cyan:#22d3ee;--green:#65d46e;--amber:#f7b731;--red:#ff5a67;--blue:#60a5fa}
*{box-sizing:border-box}body{margin:0;height:100vh;overflow:hidden;color:var(--text);font-family:"Microsoft YaHei","Segoe UI",sans-serif;background:radial-gradient(circle at 20% 10%,#12375b 0,#07111d 38%,#030914 100%)}
.shell{height:100vh;padding:14px;display:grid;grid-template-rows:64px 112px minmax(0,1fr);gap:12px}
.top{display:flex;align-items:center;justify-content:space-between;padding:12px 18px;border:1px solid rgba(34,211,238,.28);border-radius:18px;background:linear-gradient(120deg,rgba(13,35,58,.92),rgba(6,18,32,.72));box-shadow:0 18px 50px rgba(0,0,0,.25)}
.brand h1{font-size:24px;letter-spacing:3px;margin:0}.brand p{margin:4px 0 0;color:var(--muted);font-size:12px}.clock{font-size:18px;color:var(--cyan);font-weight:700}.badge{padding:6px 12px;border-radius:999px;background:rgba(101,212,110,.12);border:1px solid rgba(101,212,110,.35);color:var(--green)}
.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:12px}.kpi{position:relative;overflow:hidden;padding:14px;border:1px solid rgba(96,165,250,.22);border-radius:18px;background:linear-gradient(160deg,rgba(16,40,66,.9),rgba(7,17,29,.86))}.kpi:after{content:"";position:absolute;right:-28px;top:-28px;width:86px;height:86px;border-radius:50%;background:rgba(34,211,238,.08)}.kpi b{display:block;font-size:24px;margin-top:8px}.kpi span{font-size:12px;color:var(--muted)}.kpi small{color:var(--cyan)}
.grid{min-height:0;display:grid;grid-template-columns:1.25fr .82fr .9fr;grid-template-rows:1fr 260px;gap:12px}.card{min-height:0;padding:14px;border:1px solid rgba(34,211,238,.2);border-radius:18px;background:rgba(8,24,41,.86);box-shadow:inset 0 1px 0 rgba(255,255,255,.04)}.card h3{display:flex;justify-content:space-between;align-items:center;margin:0 0 10px;font-size:14px;color:#8ee7ff;letter-spacing:1px}.card h3 em{font-style:normal;color:var(--muted);font-size:11px}
.video{grid-row:1/3;display:flex;flex-direction:column}.videoBox{position:relative;width:100%;aspect-ratio:16/9;max-height:100%;border-radius:16px;overflow:hidden;background:#081625;border:1px solid rgba(96,165,250,.25)}#v{width:100%;height:100%;object-fit:contain;display:block;background:#081625}.empty{position:absolute;inset:0;display:grid;place-items:center;color:#7894a8;font-size:24px}.scan{position:absolute;inset:0;background:linear-gradient(to bottom,transparent,rgba(34,211,238,.14),transparent);height:18%;animation:scan 3.6s linear infinite}@keyframes scan{from{transform:translateY(-120%)}to{transform:translateY(620%)}}
.riskBox{display:grid;grid-template-columns:190px 1fr;gap:12px}.chart{width:100%;height:100%}#riskGauge{height:200px}.riskList{display:grid;gap:8px}.riskItem{padding:10px;border-radius:12px;background:rgba(16,40,66,.72);display:flex;justify-content:space-between}.riskItem strong{font-size:18px}.ok{color:var(--green)}.warn{color:var(--amber)}.danger{color:var(--red)}
.events{overflow:hidden}.eventList{height:calc(100% - 28px);overflow:auto;padding-right:4px}.event{margin-bottom:8px;padding:10px;border-radius:12px;background:rgba(16,40,66,.7);border-left:4px solid var(--blue)}.event.high{border-color:var(--red);background:rgba(255,90,103,.1)}.event.mid{border-color:var(--amber)}.event time{display:block;color:var(--muted);font-size:11px}.event b{font-size:13px}.event p{margin:4px 0 0;color:#c6d8e6;font-size:12px}
.trends{grid-column:2/4}.split{display:grid;grid-template-columns:1.35fr .65fr;gap:12px;height:100%}#seriesChart,#distChart{height:214px}.deviceGrid{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.dev{padding:10px;border-radius:12px;background:rgba(16,40,66,.72);border:1px solid rgba(96,165,250,.12)}.dev span{display:block;color:var(--muted);font-size:11px}.dev b{display:block;margin-top:4px;font-size:15px}
@media(max-width:1200px){body{overflow:auto}.shell{height:auto}.kpis{grid-template-columns:repeat(2,1fr)}.grid{grid-template-columns:1fr;grid-template-rows:auto}.video{grid-row:auto;height:520px}.trends{grid-column:auto}.split{grid-template-columns:1fr}}
</style>
</head>
<body>
<div class="shell">
  <header class="top">
    <div class="brand"><h1>车间视频监测异常行为分析系统</h1><p>视频采集 · 行为识别 · 异常判定 · 报警可视化</p></div>
    <div><span class="badge" id="runState">系统运行中</span> <span class="clock" id="clock">--:--:--</span></div>
  </header>
  <section class="kpis">
    <div class="kpi"><span>风险指数</span><b id="riskScore">--</b><small id="riskLevel">评估中</small></div>
    <div class="kpi"><span>今日报警</span><b id="todayAlerts">--</b><small>MySQL 事件</small></div>
    <div class="kpi"><span>当前人数</span><b id="personCount">--</b><small>姿态识别</small></div>
    <div class="kpi"><span>运动幅值</span><b id="motionLevel">--</b><small>光流检测</small></div>
    <div class="kpi"><span>环境温度</span><b id="temperature">--</b><small>PLC 传感</small></div>
    <div class="kpi"><span>设备健康指数</span><b id="healthScore">--</b><small>综合评估</small></div>
  </section>
  <main class="grid">
    <section class="card video"><h3>实时监控画面 <em>0.5s 自动刷新</em></h3><div class="videoBox"><img id="v" src=""><div class="empty" id="empty">等待画面...</div><div class="scan"></div></div></section>
    <section class="card"><h3>风险态势 <em>Rule Engine</em></h3><div class="riskBox"><div id="riskGauge"></div><div class="riskList"><div class="riskItem"><span>最新异常</span><strong id="latestType">--</strong></div><div class="riskItem"><span>严重等级</span><strong id="latestSeverity">--</strong></div><div class="riskItem"><span>传感器在线</span><strong id="sensorCount">--</strong></div><div class="riskItem"><span>最近更新时间</span><strong id="lastTs">--</strong></div></div></div></section>
    <section class="card events"><h3>异常事件流 <em>最近20条</em></h3><div class="eventList" id="al">加载中...</div></section>
    <section class="card trends"><h3>传感器趋势与事件分布 <em>温湿度 / 噪声 / 烟感</em></h3><div class="split"><div id="seriesChart"></div><div id="distChart"></div></div></section>
    <section class="card"><h3>PLC 执行器状态 <em>响应动作</em></h3><div class="deviceGrid"><div class="dev"><span>黄灯</span><b id="sy">待命</b></div><div class="dev"><span>绿灯</span><b id="sg">待命</b></div><div class="dev"><span>红灯</span><b id="sr">待命</b></div><div class="dev"><span>蜂鸣器</span><b id="sbz">待命</b></div><div class="dev"><span>电机</span><b id="sm">待命</b></div><div class="dev"><span>水泵</span><b id="sp">待命</b></div></div></section>
  </main>
</div>
<script>
const $=id=>document.getElementById(id), riskGauge=echarts.init($('riskGauge')), seriesChart=echarts.init($('seriesChart')), distChart=echarts.init($('distChart'));
function tick(){ $('clock').textContent=new Date().toLocaleString('zh-CN',{hour12:false}); } setInterval(tick,1000); tick();
function colorByRisk(v){return v>=80?'#ff5a67':v>=55?'#f7b731':'#65d46e'}
function renderGauge(v){riskGauge.setOption({series:[{type:'gauge',startAngle:210,endAngle:-30,min:0,max:100,splitNumber:4,axisLine:{lineStyle:{width:12,color:[[.55,'#65d46e'],[.8,'#f7b731'],[1,'#ff5a67']]}},pointer:{width:4},axisLabel:{color:'#82a7bf',fontSize:10},splitLine:{lineStyle:{color:'#4b6b85'}},axisTick:{show:false},detail:{valueAnimation:true,formatter:'{value}',fontSize:28,color:colorByRisk(v)},data:[{value:v}]}]})}
function renderSeries(d){seriesChart.setOption({tooltip:{trigger:'axis'},legend:{top:0,textStyle:{color:'#9bb9ca'},data:['噪声(dB)','温度(°C)','湿度(%RH)','烟感(ppm)']},grid:{left:42,right:16,top:34,bottom:24},xAxis:{type:'category',data:d.times,axisLabel:{color:'#82a7bf',fontSize:9}},yAxis:{type:'value',axisLabel:{color:'#82a7bf'},splitLine:{lineStyle:{color:'rgba(130,167,191,.16)'}}},series:[{name:'噪声(dB)',type:'line',smooth:true,symbol:'none',data:d.noise,lineStyle:{color:'#60a5fa'}},{name:'温度(°C)',type:'line',smooth:true,symbol:'none',data:d.temp,lineStyle:{color:'#ff5a67'}},{name:'湿度(%RH)',type:'line',smooth:true,symbol:'none',data:d.humidity,lineStyle:{color:'#65d46e'}},{name:'烟感(ppm)',type:'line',smooth:true,symbol:'none',data:d.smoke,lineStyle:{color:'#f7b731'}}]})}
function renderDist(alerts){const m={};alerts.forEach(a=>m[a.anomaly_type]=(m[a.anomaly_type]||0)+1);const data=Object.keys(m).map(k=>({name:k,value:m[k]}));distChart.setOption({tooltip:{trigger:'item'},legend:{bottom:0,textStyle:{color:'#9bb9ca'}},series:[{type:'pie',radius:['45%','72%'],center:['50%','43%'],avoidLabelOverlap:true,label:{color:'#d9edf8'},data:data.length?data:[{name:'暂无事件',value:1}]}]})}
function renderEvents(alerts){const sevCls={'极高':'high','高':'high','中':'mid','低':''};$('al').innerHTML=alerts.length?alerts.map(a=>`<div class="event ${sevCls[a.severity]||''}"><time>${a.created_at}</time><b>${a.anomaly_type} · ${a.severity}</b><p>${a.detail||''}</p></div>`).join(''):'<div class="event"><b>暂无异常</b><p>系统正在持续监控。</p></div>'}
function refreshFrame(){fetch('/api/latest-frame').then(r=>r.json()).then(d=>{if(d.url){$('v').src=d.url+'?t='+Date.now();$('empty').style.display='none'}}).catch(()=>{})}
function refreshOverview(){fetch('/api/overview').then(r=>r.json()).then(d=>{$('riskScore').textContent=d.risk_score;$('riskLevel').textContent=d.risk_level;$('todayAlerts').textContent=d.today_alerts;$('personCount').textContent=d.person_count;$('motionLevel').textContent=d.motion_level;$('temperature').textContent=d.temperature+'°C';$('healthScore').textContent=d.health_score;$('latestType').textContent=d.latest_type;$('latestSeverity').textContent=d.latest_severity;$('sensorCount').textContent=d.sensor_count;$('lastTs').textContent=d.last_ts;renderGauge(d.risk_score)})}
function refreshAlerts(){fetch('/api/alerts?limit=20').then(r=>r.json()).then(d=>{renderEvents(d.alerts||[]);renderDist(d.alerts||[])})}
function refreshSeries(){fetch('/api/sensor-series?limit=60').then(r=>r.json()).then(renderSeries)}
setInterval(refreshFrame,500);setInterval(refreshOverview,2000);setInterval(refreshAlerts,2000);setInterval(refreshSeries,3000);refreshFrame();refreshOverview();refreshAlerts();refreshSeries();window.addEventListener('resize',()=>{riskGauge.resize();seriesChart.resize();distChart.resize()});
</script>
</body>
</html>"""

HTML = _load_dashboard_html() or HTML


@app.route('/')
def index():
    return render_template_string(HTML)


@app.route('/api/latest-frame')
def api_frame():
    """返回最新画面；优先使用 pose 生成的骨架/人体框标注图"""
    try:
        r = _get_redis()
        url = r.get("dashboard:latest_frame")
        raw_url = url.decode() if url else ""
        raw_ts = float(r.get("dashboard:latest_frame_ts") or 0)
        annotated = r.get("anomaly:latest:annotated_url")
        if annotated:
            try:
                annotated_url = json.loads(annotated)
            except Exception:
                annotated_url = annotated.decode() if isinstance(annotated, bytes) else annotated
            annotated_ts = float(r.get("anomaly:latest:annotated_ts") or 0)
            annotated_is_fresh = annotated_ts > 0 and (raw_ts <= 0 or abs(raw_ts - annotated_ts) <= 2.0)
            if annotated_url and annotated_is_fresh:
                return {"url": annotated_url}
        return {"url": raw_url}
    except Exception:
        return {"url": ""}


def _latest_sensors():
    try:
        r = _get_redis()
        raw = r.get("dashboard:latest_sensors")
        return json.loads(raw) if raw else {}
    except Exception:
        return {}


def _today_alert_count():
    try:
        conn = pymysql.connect(host=MYSQL_HOST, port=MYSQL_PORT, user=MYSQL_USER, password=MYSQL_PASSWORD, database="anomaly_detection", charset="utf8mb4")
        try:
            with conn.cursor() as c:
                c.execute("SELECT COUNT(*) FROM alert_log WHERE DATE(created_at)=CURDATE()")
                return int(c.fetchone()[0])
        finally:
            conn.close()
    except Exception:
        return 0


def _latest_alert():
    try:
        conn = pymysql.connect(host=MYSQL_HOST, port=MYSQL_PORT, user=MYSQL_USER, password=MYSQL_PASSWORD, database="anomaly_detection", charset="utf8mb4")
        try:
            with conn.cursor() as c:
                c.execute("SELECT anomaly_type,severity,detail,created_at FROM alert_log ORDER BY id DESC LIMIT 1")
                row = c.fetchone()
        finally:
            conn.close()
        if row:
            return {"type": row[0], "severity": row[1], "detail": row[2], "created_at": str(row[3])}
    except Exception:
        pass
    return {"type": "正常", "severity": "-", "detail": "系统运行正常", "created_at": ""}


def _raw(sensors, key):
    return sensors.get(key, {}).get("raw", 0)


@app.route('/api/overview')
def api_overview():
    sensors = _latest_sensors()
    latest_alert = _latest_alert()
    today_alerts = _today_alert_count()
    temp = round(_raw(sensors, "temperature") / 10, 1)
    humidity = round(_raw(sensors, "humidity") / 10, 1)
    noise = _raw(sensors, "noise")
    smoke = _raw(sensors, "smoke")
    person_count = 0
    motion_level = 0

    risk_score = 18
    if latest_alert["severity"] == "低":
        risk_score = 38
    elif latest_alert["severity"] == "中":
        risk_score = 58
    elif latest_alert["severity"] == "高":
        risk_score = 76
    elif latest_alert["severity"] == "极高":
        risk_score = 92
    risk_score = min(100, risk_score + min(today_alerts, 10))
    risk_level = "高风险" if risk_score >= 80 else ("关注" if risk_score >= 55 else "平稳")
    health_score = max(0, 100 - max(0, noise - 450) // 4 - max(0, temp - 30) * 3 - smoke * 10)

    return {
        "risk_score": int(risk_score),
        "risk_level": risk_level,
        "today_alerts": today_alerts,
        "person_count": person_count,
        "motion_level": motion_level,
        "temperature": temp,
        "humidity": humidity,
        "noise": noise,
        "smoke": smoke,
        "health_score": int(health_score),
        "sensor_count": len(sensors),
        "latest_type": latest_alert["type"],
        "latest_severity": latest_alert["severity"],
        "last_ts": latest_alert["created_at"][-8:] if latest_alert["created_at"] else "--",
    }


@app.route('/api/alerts')
def api_alerts():
    conn = pymysql.connect(host=MYSQL_HOST, port=MYSQL_PORT, user=MYSQL_USER, password=MYSQL_PASSWORD, database="anomaly_detection", charset="utf8mb4")
    try:
        with conn.cursor() as c:
            c.execute("SELECT anomaly_type,severity,detail,annotated_url,created_at FROM alert_log ORDER BY id DESC LIMIT 20")
            rows = c.fetchall()
    finally:
        conn.close()
    return {"alerts": [{"anomaly_type": r[0], "severity": r[1], "detail": r[2], "annotated_url": r[3], "created_at": str(r[4])} for r in rows]}


@app.route('/api/sensor-series')
def api_series():
    """从 Redis 读取传感器历史列表（duqu写入），格式化为ECharts数据"""
    result = {"times": [], "noise": [], "temp": [], "humidity": [], "smoke": []}
    try:
        r = _get_redis()
        entries = r.lrange("dashboard:sensor_history", 0, 59)
        for e in reversed(entries):
            d = json.loads(e)
            s = d.get("sensors", {})
            result["times"].append(d.get("ts", ""))
            result["noise"].append(s.get("noise", {}).get("raw", 0))
            result["temp"].append(round(s.get("temperature", {}).get("raw", 0) / 10, 1))
            result["humidity"].append(round(s.get("humidity", {}).get("raw", 0) / 10, 1))
            result["smoke"].append(s.get("smoke", {}).get("raw", 0))
    except Exception:
        pass
    return result


@app.route('/api/assistant/context')
def api_assistant_context():
    """获取智能助手风险上下文"""
    try:
        from rag_engine import build_risk_context
        ctx = build_risk_context()
        alert = ctx.get("latest_alert", {})
        return {
            "latest_alert": alert,
            "risk_summary": f"当前存在{alert.get('severity', '未知')}等级{alert.get('anomaly_type', '未知')}风险" if alert.get("anomaly_type") else "当前无异常报警",
            "knowledge_count": len([f for f in os.listdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), "rag_knowledge")) if f.endswith(".md")]) if os.path.isdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), "rag_knowledge")) else 0,
            "frame_url": ctx.get("frame_url", ""),
        }
    except Exception as e:
        return {"latest_alert": {}, "risk_summary": "无法读取风险上下文", "knowledge_count": 0, "frame_url": ""}


@app.route('/api/assistant/ask', methods=['POST'])
def api_assistant_ask():
    """智能助手问答接口"""
    try:
        from rag_engine import ask_assistant
        payload = request.get_json(silent=True) or {}
        question = payload.get("question", "")
        return ask_assistant(question)
    except Exception as e:
        return {"answer": f"助手服务暂时不可用: {e}", "citations": [], "related_alerts": 0, "context": {}}


def daping(data):
    """
    daping接口: 启动安全监控大屏HTTP服务（仅首次启动）

    data字典数据:
        port: int  HTTP端口, 默认5000

    返回:
        dashboard_url: str  大屏访问地址
    """
    global _started
    port = int(data.get("port", 5000))

    if _started:
        return {"msg": "success", "data": {"dashboard_url": f"http://127.0.0.1:{port}"}}

    _started = True
    t = threading.Thread(target=lambda: app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False), daemon=True)
    t.start()
    return {"msg": "success", "data": {"dashboard_url": f"http://127.0.0.1:{port}"}}
