"""
配置加载器
支持 config.jsonc 格式（带注释的 JSON），提供 load_config 和 save_config 方法
"""

import json
import re
from pathlib import Path

from loguru import logger

from .schema import Config

# 默认配置文件路径：优先查找当前工作目录，其次是 ~/.langchain_claw/config.jsonc
_DEFAULT_PATHS = [
    Path("config.jsonc"),
    Path("config.json"),
    Path.home() / ".langchain_claw" / "config.jsonc",
]


def _strip_jsonc_comments(text: str) -> str:
    """移除 JSONC 格式的注释（单行 // 和多行 /* */）"""
    # 移除单行注释（// ...），但保留字符串内的 //
    # 简单实现：逐行处理，跳过字符串内容
    result = []
    i = 0
    in_string = False
    while i < len(text):
        ch = text[i]
        if ch == '"' and (i == 0 or text[i - 1] != "\\"):
            in_string = not in_string
            result.append(ch)
        elif not in_string and ch == "/" and i + 1 < len(text):
            next_ch = text[i + 1]
            if next_ch == "/":
                # 单行注释，跳到行尾
                while i < len(text) and text[i] != "\n":
                    i += 1
                continue
            elif next_ch == "*":
                # 多行注释，跳到 */
                i += 2
                while i < len(text) - 1 and not (text[i] == "*" and text[i + 1] == "/"):
                    i += 1
                i += 2  # 跳过 */
                continue
            else:
                result.append(ch)
        else:
            result.append(ch)
        i += 1
    return "".join(result)


def _remove_trailing_commas(text: str) -> str:
    """移除 JSON 中的尾随逗号（,} 和 ,]）"""
    text = re.sub(r",\s*}", "}", text)
    text = re.sub(r",\s*\]", "]", text)
    return text


def load_config(config_path: str | Path | None = None) -> Config:
    """
    加载 config.jsonc 配置文件并返回 Config 对象。

    搜索顺序：
    1. 指定的 config_path
    2. ./config.jsonc
    3. ./config.json
    4. ~/.langchain_claw/config.jsonc

    Raises:
        FileNotFoundError: 找不到配置文件
        ValueError: 配置格式错误或缺少必填字段
    """
    if config_path is not None:
        path = Path(config_path)
        if not path.exists():
            raise FileNotFoundError(f"配置文件不存在: {path}")
        search_paths = [path]
    else:
        search_paths = _DEFAULT_PATHS

    config_file: Path | None = None
    for p in search_paths:
        if p.exists():
            config_file = p
            break

    if config_file is None:
        searched = "\n  ".join(str(p) for p in search_paths)
        raise FileNotFoundError(
            f"找不到配置文件，已搜索路径:\n  {searched}\n"
            "请创建 config.jsonc 文件，参考 config.example.jsonc"
        )

    logger.info(f"加载配置文件: {config_file.resolve()}")

    raw_text = config_file.read_text(encoding="utf-8")
    # 处理 JSONC 格式
    clean_text = _strip_jsonc_comments(raw_text)
    clean_text = _remove_trailing_commas(clean_text)

    try:
        data = json.loads(clean_text)
    except json.JSONDecodeError as e:
        raise ValueError(f"配置文件 JSON 格式错误: {e}") from e

    try:
        config = Config.model_validate(data)
    except Exception as e:
        raise ValueError(f"配置字段验证失败: {e}") from e

    return config


def save_config(config: Config, config_path: str | Path = "config.jsonc") -> None:
    """
    将 Config 对象保存到 JSON 文件。

    Args:
        config: 要保存的配置对象
        config_path: 保存路径，默认 ./config.jsonc
    """
    path = Path(config_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = config.model_dump()
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info(f"配置已保存: {path.resolve()}")
