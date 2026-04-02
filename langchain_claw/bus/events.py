"""
消息事件定义
InboundMessage 和 OutboundMessage 是通道层与 Agent 层之间的数据传输对象（DTO）
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class InboundMessage:
    """从通道接收到的消息（入站）"""

    channel: str
    """通道名称，如 'lark'"""

    sender_id: str
    """消息发送者的唯一标识（通道内的用户 ID）"""

    chat_id: str
    """消息所在的聊天/频道 ID（可能是群组 ID 或单聊 ID）"""

    content: str
    """消息文本内容"""

    timestamp: datetime = field(default_factory=datetime.now)
    """消息接收时间"""

    metadata: dict[str, Any] = field(default_factory=dict)
    """通道特定的元数据，如消息 ID、消息类型等"""

    @property
    def session_key(self) -> str:
        """
        会话唯一键，格式：{channel}:{chat_id}
        用于 LangGraph checkpointer 的 thread_id 配置
        """
        return f"{self.channel}:{self.chat_id}"


@dataclass
class OutboundMessage:
    """要发送到通道的消息（出站）"""

    channel: str
    """目标通道名称"""

    chat_id: str
    """目标聊天/频道 ID"""

    content: str
    """消息文本内容"""

    reply_to_message_id: str | None = None
    """要回复的消息 ID（可选，用于线程回复）"""

    metadata: dict[str, Any] = field(default_factory=dict)
    """通道特定的元数据"""
