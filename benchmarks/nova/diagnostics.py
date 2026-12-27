"""Allowlisted operational telemetry. Never serialize client strings or arguments."""
import json
import os
import re


def classify(text):
    for reason, pattern in (
        ("context_limit", r"context[_ ]length[_ ]exceeded|maximum context length|context window exceeded|context too long|prompt is too long|上下文超限"),
        ("credentials", r"MISSING_CREDENTIAL|\b401\b|\b403\b"),
        ("rate_limit", r"\b429\b|rate limit"),
        ("permission", r"sandbox|permission denied"),
        ("timeout", r"timed out|timeout|ETIMEDOUT"),
        ("transport", r"ECONNRESET|EPIPE|ENOTFOUND|connection reset|fetch failed"),
        ("service", r"\b50[0234]\b|service unavailable"),
        ("missing_file", r"ENOENT|no such file"),
        ("invalid_args", r"invalid (argument|parameter)|invalid_params"),
    ):
        if re.search(pattern, text, re.I):
            return reason
    return "unknown"


class Monitor:
    def __init__(self, root, snapshot, known=()):
        self.root, self.snapshot = root, snapshot
        self.warn = int(os.environ.get("NOVA_CONTEXT_WARN", "150000"))
        if self.warn < 1:
            raise ValueError("NOVA_CONTEXT_WARN 必须为正")
        self.step = self.peak = self.tools = self.failures = 0
        self.reason = "unknown"
        self.pressure = False
        self.last = "other"
        self.channels = set()
        self.known = set(known)
        self.reasons = {}
        self.failed = []
        self.calls = {}

    def emit(self, kind, **data):
        with (self.root / "events.jsonl").open("a", encoding="utf8") as f:
            print(json.dumps(dict(event=kind, step=self.step, calls=self.tools, **data)), file=f)

    def __call__(self, channel, line):
        self.channels.add(channel)
        try:
            obj = json.loads(line.lstrip("\ufeff")) if channel == "stdout" else {}
        except (ValueError, RecursionError):
            obj = {}
        if not isinstance(obj, dict):
            return
        kind = obj.get("type")
        if kind == "tool_call":
            self.tools += 1
            name = str(obj.get("name") or obj.get("tool")).lower()
            self.last = name if name in ("read","write","edit","grep","glob","bash","list") else "other"
            self.emit("tool", tool=self.last)
            call = obj.get("id", obj.get("toolCallId"))
            if isinstance(call,(str,int)):
                self.calls[call] = self.last
            params = obj.get("args") or obj.get("arguments") or obj.get("input")
            if isinstance(params,dict):
                path = params.get("path") or params.get("file_path") or params.get("filePath")
                if isinstance(path,str):
                    path = path.replace(chr(92),"/").removeprefix("./")
                    if path in self.known:
                        row = dict(path=path)
                        for k in ("start","end","offset","limit"):
                            if type(params.get(k)) is int and 0 <= params[k] < 10000000:
                                row[k] = params[k]
                        with (self.root/"trail.jsonl").open("a",encoding="utf8") as f:
                            print(json.dumps(row),file=f)
        elif kind == "tool_result":
            if obj.get("status") in ("error","failed") or obj.get("error") or obj.get("isError"):
                self.failures += 1
                call = obj.get("id", obj.get("toolCallId"))
                tool = self.calls.get(call,"other") if isinstance(call,(str,int)) else "other"
                failure = dict(reason=classify(line), tool=tool, step=self.step)
                self.failed = (self.failed+[failure])[-16:]
                self.emit("tool_failure", reason=failure["reason"], tool=tool)
        elif kind == "status" and obj.get("phase") == "step_end":
            self.step += 1
            u = obj.get("usage")
            u = u if isinstance(u, dict) else {}
            fields = {k: u[k] for k in ("inputTokens","cacheReadTokens","cacheWriteTokens",
                      "totalTokens","outputTokens","reasoningTokens") if type(u.get(k)) is int and u[k]>=0}
            # DSH reports cached reads separately. Total includes output, so use
            # it only as a fallback signal, never as proof of a context error.
            estimate = sum(fields.get(k,0) for k in ("inputTokens","cacheReadTokens","cacheWriteTokens"))
            estimate = estimate or fields.get("totalTokens")
            self.emit("step", usage=fields, estimate=estimate)
            self.peak = max(self.peak, estimate or 0)
            if self.peak >= self.warn and not self.pressure:
                self.pressure = True
                self.emit("pressure", estimate=self.peak, threshold=self.warn)
                print(f"DS 单步上下文估算 {self.peak} ≥ {self.warn}，立即检查存档，不强杀进程", flush=True)
                self.snapshot()
        elif channel == "stderr" or kind in ("error","failure","failed") or obj.get("error"):
            reason = classify(line)
            self.reasons[reason] = self.reasons.get(reason,0)+1
            if reason != "unknown":
                self.reason = reason
            self.emit("stderr" if channel == "stderr" else "error", reason=reason)

    def summary(self):
        return dict(steps=self.step, calls=self.tools, failed_tools=self.failures,
                    peak_estimate=self.peak or None, threshold=self.warn, pressure=self.pressure,
                    error_category=self.reason, errors=self.reasons, recent_failures=self.failed)
