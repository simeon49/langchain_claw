"""
Tavily 搜索工具：通过 Tavily API 搜索最新网页内容
"""

from typing import Optional

from langchain.tools import tool
from loguru import logger


@tool
def web_search(query: str) -> str:
    """
    使用 Tavily 搜索引擎搜索最新信息。适用于需要实时数据、新闻、事实核查的查询。

    Args:
        query: 搜索查询字符串

    Returns:
        搜索结果摘要（多条结果合并）
    """
    try:
        import os

        from tavily import TavilyClient

        # Tavily API key 从环境变量或全局配置获取
        api_key = os.environ.get("TAVILY_API_KEY")
        if not api_key:
            return "错误：未配置 Tavily API Key（TAVILY_API_KEY 环境变量）"

        client = TavilyClient(api_key=api_key)
        response = client.search(
            query=query,
            max_results=5,
            search_depth="basic",
        )

        results = response.get("results", [])
        if not results:
            return f"未找到关于 '{query}' 的搜索结果"

        # 格式化结果
        formatted = []
        for i, r in enumerate(results, 1):
            title = r.get("title", "无标题")
            content = r.get("content", "")
            url = r.get("url", "")
            formatted.append(f"{i}. **{title}**\n{content}\n来源: {url}")

        return "\n\n".join(formatted)

    except ImportError:
        return "错误：tavily-python 未安装，请运行 `uv add tavily-python`"
    except Exception as e:
        logger.exception(f"搜索失败: {e}")
        return f"搜索失败: {e}"


def build_search_tool(tavily_api_key: Optional[str] = None, max_results: int = 5):
    """
    工厂方法：构建配置好的搜索工具（将 API Key 注入环境变量）

    Args:
        tavily_api_key: Tavily API Key，若为 None 则依赖 TAVILY_API_KEY 环境变量
        max_results: 最大返回结果数

    Returns:
        配置好的 web_search 工具
    """
    import os

    if tavily_api_key:
        os.environ["TAVILY_API_KEY"] = tavily_api_key

    # 创建一个绑定了 max_results 的自定义版本
    if max_results != 5:
        @tool
        def web_search_custom(query: str) -> str:
            """使用 Tavily 搜索引擎搜索最新信息。"""
            try:
                from tavily import TavilyClient
                api_key = os.environ.get("TAVILY_API_KEY")
                if not api_key:
                    return "错误：未配置 Tavily API Key"
                client = TavilyClient(api_key=api_key)
                response = client.search(query=query, max_results=max_results)
                results = response.get("results", [])
                if not results:
                    return f"未找到关于 '{query}' 的搜索结果"
                formatted = []
                for i, r in enumerate(results, 1):
                    title = r.get("title", "无标题")
                    content = r.get("content", "")
                    url = r.get("url", "")
                    formatted.append(f"{i}. **{title}**\n{content}\n来源: {url}")
                return "\n\n".join(formatted)
            except Exception as e:
                return f"搜索失败: {e}"
        return web_search_custom

    return web_search
