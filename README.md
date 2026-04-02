# LangChain Claw

基于 LangChain v1.2 + LangGraph 构建的飞书 AI Agent Bot，架构参考 [nanobot](https://github.com/nanobot)。

## 架构概览

```
飞书用户
  ↓ WebSocket 长连接
LarkChannel (同步→异步桥接)
  ↓ asyncio.Queue
MessageBus (事件总线)
  ↓ consume_inbound()
AgentLoop (LangGraph create_agent)
  ↓ 工具调用循环
Calculator / Tavily Search
  ↓ publish_outbound()
MessageBus
  ↓ consume_outbound()
LarkChannel → 飞书 API → 用户
```

## 快速开始

### 1. 安装依赖

```bash
uv sync
```

### 2. 配置

```bash
cp config.example.jsonc config.jsonc
# 编辑 config.jsonc，填写：
# - llm.base_url + llm.api_key（兼容 OpenAI 接口的 LLM 服务）
# - lark.app_id + lark.app_secret（飞书企业自建应用）
```

### 3. 飞书应用配置

1. 前往 [飞书开放平台](https://open.feishu.cn/app) 创建企业自建应用
2. 开启**机器人**能力
3. 添加权限：`im:message`（接收消息）、`im:message:send_as_bot`（发送消息）
4. 在「事件与回调」→「长连接」中启用 WebSocket 接收消息
5. 订阅事件：`im.message.receive_v1`

### 4. 启动

```bash
uv run langchain-claw start
# 或指定配置文件
uv run langchain-claw start --config /path/to/config.jsonc
# 调试模式
uv run langchain-claw start --debug
```

## 功能

- **多轮对话**：基于 LangGraph MemorySaver，每个飞书聊天独立维护对话历史
- **计算器工具**：安全计算数学表达式（白名单运算符，防代码注入）
- **Web 搜索**：通过 Tavily API 搜索实时信息（需配置 `tools.tavily_api_key`）
- **访问控制**：支持用户白名单（`lark.allow_from`）

## 模块结构

```
langchain_claw/
├── agent/
│   ├── loop.py          # AgentLoop：LangGraph ↔ MessageBus 适配器
│   └── tools/
│       ├── calculator.py # 安全计算器工具
│       └── search.py     # Tavily 搜索工具
├── bus/
│   ├── events.py        # InboundMessage / OutboundMessage 数据类
│   └── queue.py         # MessageBus（asyncio.Queue 封装）
├── channels/
│   ├── base.py          # BaseChannel 抽象基类
│   └── lark.py          # LarkChannel（WebSocket + 异步桥接）
├── config/
│   ├── schema.py        # Pydantic 配置模型
│   └── loader.py        # JSONC 配置加载器
├── session/
│   └── manager.py       # SessionManager（会话元信息）
└── cli/
    └── main.py          # typer CLI 入口
```

## 开发

```bash
# 运行测试
uv run pytest tests/ -v

# 代码检查
uv run ruff check .
```

## 扩展

### 添加新工具

```python
from langchain.tools import tool

@tool
def my_tool(query: str) -> str:
    """工具描述"""
    return "result"
```

在 `agent/loop.py` 的 `build_agent_loop()` 中注册即可。

### 添加新通道

继承 `BaseChannel`，实现 `start() / stop() / send()` 三个方法。
