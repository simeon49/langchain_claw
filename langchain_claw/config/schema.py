"""
配置 Schema 定义
使用 Pydantic v2 模型定义所有配置项结构
"""

from typing import Optional

from pydantic import BaseModel, Field


class LLMConfig(BaseModel):
    """LLM 提供商配置（兼容 OpenAI 接口）"""

    base_url: str = Field(description="OpenAI 兼容的 API base URL")
    api_key: str = Field(description="API 密钥")
    model: str = Field(default="gpt-4o-mini", description="使用的模型名称")
    temperature: float = Field(default=0.7, ge=0.0, le=2.0, description="生成温度")
    max_tokens: int = Field(default=4096, ge=1, le=32768, description="最大 token 数")


class LarkConfig(BaseModel):
    """飞书（Lark/Feishu）通道配置"""

    app_id: str = Field(description="飞书应用 App ID")
    app_secret: str = Field(description="飞书应用 App Secret")
    # WebSocket 模式无需配置 webhook，留空字符串时使用长连接
    encrypt_key: str = Field(default="", description="消息加密密钥（HTTP webhook 模式需要）")
    verification_token: str = Field(default="", description="验证 Token（HTTP webhook 模式需要）")
    # 白名单：空列表表示允许所有用户
    allow_from: list[str] = Field(
        default_factory=list, description="允许交互的用户 open_id 白名单，为空则开放"
    )


class AgentConfig(BaseModel):
    """Agent 行为配置"""

    system_prompt: str = Field(
        default=(
            "You are a helpful AI assistant. "
            "Use the available tools to answer questions accurately. "
            "Always be concise and helpful."
        ),
        description="系统提示词",
    )
    max_tool_iterations: int = Field(default=10, gt=0, description="工具调用最大迭代次数")


class ToolsConfig(BaseModel):
    """工具配置"""

    tavily_api_key: Optional[str] = Field(default=None, description="Tavily 搜索 API Key")
    search_max_results: int = Field(default=5, gt=0, description="搜索最大返回结果数")


class Config(BaseModel):
    """项目总配置"""

    llm: LLMConfig
    lark: LarkConfig
    agent: AgentConfig = Field(default_factory=AgentConfig)
    tools: ToolsConfig = Field(default_factory=ToolsConfig)
