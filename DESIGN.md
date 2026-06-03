# ReAct 对话系统 — 设计文档

## 一、项目概述

基于 Flask 框架搭建的 **ReAct（Reasoning + Acting）对话系统**，LLM 在对话过程中通过 **思考（Thought）→ 行动（Action）→ 观察（Observation）→ 再思考** 的循环，自主调用工具并给出最终答案。

系统设计为**纯 API 服务**，供 Java 等外部程序通过 HTTP 调用，支持 SSE（Server-Sent Events）流式推送 ReAct 全过程的实时状态。

---

## 二、架构总览

```
┌──────────────────────────────────────────────────┐
│                   Java 调用方                      │
│          POST /chat   POST /tools   ...           │
└─────────────┬────────────────────────────────────┘
              │ HTTP + SSE
              ▼
┌──────────────────────────────────────────────────┐
│                  Flask API 层                      │
│  /chat  /tools  /history  /session  /health       │
└─────────────┬────────────────────────────────────┘
              │
     ┌────────┼────────┐
     ▼        ▼        ▼
┌─────────┐ ┌──────┐ ┌──────────┐
│  Agent  │ │ LLM  │ │ Session  │
│ (ReAct  │ │ 工厂 │ │ Manager  │
│  循环)  │ │      │ │ (Redis)  │
└────┬────┘ └──┬───┘ └──────────┘
     │         │
     ▼         ▼
┌──────────────────────────────┐
│        Tool Registry          │
│  ┌───────┐  ┌──────────────┐ │
│  │ 内置工具│  │ 动态 HTTP 工具│ │
│  │(Python)│  │ (外部服务)   │ │
│  └───────┘  └──────────────┘ │
└──────────────────────────────┘
```

---

## 三、目录结构

```
ReAct/
├── app.py                    # Flask 入口，路由定义
├── config.py                 # 全局配置（环境变量驱动）
├── requirements.txt          # Python 依赖
├── DESIGN.md                 # 本设计文档
│
├── agent/
│   ├── __init__.py
│   ├── core.py               # ReAct 主循环（Agent）
│   └── parser.py             # ReAct 文本格式解析器（备用）
│
├── llm/
│   ├── __init__.py
│   ├── base.py               # LLM 抽象基类
│   ├── openai_llm.py         # OpenAI / DeepSeek / Ollama 实现
│   ├── claude_llm.py         # Anthropic Claude 实现
│   └── factory.py            # LLM 工厂
│
├── tools/
│   ├── __init__.py
│   ├── base.py               # ToolDef / HttpToolConfig 数据模型
│   ├── registry.py           # 工具注册中心
│   ├── builtin/              # 内置工具（函数型）
│   │   ├── __init__.py
│   │   ├── calculator.py     # 安全计算器
│   │   ├── http_request.py   # HTTP GET 请求
│   │   ├── web_search.py     # DuckDuckGo 搜索
│   │   ├── weather.py        # wttr.in 天气查询
│   │   ├── json_tool.py      # JSON 解析 + 路径提取
│   │   └── python_repl.py    # Python 代码执行（危险工具）
│   └── plugins/              # 用户自定义 Python 工具目录
│       ├── __init__.py
│       └── example.py        # word_count, get_current_time
│
├── session/
│   ├── __init__.py
│   └── manager.py            # Redis 会话 + 工具持久化
│
└── stream/
    ├── __init__.py
    └── sse.py                # SSE 事件格式化
```

---

## 四、依赖环境

### 4.1 Python 依赖

| 包名 | 版本 | 用途 |
|------|------|------|
| `flask` | >= 3.0 | Web 框架 |
| `openai` | >= 1.30 | OpenAI / DeepSeek / Ollama API 客户端 |
| `anthropic` | >= 0.30 | Claude API 客户端 |
| `redis` | >= 5.0 | Redis 客户端 |
| `pydantic` | >= 2.0 | 数据验证（保留依赖，未直接使用） |

```bash
pip install -r requirements.txt
```

### 4.2 中间件

| 中间件 | 版本 | 用途 |
|--------|------|------|
| **Redis** | >= 6.0 | 会话历史存储 + 动态工具持久化 |
| **LLM API** | — | OpenAI / DeepSeek / Claude / Ollama 任选其一 |

### 4.3 外部服务端点

| 工具 | 外部依赖 | 是否需要 API Key |
|------|---------|:---:|
| `web_search` | DuckDuckGo API (`api.duckduckgo.com`) | 否 |
| `get_weather` | wttr.in (`wttr.in`) | 否 |
| 动态 HTTP 工具 | 用户自定义服务端点 | 按需 |

---

## 五、核心模块设计

### 5.1 LLM 层（`llm/`）

**设计模式**：策略模式 + 工厂模式

```
BaseLLM (抽象基类)
  ├── OpenAILlm    ← OpenAI / DeepSeek / Ollama（Ollama 兼容 OpenAI 协议）
  └── ClaudeLlm    ← Anthropic Claude
```

**统一接口**：

```python
class BaseLLM(ABC):
    def chat(messages, tools=None, stream=True) -> Generator[dict]:
        """流式对话，yield 逐 token/tool_call"""
    def generate(prompt) -> str:
        """同步生成（非流式备用）"""
```

每次 `yield` 返回的 event 格式：

```python
{
    "content": str | None,        # 当前文本增量
    "tool_calls": [               # 工具调用增量
        {
            "index": int,
            "id": str,
            "name": str | None,
            "arguments": str | None
        }
    ],
    "finish_reason": str | None   # 结束原因
}
```

**Claude 特殊处理**：`claude_llm.py` 内部将 OpenAI 格式消息（`role: tool` + `tool_calls`）自动转换为 Claude 原生格式（`tool_use` content block + `tool_result`）。

**懒加载**：LLM 客户端在首次调用时才初始化，避免启动时因缺少 API Key 报错。

---

### 5.2 工具系统（`tools/`）

#### 工具类型

| 类型 | `tool_type` | 执行方式 | 注册方式 |
|------|:-----------:|---------|---------|
| **函数工具** | `function` | 本地 Python 函数调用 | 装饰器或插件目录 |
| **HTTP 工具** | `http` | HTTP 请求到外部服务 | REST API 动态注册 |

#### 数据模型（`tools/base.py`）

```python
@dataclass
class HttpToolConfig:
    method: str           # GET | POST | PUT | DELETE | PATCH
    url: str              # 目标 URL，支持 {param} 模板
    headers: dict         # 请求头
    param_location: str   # query | body | path
    body_template: dict   # POST/PUT 时的 body 模板

@dataclass
class ToolDef:
    name: str
    description: str
    func: Callable | None      # 函数工具的回调
    parameters: dict            # JSON Schema 参数定义
    dangerous: bool             # 是否为危险工具
    tool_type: str              # "function" | "http"
    http_config: HttpToolConfig # HTTP 工具配置
```

#### 自动 Schema 推导

对 Python 函数工具，通过 `inspect.signature()` + docstring 自动生成 JSON Schema：

```python
def calculator(expression: str) -> str:
    """expression: mathematical expression to evaluate"""
    ...

# 自动生成 →
{
    "type": "object",
    "properties": {
        "expression": {
            "type": "string",
            "description": "mathematical expression to evaluate"
        }
    },
    "required": ["expression"]
}
```

#### 工具注册中心（`tools/registry.py`）

```python
class ToolRegistry:
    register(name, description, dangerous)    # 装饰器注册函数工具
    register_http_tool(...)                   # 注册 HTTP 工具
    register_from_dict(data)                  # 从字典恢复工具
    unregister(name)                          # 删除动态工具
    execute(name, params)                     # 执行工具（自动分发）
    list_tools(include_dangerous)             # 列出工具（可过滤危险工具）
    get_tools_schema(include_dangerous)       # LLM 用的 JSON Schema 列表
    load_plugins(plugin_dir)                  # 加载插件目录
    get_dynamic_tools_data()                  # 导出动态工具用于持久化
```

#### 执行流程

```
execute(tool_name, params)
  │
  ├── tool_type == "function"
  │     └── tool.func(**params)
  │
  └── tool_type == "http"
        ├── param_location == "path"   → URL 模板替换
        ├── param_location == "query"  → URL 拼接 QueryString
        └── param_location == "body"   → JSON Body
```

#### 危险工具控制

- `python_repl` 标记为 `dangerous=True`
- Agent 初始化时根据 `DANGEROUS_TOOLS_ENABLED` 环境变量决定是否暴露给 LLM
- 关闭时 LLM 不知道该工具的存在，无法调用

---

### 5.3 ReAct Agent（`agent/`）

#### 核心循环（`agent/core.py`）

```
用户消息 → 加载历史会话 → 构建 System Prompt + 工具列表
  │
  ▼
┌─────────────────────────────────────┐
│  for step in 1..MAX_STEPS:         │
│    1. LLM.chat(messages, tools)    │  ← 流式获取 LLM 响应
│    2. 收集 thought_delta 事件       │  ← 推送给调用方
│    3. 检测 tool_calls              │
│       ├── 有 tool_calls:           │
│       │     a. 执行工具             │
│       │     b. 推送 action +       │
│       │        observation 事件     │
│       │     c. 结果追加到 messages  │
│       │     d. continue 下一轮      │
│       └── 无 tool_calls:           │
│             a. 推送 final_answer   │
│             b. 结束循环             │
└─────────────────────────────────────┘
```

#### 终止条件

1. LLM 返回纯文本（无工具调用）→ 作为 Final Answer
2. 达到 `MAX_STEPS`（默认 10）→ 超时错误
3. 工具执行异常且无法恢复 → 错误

#### System Prompt 构建

```python
def _build_system_prompt(registry):
    tools_desc = registry.get_tools_prompt()
    return f"""You are a helpful assistant that can use tools to answer questions.
When you need information or need to perform calculations, use the available tools.
After receiving tool results, continue reasoning to provide the final answer.

Available tools:
{tools_desc}"""
```

#### 文本格式解析器（`agent/parser.py`，备用）

为不原生支持 tool calling 的模型提供 ReAct 文本格式解析：

```
Thought: 需要计算...
Action: calculator
Action Input: {"expression": "1+2*3"}
Observation: 7
Thought: 结果是7
Final Answer: 结果为7
```

---

### 5.4 会话管理（`session/`）

#### Redis 存储结构

| Key 格式 | 值 | TTL |
|---------|----|:---:|
| `react:session:{session_id}` | 对话历史 JSON 数组 | 3600s |
| `react:dynamic_tools` | 动态工具定义 JSON 数组 | 永久 |

```json
// react:session:xxx
[
  {"role": "user", "content": "计算 1+2", "timestamp": "2026-06-01T..."},
  {"role": "assistant", "content": "结果是3", "timestamp": "2026-06-01T..."}
]
```

#### 接口

```python
class SessionManager:
    get_history(session_id)           # 获取对话历史
    append_message(session_id, msg)   # 追加消息
    clear_session(session_id)         # 清除会话
    save_dynamic_tools(tools_data)    # 持久化动态工具
    load_dynamic_tools()              # 恢复动态工具
    health_check()                    # Redis 连通性检查
```

---

### 5.5 SSE 流式推送（`stream/`）

#### 事件类型

| event | 含义 | payload 示例 |
|-------|------|-------------|
| `thought` | 思考过程（逐 token） | `"好的，让我来..."` |
| `action` | 工具调用 | `{"tool":"calculator","input":"{...}"}` |
| `observation` | 工具执行结果 | `{"result":"14"}` |
| `final_answer` | 最终答案 | `"结果是14"` |
| `error` | 错误 | `{"message":"..."}` |
| `done` | 流结束 | `[DONE]` |

#### 格式

符合标准 SSE 协议：

```
event: thought
data: 好的，让我来计算

event: action
data: {"tool":"calculator","input":"{\"expression\":\"2+3*4\"}"}

event: observation
data: {"result":"14"}

event: final_answer
data: 结果是 14

event: done
data: [DONE]
```

---

## 六、API 接口设计

### Base URL

```
http://{host}:5000
```

### 接口列表

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/chat` | 发送消息，返回 **SSE 流式响应** |
| `GET` | `/history/<session_id>` | 获取对话历史 |
| `DELETE` | `/session/<session_id>` | 清除会话 |
| `GET` | `/tools` | 列出所有已注册工具 |
| `POST` | `/tools` | 注册动态 HTTP 工具 |
| `DELETE` | `/tools/<name>` | 删除动态工具 |
| `GET` | `/health` | 健康检查 |

---

### POST /chat

**请求体**：

```json
{
    "session_id": "abc123",       // 可选，不传自动生成
    "message": "计算 1+2*3 等于多少？"
}
```

**响应**：`text/event-stream`

```
event: thought
data: ...

event: action
data: {"tool":"calculator","input":"..."}

event: observation
data: {"result":"..."}

event: final_answer
data: ...

event: done
data: [DONE]
```

### GET /history/{session_id}

**响应**：

```json
{
    "session_id": "abc123",
    "history": [
        {"role": "user", "content": "...", "timestamp": "..."},
        {"role": "assistant", "content": "...", "timestamp": "..."}
    ]
}
```

### GET /tools

**响应**：

```json
{
    "tools": [
        {
            "name": "calculator",
            "description": "Evaluate a mathematical expression...",
            "parameters": { ... },
            "dangerous": false,
            "tool_type": "function",
            "dynamic": false
        }
    ]
}
```

`dynamic: true` 表示该工具通过 API 动态注册，可以删除。

### POST /tools（动态注册 HTTP 工具）

**请求体**：

```json
{
    "name": "stock_price",
    "description": "查询股票实时价格",
    "type": "http",
    "parameters": {
        "type": "object",
        "properties": {
            "symbol": { "type": "string", "description": "股票代码，如 AAPL" }
        },
        "required": ["symbol"]
    },
    "http": {
        "method": "GET",
        "url": "http://java-service:8080/api/stock",
        "param_location": "query",
        "headers": { "Authorization": "Bearer xxx" }
    }
}
```

**`http.param_location` 说明**：

| 值 | 说明 | URL 示例 |
|----|------|---------|
| `query` | 参数拼接到 QueryString | `/api?symbol=AAPL` |
| `body` | 参数作为 POST JSON Body | POST body: `{"symbol":"AAPL"}` |
| `path` | 参数替换 URL 路径变量 | `/api/{symbol}/price` → `/api/AAPL/price` |

**响应**：

```json
{ "message": "tool registered", "name": "stock_price" }
```

### DELETE /tools/{name}

**响应**：

```json
{ "message": "tool unregistered", "name": "stock_price" }
```

> 仅能删除动态注册的工具，内置工具返回 404。

### GET /health

**响应**：

```json
{
    "status": "ok",
    "llm_type": "openai",
    "llm_model": "deepseek-chat",
    "redis": true,
    "tools_count": 8,
    "dynamic_tools_count": 1
}
```

---

## 七、配置系统

所有配置通过环境变量驱动（`config.py`）：

| 环境变量 | 默认值 | 说明 |
|---------|--------|------|
| `LLM_TYPE` | `openai` | LLM 类型：`openai` / `claude` / `ollama` |
| `OPENAI_MODEL` | `gpt-4o` | OpenAI 模型名 |
| `OPENAI_API_KEY` | — | OpenAI API Key |
| `OPENAI_BASE_URL` | — | OpenAI 兼容 API 地址（DeepSeek 等） |
| `CLAUDE_MODEL` | `claude-3-opus-20240229` | Claude 模型名 |
| `CLAUDE_API_KEY` | — | Claude API Key |
| `OLLAMA_MODEL` | `llama3` | Ollama 模型名 |
| `OLLAMA_BASE_URL` | `http://localhost:11434/v1` | Ollama 地址 |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis 连接 |
| `SESSION_TTL` | `3600` | 会话超时（秒） |
| `MAX_STEPS` | `10` | ReAct 最大步数 |
| `DANGEROUS_TOOLS_ENABLED` | `false` | 是否启用危险工具 |
| `FLASK_DEBUG` | `false` | Flask 调试模式 |

---

## 八、部署运行

### 8.1 启动 Redis

```bash
# Ubuntu/Debian
apt-get install -y redis-server
redis-server --daemonize yes

# 或 Docker
docker run -d -p 6379:6379 redis:7
```

### 8.2 启动服务

```bash
# DeepSeek
export OPENAI_API_KEY="sk-xxx"
export OPENAI_BASE_URL="https://api.deepseek.com"
export OPENAI_MODEL="deepseek-chat"
python3 app.py

# OpenAI
export OPENAI_API_KEY="sk-xxx"
python3 app.py

# Claude
export LLM_TYPE=claude
export CLAUDE_API_KEY="sk-ant-xxx"
python3 app.py

# Ollama（本地）
export LLM_TYPE=ollama
export OLLAMA_BASE_URL="http://localhost:11434/v1"
python3 app.py
```

### 8.3 生产部署建议

```bash
# 使用 gunicorn + gevent（支持 SSE 长连接）
pip install gunicorn gevent
gunicorn -k gevent -w 4 -b 0.0.0.0:5000 app:app
```

---

## 九、内置工具一览

| 工具名 | 类型 | 说明 | 危险 |
|--------|:---:|------|:---:|
| `calculator` | function | 安全数学计算器（封闭命名空间） | |
| `http_request` | function | HTTP GET 请求 | |
| `web_search` | function | DuckDuckGo 搜索（免 API Key） | |
| `get_weather` | function | wttr.in 天气查询（免 API Key） | |
| `json_parser` | function | JSON 解析 + 路径提取 | |
| `python_repl` | function | Python 代码执行（受限内置函数） | DANGEROUS |
| `word_count` | function | 文本字符/单词/行数统计 | |
| `get_current_time` | function | 获取当前 UTC 时间 | |

### 扩展内置工具

在 `tools/plugins/` 目录下添加 `.py` 文件，使用 `@tool` 装饰器即可自动注册：

```python
# tools/plugins/my_tool.py
from tools.registry import tool

@tool(name="my_tool", description="我的自定义工具")
def my_tool(param1: str) -> str:
    """param1: 参数说明"""
    return f"result: {param1}"
```

---

## 十、Java 对接指南

### 典型调用流程

```
1. Java 启动时注册工具
   POST /tools  { name: "stock_price", type: "http", http: {...} }

2. 用户发起对话
   POST /chat   { session_id: "user123", message: "苹果股价多少？" }

3. 接收 SSE 事件流
   → event: thought     Agent 思考中
   → event: action      调用 stock_price 工具
   → event: observation 获取到股价数据
   → event: final_answer 最终回答
   → event: done        流结束

4. 查看历史（可选）
   GET /history/user123

5. 清理会话（可选）
   DELETE /session/user123
```

### HTTP 客户端示例（Java）

```java
// 注册工具
HttpResponse<String> response = HttpClient.newHttpClient()
    .send(HttpRequest.newBuilder()
        .uri(URI.create("http://localhost:5000/tools"))
        .header("Content-Type", "application/json")
        .POST(HttpRequest.BodyPublishers.ofString("""
            {
                "name": "stock_price",
                "description": "查询股票实时价格",
                "type": "http",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "symbol": {"type": "string", "description": "股票代码"}
                    },
                    "required": ["symbol"]
                },
                "http": {
                    "method": "GET",
                    "url": "http://java-service:8080/api/stock",
                    "param_location": "query"
                }
            }
            """)), HttpResponse.BodyHandlers.ofString());

// SSE 对话 — 使用 SSE 客户端逐行读取事件流
// URL: http://localhost:5000/chat
// Body: {"session_id":"xxx","message":"苹果股价多少？"}
// 逐 event 解析: event: xxx \n data: xxx \n\n
```

### 注意事项

1. **工具注册时机**：推荐 Java 服务启动时批量注册，系统重启后 Redis 中有持久化记录会自动恢复
2. **会话管理**：前端传递 `session_id` 可维持多轮对话上下文
3. **危险工具**：默认不启用 `python_repl`，需显式设置环境变量
4. **超时处理**：SSE 连接超时由 HTTP 客户端控制，推荐设置较长超时（60s+）

---

## 十一、架构决策记录

| 决策 | 选择 | 原因 |
|------|------|------|
| Agent 调用 LLM 方式 | Native Function Calling | 比文本解析更可靠，参数 JSON 格式更准确 |
| LLM 客户端 | 懒加载（lazy init） | 避免启动时因缺少 API Key 导致进程崩溃 |
| 动态工具执行 | HTTP Forward | 语言无关，Java/Python/Go 均可作为工具后端 |
| 会话存储 | Redis | 支持 TTL 自动过期，无需手动清理；天然支持多进程共享 |
| 会话消息格式 | 仅存 user/assistant | 不存 tool 消息，减少存储开销，由 Agent 每次重建 |
| 危险工具控制 | Agent 层过滤 | Registry 保留所有工具，Agent 按配置选择暴露给 LLM |
| Claude 消息兼容 | 自动转换 | `claude_llm.py` 内部将 OpenAI 格式转为 Claude 原生格式 |
