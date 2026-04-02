"""
飞书（Lark/Feishu）通道实现

架构说明：
- 使用 lark-oapi 的 WebSocket 长连接模式，无需公网 IP
- lark-oapi 的事件回调是同步的，运行在独立线程中
- 使用 asyncio.Queue 作为同步→异步桥接（生产验证模式）
- 消息发送使用飞书官方异步 API (acreate)

消息流：
    飞书平台 → [WebSocket 线程] → _on_message_sync → asyncio.run_coroutine_threadsafe
        → _bridge_queue → _pump_inbound() → bus.publish_inbound
        → AgentLoop 处理
        → bus.publish_outbound → send() → 飞书 API
"""

import asyncio
import json
import threading
from typing import Any

import lark_oapi as lark
import lark_oapi.ws.client as _lark_ws_client
from lark_oapi.api.im.v1 import (
    CreateMessageRequest,
    CreateMessageRequestBody,
    P2ImMessageReceiveV1,
    ReplyMessageRequest,
    ReplyMessageRequestBody,
)
from loguru import logger

from langchain_claw.bus import InboundMessage, MessageBus, OutboundMessage
from langchain_claw.config import LarkConfig

from .base import BaseChannel


class LarkChannel(BaseChannel):
    """
    飞书通道：基于 WebSocket 长连接的消息收发

    特性：
    - 自动处理 WebSocket 断线重连（lark-oapi 内置）
    - 支持群聊和单聊消息
    - 只处理文本消息（MVP 范围）
    - 支持回复消息（reply_in_thread=True 时在话题中回复）
    """

    name = "lark"

    def __init__(self, config: LarkConfig, bus: MessageBus) -> None:
        super().__init__(bus)
        self._config = config

        # 飞书 API 客户端（用于发送消息）
        self._client: lark.Client = (
            lark.Client.builder()
            .app_id(config.app_id)
            .app_secret(config.app_secret)
            .log_level(lark.LogLevel.WARNING)
            .build()
        )

        # 飞书 WebSocket 客户端（用于接收消息）
        self._ws_client: lark.ws.Client | None = None

        # 同步→异步桥接队列
        self._bridge_queue: asyncio.Queue[P2ImMessageReceiveV1] = asyncio.Queue()

        # 当前运行的事件循环（在 start() 时设置）
        self._loop: asyncio.AbstractEventLoop | None = None

        # 出站消息泵任务
        self._inbound_pump_task: asyncio.Task | None = None
        self._outbound_pump_task: asyncio.Task | None = None

        # WebSocket 线程
        self._ws_thread: threading.Thread | None = None

    async def start(self) -> None:
        """启动飞书通道：初始化 WebSocket 长连接 + 消息泵"""
        self._loop = asyncio.get_running_loop()

        # 构建事件处理器
        event_handler = (
            lark.EventDispatcherHandler.builder(
                self._config.encrypt_key,
                self._config.verification_token,
                lark.LogLevel.WARNING,
            )
            .register_p2_im_message_receive_v1(self._on_message_sync)
            .build()
        )

        # 构建 WebSocket 客户端
        self._ws_client = lark.ws.Client(
            self._config.app_id,
            self._config.app_secret,
            event_handler=event_handler,
            log_level=lark.LogLevel.WARNING,
        )

        # 在后台线程中启动 WebSocket（start() 是阻塞的同步调用）
        # 注意：lark_oapi 在模块导入时捕获了主线程的事件循环引用（模块级 `loop` 变量）。
        # 若直接在线程中调用 start()，会对主线程正在运行的事件循环调用
        # run_until_complete()，触发 "event loop is already running" 错误。
        # 修复：在线程内创建独立事件循环，并 patch SDK 的模块级 loop 变量。
        ws_client_ref = self._ws_client

        def _run_ws_thread() -> None:
            ws_loop = asyncio.new_event_loop()
            asyncio.set_event_loop(ws_loop)
            # Patch lark_oapi 模块级 loop，使 start() 使用本线程的独立循环
            _lark_ws_client.loop = ws_loop
            try:
                ws_client_ref.start()
            except Exception as e:
                logger.error(f"[Lark] WebSocket 线程异常退出: {e}")
            finally:
                ws_loop.close()

        self._ws_thread = threading.Thread(
            target=_run_ws_thread,
            name="lark-ws",
            daemon=True,
        )
        self._ws_thread.start()
        logger.info("[Lark] WebSocket 连接已启动")

        # 启动入站消息泵（将桥接队列的消息转发到 MessageBus）
        self._inbound_pump_task = asyncio.create_task(
            self._pump_inbound(),
            name="lark-inbound-pump",
        )

        # 启动出站消息泵（消费 MessageBus 出站队列并发送）
        self._outbound_pump_task = asyncio.create_task(
            self._pump_outbound(),
            name="lark-outbound-pump",
        )

        logger.info("[Lark] 通道启动完成，等待消息...")

        # 挂起直到任意 pump task 结束（正常情况下它们永远运行，直到被 cancel）
        await asyncio.wait(
            [self._inbound_pump_task, self._outbound_pump_task],
            return_when=asyncio.FIRST_COMPLETED,
        )

    async def stop(self) -> None:
        """停止飞书通道，取消所有后台任务"""
        if self._inbound_pump_task:
            self._inbound_pump_task.cancel()
        if self._outbound_pump_task:
            self._outbound_pump_task.cancel()

        # 注意：lark-oapi 的 ws.Client 目前没有优雅停止的公开 API
        # daemon=True 确保线程随主进程退出
        logger.info("[Lark] 通道已停止")

    def _on_message_sync(self, data: P2ImMessageReceiveV1) -> None:
        """
        飞书消息事件同步回调（运行在 WebSocket 线程中）。

        重要：此函数必须在 3 秒内返回，否则飞书平台会认为消息未确认并重试。
        因此仅做最简单的桥接操作，不进行任何业务处理。
        """
        if self._loop is None or not self._loop.is_running():
            logger.warning("[Lark] 事件循环未就绪，丢弃消息")
            return

        # 将消息放入桥接队列（线程安全）
        asyncio.run_coroutine_threadsafe(
            self._bridge_queue.put(data),
            self._loop,
        )

    async def _pump_inbound(self) -> None:
        """
        入站消息泵：
        从桥接队列取出 lark 事件 → 解析为 InboundMessage → 发布到 MessageBus
        """
        while True:
            try:
                data = await self._bridge_queue.get()
                try:
                    msg = self._parse_lark_event(data)
                    if msg is not None:
                        await self.bus.publish_inbound(msg)
                except Exception as e:
                    logger.exception(f"[Lark] 解析消息失败: {e}")
                finally:
                    self._bridge_queue.task_done()
            except asyncio.CancelledError:
                break

    async def _pump_outbound(self) -> None:
        """
        出站消息泵：
        从 MessageBus 出站队列取出消息 → 调用飞书 API 发送
        """
        while True:
            try:
                msg = await self.bus.consume_outbound()
                # 只处理属于本通道的消息
                if msg.channel == self.name:
                    try:
                        await self.send(msg)
                    except Exception as e:
                        logger.exception(f"[Lark] 发送消息失败: {e}")
                    finally:
                        self.bus.mark_outbound_done()
                else:
                    # 不属于本通道的消息放回（若只有一个通道，理论上不会发生）
                    await self.bus.publish_outbound(msg)
            except asyncio.CancelledError:
                break

    def _parse_lark_event(self, data: P2ImMessageReceiveV1) -> InboundMessage | None:
        """
        将飞书消息事件解析为 InboundMessage。

        Returns:
            InboundMessage 或 None（跳过非文本消息、机器人自身消息）
        """
        event = data.event
        message = event.message
        sender = event.sender

        # 过滤机器人自身发送的消息，避免无限循环
        if sender.sender_type == "app":
            return None

        msg_type = message.message_type

        # MVP 只处理文本消息
        if msg_type != "text":
            logger.debug(f"[Lark] 忽略非文本消息类型: {msg_type}")
            return None

        try:
            content_data: dict[str, Any] = json.loads(message.content)
            text = content_data.get("text", "").strip()
        except (json.JSONDecodeError, AttributeError) as e:
            logger.warning(f"[Lark] 消息内容解析失败: {e}")
            return None

        if not text:
            return None

        sender_id = sender.sender_id.open_id if sender.sender_id else ""

        # 访问控制检查
        if not self.is_allowed(sender_id, self._config.allow_from):
            return None

        return InboundMessage(
            channel=self.name,
            sender_id=sender_id,
            chat_id=message.chat_id,
            content=text,
            metadata={
                "message_id": message.message_id,
                "msg_type": msg_type,
                "chat_type": message.chat_type,
            },
        )

    async def send(self, message: OutboundMessage) -> None:
        """
        通过飞书 API 发送消息。

        如果 OutboundMessage.reply_to_message_id 存在，使用回复 API；
        否则使用创建消息 API（发送到 chat_id）。
        """
        content_json = json.dumps({"text": message.content}, ensure_ascii=False)

        if message.reply_to_message_id:
            await self._reply_message(message.reply_to_message_id, content_json)
        else:
            await self._create_message(message.chat_id, content_json)

    async def _create_message(self, chat_id: str, content_json: str) -> None:
        """创建新消息（发到指定 chat_id）"""
        request = (
            CreateMessageRequest.builder()
            .receive_id_type("chat_id")
            .request_body(
                CreateMessageRequestBody.builder()
                .receive_id(chat_id)
                .msg_type("text")
                .content(content_json)
                .build()
            )
            .build()
        )

        # 使用异步 API (acreate)
        response = await self._client.im.v1.message.acreate(request)

        if not response.success():
            logger.error(
                f"[Lark] 发送消息失败: code={response.code} msg={response.msg!r} "
                f"chat_id={chat_id!r}"
            )
        else:
            logger.debug(f"[Lark] 消息发送成功: message_id={response.data.message_id}")

    async def _reply_message(self, message_id: str, content_json: str) -> None:
        """回复消息"""
        request = (
            ReplyMessageRequest.builder()
            .message_id(message_id)
            .request_body(
                ReplyMessageRequestBody.builder()
                .msg_type("text")
                .content(content_json)
                .reply_in_thread(False)
                .build()
            )
            .build()
        )

        response = await self._client.im.v1.message.areply(request)

        if not response.success():
            logger.error(
                f"[Lark] 回复消息失败: code={response.code} msg={response.msg!r} "
                f"message_id={message_id!r}"
            )
        else:
            logger.debug(f"[Lark] 回复发送成功: message_id={response.data.message_id}")
