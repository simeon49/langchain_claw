"""
消息总线
使用 asyncio.Queue 实现通道层与 Agent 层的异步解耦通信
"""

import asyncio

from loguru import logger

from .events import InboundMessage, OutboundMessage


class MessageBus:
    """
    基于 asyncio.Queue 的消息总线。

    架构设计：
        Channel → publish_inbound() → [inbound_queue] → consume_inbound() → AgentLoop
        AgentLoop → publish_outbound() → [outbound_queue] → consume_outbound() → Channel

    用法示例：
        bus = MessageBus()

        # 通道层发布入站消息
        await bus.publish_inbound(InboundMessage(...))

        # Agent 层消费入站消息
        msg = await bus.consume_inbound()

        # Agent 层发布出站消息
        await bus.publish_outbound(OutboundMessage(...))

        # 通道层消费出站消息（发送给用户）
        response = await bus.consume_outbound()
    """

    def __init__(self, maxsize: int = 0) -> None:
        """
        Args:
            maxsize: 队列最大长度，0 表示无限制
        """
        self._inbound: asyncio.Queue[InboundMessage] = asyncio.Queue(maxsize=maxsize)
        self._outbound: asyncio.Queue[OutboundMessage] = asyncio.Queue(maxsize=maxsize)

    async def publish_inbound(self, message: InboundMessage) -> None:
        """将入站消息放入队列（供通道层调用）"""
        logger.debug(
            f"[Bus] 入站消息 channel={message.channel} "
            f"chat_id={message.chat_id} content={message.content[:50]!r}"
        )
        await self._inbound.put(message)

    async def consume_inbound(self) -> InboundMessage:
        """从入站队列取出一条消息（供 AgentLoop 调用，阻塞直到有消息）"""
        return await self._inbound.get()

    def mark_inbound_done(self) -> None:
        """标记入站消息处理完成（配合 asyncio.Queue.task_done 使用）"""
        self._inbound.task_done()

    async def publish_outbound(self, message: OutboundMessage) -> None:
        """将出站消息放入队列（供 AgentLoop 调用）"""
        logger.debug(
            f"[Bus] 出站消息 channel={message.channel} "
            f"chat_id={message.chat_id} content={message.content[:50]!r}"
        )
        await self._outbound.put(message)

    async def consume_outbound(self) -> OutboundMessage:
        """从出站队列取出一条消息（供通道层调用，阻塞直到有消息）"""
        return await self._outbound.get()

    def mark_outbound_done(self) -> None:
        """标记出站消息发送完成"""
        self._outbound.task_done()

    @property
    def inbound_size(self) -> int:
        """当前入站队列长度"""
        return self._inbound.qsize()

    @property
    def outbound_size(self) -> int:
        """当前出站队列长度"""
        return self._outbound.qsize()
