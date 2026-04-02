"""
CLI 入口点
使用 typer 定义命令行接口，支持 start 命令启动完整 Bot 服务
"""

import asyncio
import signal
import sys
from pathlib import Path
from typing import Optional

import typer
from loguru import logger
from rich.console import Console
from rich.panel import Panel
from rich.text import Text

app = typer.Typer(
    name="langchain-claw",
    help="基于 LangChain 和飞书通道的 AI Agent Bot",
    add_completion=False,
)
console = Console()


def _setup_logging(debug: bool = False) -> None:
    """配置 loguru 日志格式"""
    logger.remove()
    level = "DEBUG" if debug else "INFO"
    logger.add(
        sys.stderr,
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{message}</cyan>",
        level=level,
        colorize=True,
    )


def _print_banner() -> None:
    """打印启动横幅"""
    text = Text()
    text.append("LangChain Claw Bot", style="bold blue")
    text.append(" 🤖", style="")
    console.print(Panel(text, expand=False, border_style="blue"))


@app.command()
def start(
    config: Optional[Path] = typer.Option(
        None,
        "--config",
        "-c",
        help="配置文件路径（默认自动搜索 config.jsonc）",
        exists=False,
    ),
    debug: bool = typer.Option(
        False,
        "--debug",
        "-d",
        help="启用调试日志",
    ),
) -> None:
    """
    启动 Bot 服务（飞书 WebSocket 长连接模式）。

    会依次启动：
    1. 配置加载
    2. AgentLoop（LangGraph + 工具）
    3. LarkChannel（飞书 WebSocket）
    """
    _setup_logging(debug=debug)
    _print_banner()

    try:
        asyncio.run(_start_async(config_path=config))
    except KeyboardInterrupt:
        console.print("\n[yellow]收到中断信号，正在停止...[/yellow]")
    except Exception as e:
        console.print(f"[red]启动失败: {e}[/red]")
        if debug:
            raise
        sys.exit(1)


async def _start_async(config_path: Optional[Path] = None) -> None:
    """异步启动所有服务"""
    from langchain_claw.agent import build_agent_loop
    from langchain_claw.bus import MessageBus
    from langchain_claw.channels import LarkChannel
    from langchain_claw.config import load_config

    # 加载配置
    logger.info("正在加载配置...")
    config = load_config(config_path)
    logger.info(f"配置加载成功，LLM 模型: {config.llm.model!r}")

    # 创建消息总线
    bus = MessageBus()

    # 创建 AgentLoop
    logger.info("正在初始化 AgentLoop...")
    agent = build_agent_loop(
        bus=bus,
        llm_config=config.llm,
        agent_config=config.agent,
        tavily_api_key=config.tools.tavily_api_key,
        search_max_results=config.tools.search_max_results,
    )

    # 创建飞书通道
    logger.info("正在初始化飞书通道...")
    lark_channel = LarkChannel(config=config.lark, bus=bus)

    # 注册信号处理（优雅关闭）
    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()

    def _signal_handler() -> None:
        logger.info("收到停止信号")
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _signal_handler)

    console.print("[green]Bot 启动中...[/green]")

    # 并发启动所有服务
    try:
        agent_task = asyncio.create_task(agent.run(), name="agent-loop")
        channel_task = asyncio.create_task(lark_channel.start(), name="lark-channel")

        console.print("[green]✓ Bot 已启动，等待飞书消息...[/green]")
        console.print("[dim]按 Ctrl+C 停止[/dim]")

        # 等待停止信号或任意任务异常退出
        done, pending = await asyncio.wait(
            [agent_task, channel_task, asyncio.create_task(stop_event.wait())],
            return_when=asyncio.FIRST_COMPLETED,
        )

        # 检查是否有异常
        for task in done:
            if task.exception():
                logger.error(f"服务异常退出: {task.exception()}")

    finally:
        # 优雅停止
        logger.info("正在停止所有服务...")
        agent_task.cancel()
        await lark_channel.stop()

        # 等待任务取消完成
        await asyncio.gather(agent_task, return_exceptions=True)

        console.print("[yellow]Bot 已停止[/yellow]")


@app.command()
def version() -> None:
    """显示版本信息"""
    from langchain_claw import __version__
    console.print(f"langchain-claw v{__version__}")


def main() -> None:
    """程序入口（供 pyproject.toml scripts 使用）"""
    app()


if __name__ == "__main__":
    main()
