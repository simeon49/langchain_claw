"""
会话管理器

MVP 设计说明：
- LangGraph 的 MemorySaver checkpointer 已经负责在内存中维护每个 thread 的完整对话历史
- SessionManager 作为轻量封装，提供 session_key 的生命周期管理和统计信息
- 不做持久化（重启后历史清空），这是 MVP 的有意设计

升级路径（Phase 2）：
    from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
    checkpointer = AsyncSqliteSaver.from_conn_string("sessions.db")
"""

from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class SessionInfo:
    """会话元信息（轻量级统计，不存储消息内容）"""

    session_key: str
    """会话唯一键，如 'lark:oc_xxx'"""

    created_at: datetime = field(default_factory=datetime.now)
    """会话创建时间"""

    last_active_at: datetime = field(default_factory=datetime.now)
    """最近一次活跃时间"""

    message_count: int = 0
    """消息轮次数（一问一答算 2）"""


class SessionManager:
    """
    轻量会话管理器。

    职责：
    1. 跟踪活跃的 session_key 列表
    2. 记录每个 session 的元信息（创建时间、消息数等）
    3. 提供 session_key 规范化构建方法

    注意：对话历史由 LangGraph checkpointer（MemorySaver）维护，
    不在此类中存储。
    """

    def __init__(self) -> None:
        self._sessions: dict[str, SessionInfo] = {}

    @staticmethod
    def build_session_key(channel: str, chat_id: str) -> str:
        """
        构建规范化的 session_key。

        Args:
            channel: 通道名称，如 'lark'
            chat_id: 聊天 ID

        Returns:
            格式为 '{channel}:{chat_id}' 的 session key
        """
        return f"{channel}:{chat_id}"

    def touch(self, session_key: str) -> SessionInfo:
        """
        更新或创建 session 的活跃时间戳。

        Args:
            session_key: 会话键

        Returns:
            SessionInfo 对象
        """
        if session_key not in self._sessions:
            self._sessions[session_key] = SessionInfo(session_key=session_key)
        info = self._sessions[session_key]
        info.last_active_at = datetime.now()
        info.message_count += 1
        return info

    def get(self, session_key: str) -> SessionInfo | None:
        """获取 session 元信息，不存在返回 None"""
        return self._sessions.get(session_key)

    def list_active(self) -> list[SessionInfo]:
        """返回所有活跃 session 列表（按最近活跃时间排序）"""
        return sorted(
            self._sessions.values(),
            key=lambda s: s.last_active_at,
            reverse=True,
        )

    def clear(self, session_key: str) -> bool:
        """
        清除 session 元信息。
        注意：这不会清除 LangGraph checkpointer 中的对话历史。

        Returns:
            True 表示成功删除，False 表示 session 不存在
        """
        if session_key in self._sessions:
            del self._sessions[session_key]
            return True
        return False

    @property
    def total_sessions(self) -> int:
        """当前活跃 session 总数"""
        return len(self._sessions)
