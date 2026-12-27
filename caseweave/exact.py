"""Bounded literal arithmetic. Numbers are parsed as data, never evaluated as code."""
from fractions import Fraction
import operator
import re

def require(ok, reason):
    if not ok:
        raise ValueError(reason)


OPS = {"add": operator.add, "sub": operator.sub, "mul": operator.mul,
       "ratio": Fraction, "eq": operator.eq, "lt": operator.lt,
       "and": operator.and_, "or": operator.or_, "xor": operator.xor,
       "div": operator.floordiv, "mod": operator.mod,
       "shl": operator.lshift, "shr": operator.rshift}
INTEGER_ONLY = {"and", "or", "xor", "div", "mod", "shl", "shr"}
NUMBER = re.compile(
    r"[+-]?(?:0[xX][0-9a-fA-F]{1,16}|[0-9]{1,20}(?:\.[0-9]{1,20}|/[0-9]{1,20})?|\.[0-9]{1,20})"
)


def bounded(n):
    if type(n) is bool:
        return n
    require(max(n.numerator.bit_length(), n.denominator.bit_length()) <= 128,
            "分子或分母超过 128 位")
    return n.numerator if n.denominator == 1 else n


def literal(token, line):
    require(isinstance(token, str) and NUMBER.fullmatch(token), "不支持的数字格式")
    body = token.lstrip("+-")
    hexa = body.lower().startswith("0x")
    integer = "." not in body and "/" not in body
    # Do not verify fragments of identifiers, exponents, signed values or ratios.
    suffix = r"(?:[uU](?:[lL]{1,2})?|[lL]{1,2}[uU]?)?" if integer else ""
    if not hexa:
        suffix = "(?:" + suffix + r"|ns|us|µs|μs|ms|s)?"
    pattern = r"(?<![\w.])" + re.escape(token) + suffix + r"(?![\w.])"
    for match in re.finditer(pattern, line):
        before, after = line[:match.start()], line[match.end():]
        if re.search(r"[0-9]/$", before) or re.match(r"/[0-9]", after):
            continue
        if before.endswith(("+", "-")) and not re.search(
            r"(?:(?<![\w.])(?:[A-Za-z_]\w*|[0-9]+)|[)\]])\s*\+$", before
        ):
            continue
        break
    else:
        raise ValueError("原文数字不匹配")
    if integer:
        return int(token, 16 if hexa else 10)
    try:
        return bounded(Fraction(token))
    except ZeroDivisionError:
        raise ValueError("分母为零") from None


def apply(op, a, b):
    require(isinstance(op, str) and op in OPS, "运算不支持")
    require(type(a) is not bool and type(b) is not bool, "布尔值不能用于算术")
    require(op not in INTEGER_ONLY or type(a) is type(b) is int, "要求整数操作数")
    require(op not in ("ratio", "div", "mod") or b != 0, "除数为零")
    require(op not in ("shl", "shr") or 0 <= b <= 63, "位移范围 0–63")
    return bounded(OPS[op](a, b))


def encode(value):
    """Preserve integer/boolean JSON. Emit exact decimal strings or reduced ratios."""
    if not isinstance(value, Fraction):
        return value
    d, places = value.denominator, 0
    while d % 2 == 0 or d % 5 == 0:
        d //= 10 if d % 10 == 0 else 2 if d % 2 == 0 else 5
        places += 1
    if d != 1:
        return str(value)
    if not places:
        return value.numerator
    digits = str(abs(value.numerator) * 10**places // value.denominator).zfill(places+1)
    return ("-" if value < 0 else "") + digits[:-places] + "." + digits[-places:]


def compute(item, lines):
    require(isinstance(item, dict) and set(item) == {"op", "args"}, "计算字段错误")
    op, args = item["op"], item["args"]
    require(
        isinstance(op, str) and op in OPS and isinstance(args, list) and len(args) == 2,
        "不支持的计算",
    )
    values = []
    for arg in args:
        require(isinstance(arg, list) and len(arg) == 3, "参数格式错误")
        ref, line, token = arg
        require(type(ref) is int and type(line) is int
              and 0 < ref < 10**9 and 0 < line < 10**9, "引用编号或行号无效")
        require(
            (ref, line) in lines,
            f"计算引用不在已选证据中 (E{ref} 行 {line})",
        )
        try:
            values.append(literal(token, lines[ref, line]))
        except ValueError as exc:
            raise ValueError(f"E{ref} 行 {line} {exc}") from None
    return {**item, "result": encode(apply(op, *values))}
