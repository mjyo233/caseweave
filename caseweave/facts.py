"""Investigation-local calculation IDs. Only literals and arithmetic are checked."""
import json

from . import exact
from .core import require

LABELS = ("subject", "metric", "unit")
GUIDE = (' 每项 check 可另填 subject（对象或采集编号）、metric（指标）、unit（单位），'
         '分别最多 80、80、24 字；只填有依据的标签。按顺序冻结为 F1、F2…，即使数值相同也不可互换。')
CITE = (' 引用计算时在相应项给 fact_refs 数组，逐项复制 {id:"F1",result:原值} 和该计算已有的 '
        'subject/metric/unit，refs 覆盖其输入原文。F 编号始终按本地计算编号，不按送审顺序改号。'
        '标签是声明，程序仅核验字面值和运算。不要从自由文本猜测对象、单位或数值。')


def labels(item):
    out = {}
    for field in LABELS:
        if field in item:
            value = item[field]
            limit = 24 if field == "unit" else 80
            require(isinstance(value, str) and value.isprintable() and value.strip() == value
                    and 0 < len(value) <= limit, f"{field} 需 1–{limit} 字可打印文本，无首尾空白")
            out[field] = value
    return out


def compute(item, lines):
    require(isinstance(item, dict), "计算需对象")
    spec = {k: v for k, v in item.items() if k not in LABELS}
    return {**exact.compute(spec, lines), **labels(item)}


def citation(number, check):
    return dict(id=f"F{number}", result=check["result"], **labels(check))


def catalog(state):
    """Recompute even on offline export. Never re-open mutable workspaces."""
    checks = state.get("steps", {}).get("trace", {}).get("checks", [])
    if not checks:
        return []
    sources = state["sources"]
    lines = {}
    for i, source in enumerate(sources, 1):
        for row in source["block"].split("\n")[1:]:
            n, value = row.split(" | ", 1)
            lines[i, int(n)] = value
    result = []
    for i, check in enumerate(checks, 1):
        spec = {k: v for k, v in check.items() if k != "result"}
        try:
            actual = compute(spec, lines)["result"]
            require(type(actual) is type(check["result"]) and actual == check["result"],
                    "冻结核算结果不一致")
            inputs = [dict(source_id=ref, file=sources[ref-1]["ref"]["file"], line=line, literal=value)
                      for ref, line, value in check["args"]]
            result.append(dict(**citation(i, check), op=check["op"], inputs=inputs,
                               arithmetic_verified=True, labels_verified=False))
        except (KeyError, IndexError, TypeError, ValueError, OverflowError):
            result.append(dict(id=f"F{i}", arithmetic_verified=False, labels_verified=False))
    return result


def _describe(value):
    """Do not echo arbitrary text from a malformed model reply into diagnostics."""
    kind = {int: "整数", bool: "布尔值", float: "浮点数", str: "字符串",
            list: "数组", dict: "对象", type(None): "null"}.get(type(value), "未知类型")
    if type(value) in (int, bool, float) or (
            isinstance(value, str) and len(value) <= 64 and exact.NUMBER.fullmatch(value)):
        return kind + " " + json.dumps(value)[:80]
    return kind


def validate(entries, state, refs, selection=None, *, repair_integer_text=False):
    """Strict by default. Return any exact D2 integer repairs without mutating the input."""
    require(isinstance(entries, list) and 1 <= len(entries) <= 128, "fact_refs 需非空数组，最多 128 项")
    pool = {item["id"]: item for item in catalog(state)}
    seen, repairs = set(), []
    for pos, entry in enumerate(entries):
        path = f"fact_refs[{pos}]"
        require(isinstance(entry, dict) and isinstance(entry.get("id"), str)
                and entry["id"] in pool and entry["id"] not in seen, path+" 需本调查不重复的 F 编号")
        key = entry["id"]
        seen.add(key)
        if selection is not None:
            require(int(key[1:]) in selection.get("check_ids", []), path+" 引用了未送审计算")
        fact = pool[key]
        require(fact["arithmetic_verified"], path+" 核算失败")
        expected = citation(int(key[1:]), fact)
        actual, result = entry.get("result"), expected["result"]
        # Compare against the exact decimal rendering, never int()/float() on model output.
        if (repair_integer_text and selection is not None and type(result) is int
                and type(actual) is str and actual == str(result)):
            repairs.append(dict(index=pos, id=key, conversion="string_to_integer",
                                original=actual, result=result))
        elif type(actual) is not type(result) or actual != result:
            received = _describe(actual) if "result" in entry else "字段缺失"
            raise ValueError(f"{path}.result 与 {key} 不符，期望{_describe(result)}，收到{received}")
        for field in LABELS:
            require((field in entry) == (field in expected)
                    and type(entry.get(field)) is type(expected.get(field))
                    and entry.get(field) == expected.get(field), f"{path}.{field} 与 {key} 不符")
        require(entry.keys() == expected.keys(), path+" 含未知字段")
        ids = {item["source_id"] for item in fact["inputs"]}
        if selection is not None:
            mapping = {n: i for i, n in enumerate(selection["source_ids"], 1)}
            aliases = selection.get("covered_by", {})
            ids = {mapping.get(aliases.get(str(n), n)) for n in ids}
        require(ids <= refs, path+" 需在 refs 引用该计算的全部输入证据")
    return repairs
