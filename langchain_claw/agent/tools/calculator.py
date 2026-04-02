"""
计算器工具：安全地计算数学表达式
"""

import ast
import operator as op

from langchain.tools import tool

# 允许的运算符白名单（防止任意代码执行）
_ALLOWED_OPERATORS = {
    ast.Add: op.add,
    ast.Sub: op.sub,
    ast.Mult: op.mul,
    ast.Div: op.truediv,
    ast.Pow: op.pow,
    ast.USub: op.neg,
    ast.UAdd: op.pos,
    ast.Mod: op.mod,
    ast.FloorDiv: op.floordiv,
}


def _safe_eval(node: ast.AST) -> float:
    """递归地安全求值 AST 节点"""
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float)):
            return float(node.value)
        raise ValueError(f"不支持的常量类型: {type(node.value)}")

    if isinstance(node, ast.BinOp):
        op_type = type(node.op)
        if op_type not in _ALLOWED_OPERATORS:
            raise ValueError(f"不允许的运算符: {op_type.__name__}")
        left = _safe_eval(node.left)
        right = _safe_eval(node.right)
        return _ALLOWED_OPERATORS[op_type](left, right)

    if isinstance(node, ast.UnaryOp):
        op_type = type(node.op)
        if op_type not in _ALLOWED_OPERATORS:
            raise ValueError(f"不允许的一元运算符: {op_type.__name__}")
        operand = _safe_eval(node.operand)
        return _ALLOWED_OPERATORS[op_type](operand)

    raise ValueError(f"不支持的表达式类型: {type(node).__name__}")


@tool
def calculator(expression: str) -> str:
    """
    安全地计算数学表达式。支持加(+)、减(-)、乘(*)、除(/)、幂(**)、取模(%)、整除(//)运算。

    Examples:
        calculator("2 + 3 * 4")      -> "14.0"
        calculator("100 / 4 - 5")    -> "20.0"
        calculator("2 ** 10")        -> "1024.0"
    """
    expression = expression.strip()
    if not expression:
        return "错误：表达式为空"

    try:
        tree = ast.parse(expression, mode="eval")
        result = _safe_eval(tree.body)
        # 整数结果去掉小数点
        if result == int(result):
            return str(int(result))
        return str(result)
    except ZeroDivisionError:
        return "错误：除以零"
    except ValueError as e:
        return f"错误：不支持的表达式 - {e}"
    except SyntaxError as e:
        return f"错误：表达式语法错误 - {e}"
    except Exception as e:
        return f"错误：计算失败 - {e}"
