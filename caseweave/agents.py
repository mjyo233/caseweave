"""MCP only queues requests. Only the local review server calls the CLI."""
import json
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Literal
from pydantic import BaseModel, Field

from .core import require

class Source(BaseModel):
    file: str = Field(description="项目内的 UTF-8 文件相对路径")
    start: int = Field(ge=1,description="起始行，含本行")
    end: int = Field(ge=1,description="结束行，含本行，最多50行")
    anchor: str = Field(min_length=4,description="选段内某一行连续出现的字面字符串")

def serve_mcp(book,project):
    from mcp.server.fastmcp import FastMCP
    book.root(project)
    m=FastMCP("caseweave_"+project, log_level="WARNING")

    @m.tool()
    def record_finding(workspace:str,issue:str,question:str,finding:str,sources:list[Source],inputs:list[str]|None=None)->dict[str,str | None]:
        """保存普通研究节点，不申请付费模型。issue 是问题 ID，同一问题可以有多个分支。workspace 用项目根绝对路径。"""
        key=book.propose(project,workspace,issue,question,[s.model_dump() for s in sources],inputs=inputs,finding=finding)
        return {"ticket":key,"status":"done"}

    @m.tool()
    def submit_review(workspace:str, issue:str, question:str, impact:str, sources:list[Source], mode:Literal["plan","diagnose","challenge","decide","synthesize","investigate"]="investigate", inputs:list[str]|None=None, parent:str="")->dict[str,str | None]:
        """申请一次定向咨询。impact 写已做工作、关键分歧和对行动的影响。inputs 传同一问题已完成票号列表。workspace 须为当前项目根绝对路径。提交不产生付费调用。返回的 ticket 需保留。新调查留空 parent，仅需要续接既有工作区会话才传 parent。"""
        key=book.propose(project,workspace,issue,question,[s.model_dump() for s in sources],parent,mode,inputs,impact)
        return {"ticket":key,"status":"pending","next":"请用户在本机审计页查看。暂停，不轮询。"}

    @m.tool()
    def review_result(ticket:str)->dict[str,str | None]:
        """按本项目 ticket 取回一次状态和最终答复。待审或运行时暂停，等用户要求再查询。"""
        return book.fetch(project,ticket)

    @m.tool()
    def record_verification(ticket:str,verdict:Literal["支持","反驳","未决"],note:str,sources:list[Source])->str:
        """追加一次验证，写明预测、实测、差异与限制。支持或反驳必须给原文引用。无新数据请标未决。"""
        book.verify(project,ticket,verdict,note,[s.model_dump() for s in sources])
        return "验证已追加。"
    m.run(transport="stdio")

def command(r,out):
    sid=r.get("previous")
    if sid:
        require(re.fullmatch(r"[0-9a-zA-Z][a-zA-Z0-9_.:-]{0,180}",sid),"会话格式错误")
    brief=r["scope"]=="brief"
    model=["--model",r["model"]] if r["model"] else []
    if r["engine"]=="codex":
        return (["codex","exec","--sandbox","read-only"]+(["resume",sid] if sid else [])+
                (["--skip-git-repo-check","--ephemeral"] if brief else [])+model+["--json","-o",str(out),"-"])
    require(r["engine"]=="claude","未知 CLI")
    return (["claude","-p","--tools","" if brief else "Read,Grep,Glob","--strict-mcp-config","--disallowedTools","mcp__*",
             "--output-format","json","--max-budget-usd",f"{r['reserve']/100:.2f}"]+
            model+(["--resume",sid] if sid else []))

def execute(book,key):
    r=book.detail(key)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"answer.md"
            proc=subprocess.run(command(r,path),input=r["prompt"].encode(),cwd=tmp if r["scope"]=="brief" else book.root(r["project"]),
                                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=900,check=True)
            raw=proc.stdout.decode("utf8")
            sid=r.get("previous","")
            if r["engine"]=="codex":
                events=[json.loads(s) for s in raw.splitlines() if s.strip()]
                done=[e.get("usage") for e in events if e.get("type")=="turn.completed"]
                require(done and not any(e.get("type")=="turn.failed" for e in events),"未正常完成")
                sid=next((e["thread_id"] for e in events if e.get("type")=="thread.started"),sid)
                usage={"codex_usage_reports":done}
                text=path.read_text(encoding="utf8")
            else:
                event=json.loads(raw)
                require(not event.get("is_error") and event.get("subtype")=="success","未正常完成")
                text,sid=event["result"],event["session_id"]
                usage={"claude_session_total_usd_estimate":event.get("total_cost_usd")}
            require(isinstance(sid,str) and sid and sid==r.get("previous",sid) and text.strip(),"输出或会话异常")
            book.finish(key,text,sid if r["scope"]=="workspace" else "",json.dumps(usage,ensure_ascii=False,indent=2))
    except Exception as exc:
        # Never persist CLI stderr, tool streams or credentials.
        reason=type(exc).__name__
        if isinstance(exc,subprocess.CalledProcessError):
            reason+=f" (exit {exc.returncode})"
        book.finish(key,reason+"。请检查 CLI 安装、登录与项目目录。可能已计费，请对账。",error=True)
