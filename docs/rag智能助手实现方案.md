# 基于风险识别的 RAG 智能助手实现方案

## 1. 建设目标

本方案面向现有“车间视频监测异常行为分析系统”，增加一个基于风险识别的 RAG 智能安全助手模块。该模块不改变现有组件化监测主链路，而是在可视化大屏中提供异常解释、处置建议、历史事件查询和 PLC 联动说明能力。

现有主链路如下：

```text
capture -> preprocess -> pose -> sensor -> duqu -> judge -> log -> exe -> serve
```

新增智能助手链路如下：

```text
用户在大屏提问
-> /api/assistant/ask
-> 读取当前风险上下文
-> 检索本地安全知识库
-> 结合异常类型、传感器快照、历史报警生成回答
-> 返回大屏展示
```

课程报告中的表述可以写为：

> 为提升系统的可解释性和辅助决策能力，本系统设计了基于风险识别的 RAG 智能助手模块。该模块以异常判定引擎输出的异常类型、严重等级、传感器快照、PLC 执行动作和历史报警日志作为风险上下文，结合本地安全处置知识库进行检索增强生成，为值班人员提供异常原因解释、处置建议、历史相似事件查询和设备联动说明。

## 2. 功能定位

智能助手主要回答以下问题：

```text
当前为什么报警？
这个异常应该怎么处理？
PLC 执行了什么动作？
最近有没有类似异常？
当前传感器数值是否危险？
这个报警的风险等级为什么是高？
```

该模块不是普通聊天机器人，而是面向车间安全监测业务的“风险研判助手”。它的回答必须基于系统当前异常、历史报警、传感器数据和安全知识库，不能脱离业务上下文随意生成。

## 3. 总体架构

建议将智能助手放在 `serve` 可视化组件中实现，不新增平台节点。原因如下：

```text
1. serve 组件已经负责大屏展示，适合承载交互式问答功能。
2. 智能助手属于辅助分析能力，不应阻塞实时监控主链路。
3. 不新增平台节点，避免再次引入平台连线和循环控制问题。
4. 后端可直接读取 MySQL、Redis 和本地知识库，数据路径最短。
```

架构分层如下：

```text
大屏前端
  dashboard_template.html
  - 展示智能助手面板
  - 提供快捷问题按钮
  - 展示回答和引用来源

助手 API
  serve/operations.py
  - /api/assistant/context
  - /api/assistant/ask

RAG 引擎
  serve/rag_engine.py
  - 读取风险上下文
  - 加载知识库
  - 检索相关文档
  - 生成回答

知识库
  serve/rag_knowledge/*.md
  - 设备异常震动处置规程
  - 人员闯入危险区处置流程
  - 火警应急处置预案
  - PLC 执行动作说明
  - 传感器阈值说明

数据源
  MySQL alert_log
  Redis dashboard:latest_frame
  Redis anomaly:latest:*
```

## 4. 文件规划

建议新增或修改以下文件：

```text
D:\组件化开发\最后的课设\serve\rag_engine.py
D:\组件化开发\最后的课设\serve\rag_knowledge\设备异常震动处置规程.md
D:\组件化开发\最后的课设\serve\rag_knowledge\人员闯入危险区处置流程.md
D:\组件化开发\最后的课设\serve\rag_knowledge\无人值守异常说明.md
D:\组件化开发\最后的课设\serve\rag_knowledge\火警应急处置预案.md
D:\组件化开发\最后的课设\serve\rag_knowledge\PLC执行动作说明.md
D:\组件化开发\最后的课设\serve\rag_knowledge\传感器阈值说明.md
D:\组件化开发\最后的课设\serve\operations.py
D:\组件化开发\最后的课设\serve\dashboard_template.html
D:\组件化开发\最后的课设\tests\test_rag_assistant.py
```

各文件职责：

```text
rag_engine.py
  智能助手核心逻辑，包括知识库加载、上下文构建、文档检索、回答生成。

rag_knowledge/*.md
  本地安全知识库，供 RAG 检索使用。

operations.py
  增加 Flask API，将前端问题转发给 rag_engine。

dashboard_template.html
  增加智能助手交互面板。

test_rag_assistant.py
  验证知识库检索、回答生成、异常容错。
```

## 5. 风险上下文设计

智能助手回答问题前，需要构建当前风险上下文。上下文建议包含以下字段：

```python
context = {
    "latest_alert": {
        "anomaly_type": "设备异常震动",
        "severity": "高",
        "detail": "设备震动幅值超过阈值",
        "created_at": "2026-06-15 10:30:22"
    },
    "sensor_snapshot": {
        "noise": 675,
        "temperature": 25.2,
        "humidity": 54.3,
        "smoke": 0,
        "safety_grating": 1
    },
    "actions": [
        {"addr": "D2500", "value": 1},
        {"addr": "D2503", "value": 1}
    ],
    "recent_alerts": [
        {
            "anomaly_type": "设备异常震动",
            "severity": "高",
            "created_at": "2026-06-15 10:28:12"
        }
    ],
    "frame_url": "http://10.21.221.12:9000/video-frames/capture/20260615/xxx.jpg"
}
```

数据来源：

```text
latest_alert
  MySQL alert_log 最新一条报警。

sensor_snapshot
  优先读取 alert_log.sensor_snapshot；
  如果为空，则读取 Redis 中 judge 缓存的最新 sensor_json。

actions
  读取 alert_log.actions_json。

recent_alerts
  读取 MySQL alert_log 最近 20 条。

frame_url
  读取 Redis dashboard:latest_frame。
```

## 6. 本地知识库设计

第一版知识库使用 Markdown 文件，不接复杂向量数据库。这样实现成本低、效果稳定，也方便在报告中展示。

知识库目录：

```text
serve/rag_knowledge/
```

### 6.1 设备异常震动处置规程

文件：`serve/rag_knowledge/设备异常震动处置规程.md`

```markdown
# 设备异常震动处置规程

## 适用异常
设备异常震动、设备故障、噪声超标、产线事故

## 风险说明
设备异常震动通常与电机运行不稳定、设备固定松动、传动部件磨损或异常撞击有关。若同时出现噪声升高、电流波动或安全光栅触发，应提高风险等级。

## 处置步骤
1. 查看监控画面，确认是否存在人员靠近设备。
2. 检查设备固定结构、传动部件和电机运行状态。
3. 若震动持续超过 30 秒，应触发黄色预警灯和蜂鸣器。
4. 若伴随安全光栅触发或功率异常，应执行停机检查。
5. 记录异常时间、传感器数值和处置结果。

## 关联传感器
motion_level、noise、current、instantaneous_power、safety_grating

## PLC联动
D2500：黄色预警灯
D2502：红色报警灯
D2503：蜂鸣器
D2510：电机联锁
```

### 6.2 人员闯入危险区处置流程

文件：`serve/rag_knowledge/人员闯入危险区处置流程.md`

```markdown
# 人员闯入危险区处置流程

## 适用异常
入侵危险区、确认入侵、产线事故

## 风险说明
当安全光栅被触发或视觉识别到人员进入禁入区域时，说明人员可能靠近危险设备，应立即提醒现场人员撤离。

## 处置步骤
1. 立即查看实时画面，确认人员位置。
2. 触发声光报警，提醒人员离开危险区。
3. 若设备处于运行状态，应执行停机或联锁控制。
4. 现场确认后恢复设备运行。
5. 将事件记录到报警日志。

## 关联传感器
safety_grating、person_count、motion_regions

## PLC联动
D2502：红色报警灯
D2503：蜂鸣器
D2510：电机停止
```

### 6.3 无人值守异常说明

文件：`serve/rag_knowledge/无人值守异常说明.md`

```markdown
# 无人值守异常说明

## 适用异常
无人值守

## 风险说明
无人值守表示监控区域在连续一段时间内未检测到人员。该异常风险等级通常较低，但在设备运行、夜间生产或重点工位场景下可能意味着巡检缺失。

## 处置步骤
1. 查看实时画面，确认是否确实无人。
2. 检查当前工位是否应有人值守。
3. 若处于生产时段，应通知值班人员确认现场状态。
4. 若持续无人且设备仍在运行，应记录事件并提醒巡检。

## 关联传感器
person_count、motion_level

## PLC联动
D2501：绿色通行灯或低等级提示
```

### 6.4 火警应急处置预案

文件：`serve/rag_knowledge/火警应急处置预案.md`

```markdown
# 火警应急处置预案

## 适用异常
火警、确认火灾、烟感异常

## 风险说明
当烟雾传感器出现非零读数或持续升高时，应立即判定为高风险事件。若同时检测到人员奔跑或设备异常，应提升为极高风险。

## 处置步骤
1. 立即查看实时画面，确认是否存在烟雾、明火或人员异常移动。
2. 触发红色报警灯和蜂鸣器。
3. 通知现场人员撤离。
4. 必要时联动停机，防止设备继续运行造成更大风险。
5. 将报警信息推送到飞书群并记录到 MySQL。

## 关联传感器
smoke、temperature、person_count、motion_level

## PLC联动
D2502：红色报警灯
D2503：蜂鸣器
D2520：紧急报警
D2510：电机联锁
```

### 6.5 PLC 执行动作说明

文件：`serve/rag_knowledge/PLC执行动作说明.md`

```markdown
# PLC 执行动作说明

## 动作地址
D2500：黄色预警灯
D2501：绿色通行灯
D2502：红色报警灯
D2503：蜂鸣器
D2510：电机联锁
D2520：紧急报警

## 动作规则
低风险异常通常触发绿色通行灯或低等级提示。
中风险异常通常触发黄色预警灯。
高风险异常通常触发黄色预警灯和蜂鸣器。
极高风险异常通常触发红色报警灯、蜂鸣器和紧急报警。
涉及人员入侵或产线事故时，应联动电机停止。

## 使用说明
PLC 动作由 anomaly_engine 输出 actions 字段，再由 plc_writer 写入寄存器。
```

### 6.6 传感器阈值说明

文件：`serve/rag_knowledge/传感器阈值说明.md`

```markdown
# 传感器阈值说明

## 噪声
noise 超过阈值时可能表示设备运行异常、碰撞或环境噪声过高。

## 温度
temperature 持续升高可能表示设备过热或环境异常。

## 烟感
smoke 大于 0 时应立即关注火警风险。

## 安全光栅
safety_grating 触发时表示危险区域可能有人或物体进入。

## 运动幅值
motion_level 表示画面运动变化程度，异常升高可能对应人员奔跑、设备震动或画面扰动。
```

## 7. RAG 检索策略

第一版采用轻量关键词检索，不使用向量数据库。

检索关键词来源：

```text
用户问题
当前异常类型
严重等级
异常详情
传感器字段
PLC 动作地址
```

评分规则：

```text
文档标题包含异常类型：+8
文档正文包含异常类型：+5
文档正文包含传感器字段：+2
文档正文包含 PLC 动作地址：+2
文档正文包含用户问题关键词：+1
```

返回 Top 3 文档，作为回答引用依据。

报告中的说明：

> 考虑到课程设计规模，本系统采用轻量级关键词检索实现 RAG 原型。知识库文档以 Markdown 形式维护，系统根据异常类型、传感器字段、PLC 动作地址和用户问题进行相关性评分，检索最相关的安全处置规程，再结合实时风险上下文生成回答。该结构后续可平滑替换为向量数据库检索。

## 8. 回答生成策略

第一版建议使用模板生成，稳定可控，不依赖外部大模型。

回答结构固定为：

```text
当前异常判断
原因分析
建议处置
系统联动
历史参考
引用知识
```

示例回答：

```text
当前异常判断：
系统当前识别到【设备异常震动】，严重等级为【高】。

原因分析：
根据当前异常详情和传感器快照，设备可能存在运行震动异常。结合知识库《设备异常震动处置规程》，该类异常通常与设备固定松动、电机运行不稳定或传动部件磨损有关。

建议处置：
1. 立即查看实时画面，确认设备周围是否有人员靠近。
2. 检查设备固定结构、电机和传动部件。
3. 若异常持续超过 30 秒，保持黄色预警灯和蜂鸣器开启。
4. 若伴随功率异常或安全光栅触发，应执行停机检查。

系统联动：
当前 PLC 动作为 D2500、D2503，表示黄色预警灯和蜂鸣器已触发。

历史参考：
最近 20 条报警中，同类异常出现 6 次。

引用知识：
设备异常震动处置规程、PLC执行动作说明
```

如果后续要接大模型，可将模板生成替换为 LLM 生成：

```text
System:
你是车间安全风险助手。你只能基于给定风险上下文和知识库内容回答，不能编造没有依据的信息。

User:
用户问题：{question}
当前风险上下文：{context}
检索知识：{documents}
请输出当前异常判断、原因分析、建议处置、系统联动和引用知识。
```

## 9. 后端接口设计

### 9.1 获取助手上下文

接口：

```http
GET /api/assistant/context
```

返回示例：

```json
{
  "latest_alert": {
    "anomaly_type": "设备异常震动",
    "severity": "高",
    "detail": "设备震动幅值超过阈值"
  },
  "risk_summary": "当前存在高等级设备异常震动风险",
  "knowledge_count": 6,
  "frame_url": "http://10.21.221.12:9000/video-frames/capture/20260615/xxx.jpg"
}
```

### 9.2 智能问答

接口：

```http
POST /api/assistant/ask
Content-Type: application/json

{
  "question": "这个异常应该怎么处理？"
}
```

返回示例：

```json
{
  "answer": "当前识别到【设备异常震动】，严重等级为【高】。\n\n建议处置：...",
  "citations": [
    "设备异常震动处置规程.md",
    "PLC执行动作说明.md"
  ],
  "related_alerts": 6
}
```

异常兜底：

```json
{
  "answer": "当前无法读取完整风险上下文，请检查 MySQL 或 Redis 服务。",
  "citations": [],
  "related_alerts": 0
}
```

## 10. 前端展示设计

在大屏右侧增加智能助手面板。

HTML 示例：

```html
<section class="glass assistantPanel">
  <h3>智能安全助手 <span>Risk RAG</span></h3>
  <div class="quickQs">
    <button data-q="当前为什么报警？">为什么报警？</button>
    <button data-q="这个异常应该怎么处理？">怎么处置？</button>
    <button data-q="PLC执行了什么动作？">PLC动作</button>
    <button data-q="最近有没有类似异常？">历史类似</button>
  </div>
  <div id="assistantAnswer" class="assistantAnswer">请选择问题或输入内容。</div>
  <div class="assistantInput">
    <input id="assistantQuestion" placeholder="输入你的问题">
    <button id="askAssistant">提问</button>
  </div>
</section>
```

JS 示例：

```javascript
function askAssistant(q){
  $('assistantAnswer').textContent = '正在分析风险上下文...';
  fetch('/api/assistant/ask', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({question: q})
  }).then(r => r.json()).then(d => {
    $('assistantAnswer').innerHTML =
      d.answer.replace(/\n/g, '<br>') +
      '<p class="refs">引用：' + (d.citations || []).join('、') + '</p>';
  }).catch(() => {
    $('assistantAnswer').textContent = '助手接口暂时不可用。';
  });
}

document.querySelectorAll('.quickQs button').forEach(btn => {
  btn.addEventListener('click', () => askAssistant(btn.dataset.q));
});

$('askAssistant').addEventListener('click', () => {
  askAssistant($('assistantQuestion').value || '当前为什么报警？');
});
```

## 11. 具体实现任务

### Task 1：创建知识库

创建目录：

```text
serve/rag_knowledge/
```

创建文件：

```text
设备异常震动处置规程.md
人员闯入危险区处置流程.md
无人值守异常说明.md
火警应急处置预案.md
PLC执行动作说明.md
传感器阈值说明.md
```

验证：

```powershell
Get-ChildItem 'D:\组件化开发\最后的课设\serve\rag_knowledge'
```

预期能看到 6 个 Markdown 文件。

### Task 2：新增 `rag_engine.py`

建议函数：

```python
def load_knowledge_base():
    pass

def build_risk_context():
    pass

def retrieve_documents(question, context, limit=3):
    pass

def generate_answer(question, context, docs):
    pass

def ask_assistant(question):
    pass
```

最小实现要求：

```text
load_knowledge_base 能读取所有 Markdown。
retrieve_documents 能根据异常类型找到相关文档。
generate_answer 能输出结构化回答。
ask_assistant 返回 answer、citations、related_alerts。
```

### Task 3：新增 API

修改：

```text
serve/operations.py
```

新增：

```python
@app.route("/api/assistant/context")
def api_assistant_context():
    from rag_engine import build_risk_context
    return build_risk_context()


@app.route("/api/assistant/ask", methods=["POST"])
def api_assistant_ask():
    from flask import request
    from rag_engine import ask_assistant
    payload = request.get_json(silent=True) or {}
    question = payload.get("question", "")
    return ask_assistant(question)
```

### Task 4：新增前端助手面板

修改：

```text
serve/dashboard_template.html
```

建议放在右侧风险摘要下方，或者做成右下角浮动面板。

面板包含：

```text
快捷问题按钮
输入框
回答显示区
引用知识显示
```

### Task 5：新增测试

创建：

```text
tests/test_rag_assistant.py
```

测试内容：

```python
def test_loads_knowledge_base():
    from serve.rag_engine import load_knowledge_base
    docs = load_knowledge_base()
    assert len(docs) >= 6


def test_retrieves_vibration_document():
    from serve.rag_engine import retrieve_documents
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
    assert any("设备异常震动处置规程" in d["title"] for d in docs)


def test_generates_answer_with_citations():
    from serve.rag_engine import ask_assistant
    result = ask_assistant("当前为什么报警？")
    assert "answer" in result
    assert "citations" in result
```

运行：

```powershell
python -m unittest tests.test_rag_assistant
python -m unittest tests.test_dashboard_layout tests.test_dashboard_redis tests.test_serial_monitor
python -m compileall serve
```

## 12. 截图建议

课程报告中可以放以下截图：

```text
1. 大屏右侧智能助手面板。
2. 点击“为什么报警？”后的回答结果。
3. 点击“怎么处置？”后的回答结果。
4. rag_knowledge 知识库文件目录。
5. /api/assistant/ask 接口输入输出。
6. MySQL 中对应报警日志。
```

重点展示：

```text
异常类型：设备异常震动
严重等级：高
传感器快照：noise、temperature、safety_grating
PLC 动作：D2500、D2503
引用知识：设备异常震动处置规程、PLC执行动作说明
```

## 13. 报告可用段落

可以直接写入课程报告：

> 在异常检测结果展示的基础上，系统进一步设计了基于风险识别的 RAG 智能安全助手模块。该模块以异常判定组件输出的异常类型、严重等级、传感器快照、PLC 执行动作和历史报警记录为风险上下文，结合本地安全处置知识库进行检索增强生成。当值班人员提出“为什么报警”“如何处置”“PLC 执行了什么动作”等问题时，系统能够自动检索相关安全规程并生成结构化回答，从而提升异常检测系统的可解释性和现场辅助决策能力。

> 与传统固定规则展示相比，RAG 智能助手能够把实时监测数据、历史报警记录和安全规程进行融合，为不同类型风险生成针对性的处理建议。例如在“设备异常震动”场景下，系统会结合运动幅值、噪声数据和 PLC 动作，提示检查设备固定结构、电机运行状态和传动部件，并说明当前声光报警联动状态。

## 14. 后续扩展方向

后续可以继续扩展：

```text
1. 将关键词检索替换为向量数据库检索。
2. 接入大模型 API，实现自然语言生成。
3. 将飞书报警中的异常消息同步附带智能助手处置建议。
4. 支持按时间范围查询历史相似事件。
5. 支持对传感器趋势进行文字总结。
6. 支持生成日报、周报和异常复盘报告。
```
