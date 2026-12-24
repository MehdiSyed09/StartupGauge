"""CALCULATOR TOOL: arithmetic is done by the program, never by the AI model.

Language models make arithmetic mistakes and sound sure about them. So the writer may not work a sum out: it writes the
sum itself in double braces, for example {{2000000 * 20%}}, and this module puts the result in its place. The fact check
then looks at the numbers that went INTO the sum: each of them must come from the cited passages or from the founder.

Only numbers, + - * / and brackets are read. Nothing is ever executed.
"""
from __future__ import annotations

import ast
import operator
import re
from dataclasses import dataclass

_SUM = re.compile(r"\{\{([^{}]{1,200})\}\}")
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_LIMIT = 1e15


@dataclass
class Calculation:
    expression: str
    result: str
    inputs: list[str]

    def public(self) -> dict:
        return {"expression": self.expression, "result": self.result}


def _value(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _value(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_value(node.operand)
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        v = _OPS[type(node.op)](_value(node.left), _value(node.right))
        if abs(v) > _LIMIT:
            raise ValueError("too large")
        return v
    raise ValueError("not plain arithmetic")


def _number(v: float) -> str:
    return f"{int(round(v)):,}" if abs(v - round(v)) < 1e-6 else f"{v:,.2f}"


def calculate(expression: str) -> Calculation:
    """Raises ValueError for anything that is not a plain sum."""
    plain = expression.replace(",", "").replace("\u00d7", "*").replace("\u00f7", "/").replace("\u2212", "-")
    if not re.fullmatch(r"[\d.\s+\-*/()%]+", plain):
        raise ValueError("not plain arithmetic")
    try:
        v = _value(ast.parse(re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", plain).strip(), mode="eval"))
    except (SyntaxError, ZeroDivisionError, RecursionError) as e:
        raise ValueError("not plain arithmetic") from e
    inputs = [n.rstrip("0").rstrip(".") if "." in n else n for n in re.findall(r"\d+(?:\.\d+)?", plain)]
    return Calculation(re.sub(r"\s+", " ", expression.strip()), _number(v), inputs)


def fill_in(answer: str) -> tuple[str, list[Calculation]]:
    """Replaces every {{sum}} by its result. A sum that cannot be read is shown as it was written, without a result.
    A sum used in two sentences is listed once."""
    done: dict[str, Calculation] = {}

    def one(m: re.Match) -> str:
        try:
            c = calculate(m[1])
        except ValueError:
            return m[1].strip()
        done.setdefault(re.sub(r"\s", "", c.expression), c)
        return c.result

    text = _SUM.sub(one, answer)
    return text, list(done.values())
