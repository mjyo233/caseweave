"""Map local process failures to fixed labels. Never export raw diagnostics."""
import json
import re
import subprocess

HINTS = {
    "quota": "额度或余额不足，请核对用量或等额度恢复。",
    "rate_limit": "请求被限流，可稍后继续。",
    "auth": "认证失败，请本人重新登录对应客户端。",
    "network": "网络异常，请检查连接与代理，先确认原请求的计费情况。",
    "timeout": "客户端超时，请先核对进程与计费状态。",
    "missing": "未能启动客户端，请检查安装及可执行路径。",
    "context": "上下文过长。若要缩减材料请另建调查并重新审批。",
    "permission": "访问受限，请先核对数据授权和客户端权限。",
    "policy": "服务拒绝处理，请先核对使用范围，停止本票派发。",
    "invalid_output": "未取得可用的客户端结果，请核对客户端版本与账单。",
    "interrupted": "原执行已人工确认为中断，请核对账单。",
    "legacy": "旧版记录没有详细分类，请核对原调用状态。",
    "unknown": "客户端未正常完成，原因未确定，请核对原调用。",
}

RULES = [
    ("policy", r"content[_ -]?(policy|filter)|safety (policy|refusal)|policy.violation|policy_denied|safety[_ -]block|policy[_ -]block|blocked by .*policy|safety_error"),
    ("permission", r"permission.denied|forbidden|access.denied|permission_error|\b403\b"),
    ("auth", r"unauthorized|authentication|invalid.api.key|not.logged.in|please (log in|run /login)|\b401\b"),
    ("context", r"context.(length|window)|prompt (is )?too long|too many input tokens|request_too_large"),
    ("quota", r"insufficient.quota|credit balance|quota.exceeded|out of credits|usage limit|hit your .*limit|billing_error|max_budget_usd|error_max_budget_usd|exceeded.*quota|insufficient.balance|\b402\b"),
    ("rate_limit", r"rate.limit|too many requests|\b429\b|overloaded_error"),
    ("timeout", r"timed? ?out|timeout|etimedout"),
    ("network", r"econn|enotfound|eai_again|network|connection (error|refused|reset)|failed to (fetch|connect)|dns resolution"),
]


def classify(exc, stdout=b"", stderr=b""):
    if isinstance(exc, subprocess.TimeoutExpired):
        return "timeout"
    if isinstance(exc, (FileNotFoundError, PermissionError)) and not stdout:
        return "missing"
    data = b"\n".join(v[-16384:] for v in (stderr, stdout) if isinstance(v, bytes))
    text = data.decode("utf8", "replace").lower()
    for category, pattern in RULES:
        if re.search(pattern, text):
            return category
    return "invalid_output" if isinstance(exc, (ValueError, TypeError, KeyError, AttributeError)) else "unknown"


def accounting(raw, engine):
    """Extract only reported counters from complete JSON events including partial failures."""
    if not isinstance(raw, bytes):
        return ""
    def tokens(obj):
        return {k:v for k,v in obj.items() if type(v) is int and v >= 0 and k in {
            "input_tokens", "cached_input_tokens", "cache_write_input_tokens",
            "cache_creation_input_tokens", "cache_read_input_tokens",
            "output_tokens", "reasoning_output_tokens", "total_tokens"
        }} if isinstance(obj,dict) else {}

    reports = []
    result = {}
    for line in raw.splitlines() if engine == "codex" else [raw]:
        try:
            obj = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(obj, dict):
            continue
        row = tokens(obj.get("usage"))
        if engine == "codex":
            if row and obj.get("type") in ("turn.completed", "turn.failed"):
                reports.append(row)
        else:
            if row:
                result["claude_usage"] = row
            cost = obj.get("total_cost_usd")
            if type(cost) in (int,float) and 0 <= cost < float("inf"):
                result["claude_session_total_usd_estimate"] = cost
    if reports:
        result["codex_usage_reports"] = reports
    return json.dumps(result) if result else ""
