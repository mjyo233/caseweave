"""Local, content-free metrics from one DSH v4 export and two Caseweave exports."""
import hashlib
import json
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path

from .core import require

MAX = 64 * 1024 * 1024


def counter(rows, field):
    values = [row.get(field) for row in rows if isinstance(row, dict)]
    valid = [v for v in values if type(v) is int and v >= 0]
    return dict(observed=sum(valid) if valid else None, samples=len(valid),
                complete=bool(rows) and len(valid)==len(rows))


def seconds(a, b):
    if a and b:
        return round((datetime.fromisoformat(b)-datetime.fromisoformat(a)).total_seconds(), 3)


def summarize(events, source, review):
    p, q = source["packet"], review["packet"]
    require(p["kind"]=="investigation" and q["kind"]=="d2" and
            source["project"]==review["project"] and source["issue"]==review["issue"] and
            q["investigation"]==source["id"] and p["ticket"]==review["id"], "调查与复审票不匹配")
    attempts = review["attempts"]
    digest = hashlib.sha256(review["prompt"].encode()).hexdigest()
    require(attempts and all(a["ticket"]==review["id"] and a["digest"]==digest for a in attempts),
            "缺少调用记录或简报摘要不一致")
    payloads = {}
    retries = Counter()
    usage, starts, ends, calls = [], [], [], set()
    messages = attempts_missing = 0
    for event in events:
        op, data = event["type"], event.get("data", {})
        if op=="turn/start":
            starts.append(event["time"])
        elif op=="turn/end":
            ends.append(event["time"])
        elif op=="step/start":
            messages += 1
        elif op=="assistant/message":
            usage.append(data.get("usage"))
        elif op=="assistant/attempt":
            attempts_missing += 1
        elif op=="llm/retry":
            code = data.get("failure",{}).get("code")
            retries[code if code in ("TRANSPORT","TIMEOUT","RATE_LIMIT","SERVER","EMPTY_RESPONSE",
                                     "INVALID_TOOL_ARGUMENTS") else "OTHER"] += 1
        elif op=="tool/call" and data.get("name")=="caseweave_review":
            calls.add(data["callId"])
        elif op=="tool/result":
            message = data["message"]
            if message.get("toolCallId") not in calls or message.get("isError"):
                continue
            for part in message.get("content",[]):
                if part.get("type")!="text":
                    continue
                try:
                    result = json.loads(part["text"])
                except ValueError:
                    continue
                if isinstance(result,dict) and result.get("ticket")==review["id"]:
                    payloads[message["toolCallId"]] = result
    receipts = [v for v in payloads.values() if v.get("status")=="done"]
    answer = q.get("answer") or review["reply"]
    require(review["status"]=="done" and receipts and all(
        v.get("answer")==answer[:8000] and v.get("investigation",source["id"])==source["id"]
        for v in receipts), "未匹配本次复审回传")
    ds = {k:counter(usage,k) for k in ("inputTokens","cacheReadTokens","cacheWriteTokens",
                                       "outputTokens","reasoningTokens","totalTokens")}
    premium = []
    for a in attempts:
        raw = json.loads(a.get("usage") or "{}")
        codex = a["engine"]=="codex"
        reports = raw.get("codex_usage_reports",[]) if codex else [raw.get("claude_usage")]
        stats = {k:counter(reports,k) for k in ("input_tokens","cached_input_tokens",
            "cache_read_input_tokens","cache_creation_input_tokens","cache_write_input_tokens",
            "output_tokens","reasoning_output_tokens","total_tokens")}
        total = stats["total_tokens"]["observed"] if stats["total_tokens"]["complete"] else None
        if total is None and codex and all(stats[k]["complete"] for k in ("input_tokens","output_tokens")):
            total = stats["input_tokens"]["observed"] + stats["output_tokens"]["observed"]
        premium.append(dict(number=a["number"],client="codex" if codex else "claude",
                            success=a["status"]=="done",reserve_cents=a["reserve"],actual_cents=a["actual"],
                            elapsed_s=seconds(a["started"],a["finished"]),usage=stats,reported_or_derived_total=total))
    timeline = []
    prior = source["created"]
    for e in source["events"]:
        if e["action"] in ("已验收","未验收","综合修订"):
            timeline.append(dict(event=e["action"],interval_s=seconds(prior,e["at"])))
            prior=e["at"]
    approvals=[]
    card=None
    for e in review["events"]:
        if e["action"] in ("请求人工选择","请求恢复选择"):
            card=e["at"]
        elif e["action"].startswith("批准 ·"):
            approvals.append(seconds(card,e["at"]))
            card=None
        elif e["action"].startswith("未批准"):
            card=None
    return dict(scope="DS 统计覆盖整个会话，D2 仅限匹配票。无用量的尝试不能视为免费。区间含人工等待。",
                turns=len(starts),session_elapsed_s=(ends[-1]-starts[0])/1000 if starts and len(starts)==len(ends) else None,
                step_starts=messages,assistant_messages=len(usage),attempt_events_excluded=attempts_missing,
                ds_retries=dict(retries),ds=ds,ds_total_coverage_complete=bool(ds["totalTokens"]["complete"]
                and len(usage)==messages and not retries and not attempts_missing),
                validation_returns=sum(x["event"]=="未验收" for x in timeline),timeline=timeline,
                approval_wait_s=approvals,matched_returns=len(receipts),premium=premium,
                pending_cents=sum(a["reserve"] for a in attempts if a["actual"] is None),
                amended=p.get("amendment",{}).get("ticket")==review["id"])


def run(session, investigation, review):
    def read(path):
        f = Path(path)
        require(f.stat().st_size<=MAX,"导出文件过大")
        return json.loads(f.read_text(encoding="utf-8-sig"))
    with zipfile.ZipFile(session) as z:
        names=[v for v in z.infolist() if v.filename=="session.v4.jsonl"]
        require(len(names)==1 and names[0].file_size<=MAX,"需要单个 DSH v4 会话，解压后不超过 64 MiB")
        with z.open(names[0]) as f:
            return summarize((json.loads(line) for line in f if line.strip()), read(investigation), read(review))
