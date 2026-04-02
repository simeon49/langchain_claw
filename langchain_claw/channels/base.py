"""
通道抽象基类
定义所有通道必须实现的接口：start / stop / send
"""

from abc import ABC, abstractmethod

from loguru import logger

from langchain_claw.bus import MessageBus, OutboundMessage


class BaseChannel(ABC):
    """
    通道抽象基类。

    子类负责：
    1. 连接特定平台（Lark、Telegram 等）
    2. 接收用户消息并转换为 InboundMessage，发布到 MessageBus
    3. 消费 OutboundMessage，通过平台 API 发送给用户
    4. 实现访问控制（白名单）
    """

    name: str = "base"
    """通道唯一标识名，子类必须覆盖"""

    def __init__(self, bus: MessageBus) -> None:
        self.bus = bus

    @abstractmethod
    async def start(self) -> None:
        """启动通道，开始监听消息并消费出站队列"""

    @abstractmethod
    async def stop(self) -> None:
        """停止通道，释放资源"""

    @abstractmethod
    async def send(self, message: OutboundMessage) -> None:
        """将出站消息发送给用户（由通道实现具体的 API 调用）"""

    def is_allowed(self, sender_id: str, allow_from: list[str]) -> bool:
        """
        访问控制检查。
        如果 allow_from 为空列表，则允许所有用户。
        """
        if not allow_from:
            return True
        allowed = sender_id in allow_from
        if not allowed:
            logger.warning(f"[{self.name}] 拒绝访问: sender_id={sender_id!r} 不在白名单中")
        return allowed
