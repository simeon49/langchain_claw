"""
Agent 核心处理循环

架构说明：
- AgentLoop 是消息总线（MessageBus）与 LangGraph 之间的适配器
- 消费 bus.inbound 队列中的 InboundMessage
- 使用 LangGraph create_react_agent 执行 LLM 推理和工具调用
- 将响应发布到 bus.outbound 队列

LangGraph 会话管理：
- 使用 MemorySaver checkpointer（内存存储，重启后清空）
- session_key（如 "lark:chat_id_xxx"）作为 LangGraph 的 thread_id
- LangGraph 自动维护每个 thread 的对话历史
"""

import asyncio

from langchain.agents import create_agent
from langchain.tools import BaseTool
from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI
from langgraph.checkpoint.memory import MemorySaver
from loguru import logger

from langchain_claw.bus import InboundMessage, MessageBus, OutboundMessage
from langchain_claw.config import AgentConfig, LLMConfig

from .tools import build_search_tool, calculator


class AgentLoop:
    """
    Agent 主循环。

    消息流：
        MessageBus.inbound → _process_message() → LangGraph → MessageBus.outbound

    特性：
    - LangGraph MemorySaver 自动维护多轮对话历史
    - 支持工具调用（Calculator + Tavily Search）
    - 错误处理：LLM 失败时发送友好错误消息
    """

    def __init__(
        self,
        bus: MessageBus,
        llm_config: LLMConfig,
        agent_config: AgentConfig,
        tools: list[BaseTool] | None = None,
    ) -> None:
        self.bus = bus
        self._agent_config = agent_config

        # 初始化 LLM（兼容 OpenAI 接口）
        self._llm = ChatOpenAI(
            base_url=llm_config.base_url,
            api_key=llm_config.api_key,
            model=llm_config.model,
            temperature=llm_config.temperature,
            max_tokens=llm_config.max_tokens,
            streaming=False,
        )

        # 工具列表（由外部注入，允许测试时替换）
        self._tools = tools or []

        # LangGraph 持久化（内存模式，MVP 阶段）
        self._checkpointer = MemorySaver()

        # 构建 LangGraph ReAct Agent
        self._graph = create_agent(
            self._llm,
            tools=self._tools,
            checkpointer=self._checkpointer,
            system_prompt=agent_config.system_prompt,
        )

        logger.info(
            f"[AgentLoop] 初始化完成 model={llm_config.model!r} "
            f"tools={[t.name for t in self._tools]}"
        )

    async def run(self) -> None:
        """
        主循环：持续消费 MessageBus 入站队列，处理每条消息。

        此方法会一直运行直到被取消（asyncio.CancelledError）。
        """
        logger.info("[AgentLoop] 已启动，等待消息...")
        while True:
            try:
                message = await self.bus.consume_inbound()
                # 在后台处理消息（不阻塞主循环）
                asyncio.create_task(
                    self._process_message(message),
                    name=f"agent-{message.session_key}",
                )
            except asyncio.CancelledError:
                logger.info("[AgentLoop] 已停止")
                break
            except Exception as e:
                logger.exception(f"[AgentLoop] 消费消息时发生意外错误: {e}")

    async def _process_message(self, message: InboundMessage) -> None:
        """
        处理单条入站消息。

        Args:
            message: 来自通道的入站消息
        """
        logger.info(
            f"[AgentLoop] 处理消息 session={message.session_key!r} content={message.content[:80]!r}"
        )

        # LangGraph 配置：thread_id 对应一个独立的对话上下文
        langgraph_config = {
            "configurable": {
                "thread_id": message.session_key,
            }
        }

        try:
            # 调用 LangGraph Agent
            result = await self._graph.ainvoke(
                {"messages": [HumanMessage(content=message.content)]},
                config=langgraph_config,
            )

            # 提取最终响应（messages 列表中的最后一条 AI 消息）
            messages = result.get("messages", [])
            if not messages:
                logger.warning(f"[AgentLoop] LangGraph 返回空消息 session={message.session_key!r}")
                response_content = "抱歉，我没有收到任何响应，请稍后重试。"
            else:
                last_message = messages[-1]
                response_content = getattr(last_message, "content", str(last_message))
                if not response_content:
                    response_content = "抱歉，生成了空响应，请稍后重试。"

        except Exception as e:
            logger.exception(f"[AgentLoop] LangGraph 执行失败 session={message.session_key!r}: {e}")
            response_content = f"抱歉，处理您的请求时发生错误，请稍后重试。（{type(e).__name__}）"

        # 构建出站消息并发布到总线
        response = OutboundMessage(
            channel=message.channel,
            chat_id=message.chat_id,
            content=response_content,
            reply_to_message_id=message.metadata.get("message_id"),
        )

        await self.bus.publish_outbound(response)
        logger.info(
            f"[AgentLoop] 响应已发布 session={message.session_key!r} "
            f"content={response_content[:80]!r}"
        )


def build_agent_loop(
    bus: MessageBus,
    llm_config: LLMConfig,
    agent_config: AgentConfig,
    tavily_api_key: str | None = None,
    search_max_results: int = 5,
) -> AgentLoop:
    """
    工厂方法：构建带默认工具集的 AgentLoop。

    Args:
        bus: 消息总线
        llm_config: LLM 配置
        agent_config: Agent 配置
        tavily_api_key: Tavily API Key（为 None 时禁用搜索工具）
        search_max_results: 搜索最大结果数

    Returns:
        配置好的 AgentLoop 实例
    """
    tools = [calculator]

    if tavily_api_key:
        search_tool = build_search_tool(
            tavily_api_key=tavily_api_key,
            max_results=search_max_results,
        )
        tools.append(search_tool)
        logger.info("[AgentLoop] 已启用 Tavily 搜索工具")
    else:
        logger.warning("[AgentLoop] 未配置 Tavily API Key，搜索工具已禁用")

    return AgentLoop(bus=bus, llm_config=llm_config, agent_config=agent_config, tools=tools)
