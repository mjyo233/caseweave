import argparse
import os
import json
from pathlib import Path
import sys
import tempfile
from .core import Book,valid

def seed(folder):
    book=Book(folder/"state")
    for name in ("research","graphics"):
        p=folder/name
        p.mkdir()
        book.register(name,p)
    p=folder/"graphics"
    (p/"run.log").write_text("t=101 ctx=7 seq=82 base=0x40fffffff0 offset=0x30\nt=108 ctx=7 fault=0x40000000a0 READ\n",encoding="utf8")
    k=book.propose("graphics",str(p),"GPU-09","低 32 位不匹配，能否用一次漏进位解释？",
        [dict(file="run.log",start=1,end=2,anchor="fault=")],mode="diagnose",impact="决定先追地址生成还是中间传递。")
    book.decide(k,"codex",300,scope="workspace")
    book.finish(k,"加法低位应为 0x20，观测值为 0xA0。若是同一请求且地址未经变换，一次漏进位不足以解释。\nVERIFY：核对提交序号与地址含义。","demo-session")
    book.verify("graphics",k,"未决","缺少消费端提交序号。",[])
    book.decide(k,"settle",76,"演示费用")
    p=folder/"research"
    (p/"pilot.csv").write_text("group,cohort,success,total\nA,new,18,30\nB,new,50,100\nA,old,64,80\nB,old,17,20\n",encoding="utf8")
    def branch(q,f,lo,hi):
        return book.propose("research",str(p),"PILOT-24",q,[dict(file="pilot.csv",start=lo,end=hi,anchor="A,new")],finding=f)
    a=branch("整体数据是否支持推广方案 A？","样本中 A 达到 82/110，B 为 67/120。整体差约 18.7 个百分点。",2,5)
    b=branch("分组后，差异还在吗？","新用户中 A 高 10 个百分点，老用户中 A 低 5 个百分点。两组样本构成差异很大。",2,5)
    book.propose("research",str(p),"PILOT-24","试点的总体优势，足以支持全面推广吗？",[],mode="synthesize",inputs=[a,b],
                 impact="已检查总量与分组数据。若目标用户构成会改变排序，就先补采样本，暂缓推广。")
    return book

def main():
    os.umask(0o077)
    ap=argparse.ArgumentParser(prog="caseweave")
    ap.add_argument("--home",default="~/.local/state/caseweave")
    sub=ap.add_subparsers(dest="cmd",required=True)
    from . import quick
    quick.add_parser(sub)
    for name in ("add","mcp"):
        a=sub.add_parser(name)
        a.add_argument("project")
        if name=="add": a.add_argument("root")
    workspace=sub.add_parser("workspace",help="停用或恢复自动注册项目的 DSH 多项目入口，保留账本")
    workspace.add_argument("action", choices=("disable", "enable"))
    workspace.add_argument("project")
    asset=sub.add_parser("asset",help="本人管理本项目可引用的外部只读目录")
    actions=asset.add_subparsers(dest="action",required=True)
    for action in ("grant","revoke","list"):
        item=actions.add_parser(action)
        item.add_argument("project")
        if action!="list": item.add_argument("alias")
        if action=="grant": item.add_argument("directory")
    for name in ("web","demo"):
        sub.add_parser(name).add_argument("--port",type=int,default=8731)
    cfg=sub.add_parser("config")
    cfg.add_argument("project")
    cfg.add_argument("--windows",action="store_true",help="Windows DSH → WSL")
    sub.add_parser("backfill-d2", help="离线补建 D2，不调用模型").add_argument("investigation")
    report=sub.add_parser("report",help="离线核对 DSH 轨迹、调查及 D2 导出")
    for field in ("session","investigation","review"):
        report.add_argument(field)
    sub.add_parser("doctor",help="只读检查账本及当前客户端路径").add_argument("--project")
    delivery=sub.add_parser("delivery",help="只读导出调查、复审、未验收草稿及费用 JSON")
    delivery.add_argument("investigation", help="完整调查 ID")
    delivery.add_argument("--project",help="核对项目")
    x=sub.add_parser("recover")
    x.add_argument("ticket")
    x.add_argument("--attempt",type=int,default=1,help="确认已停止的调用编号")
    x.add_argument("--confirmed-stopped",action="store_true",required=True)
    a=ap.parse_args()
    if a.cmd in ("web","demo"):
        from .web import serve
        if a.cmd=="demo":
            with tempfile.TemporaryDirectory() as d:
                serve(seed(Path(d).resolve()),a.port,True)
        else:
            serve(Book(a.home),a.port)
        return
    if a.cmd=="delivery":
        import sqlite3
        from .delivery import export
        try:
            print(json.dumps(export(a.home,a.investigation,a.project),ensure_ascii=False,indent=2))
        except (OSError, sqlite3.Error, KeyError, TypeError, ValueError):
            ap.error("无法导出。请核对账本路径、项目、完整调查 ID 和复审关联。")
        return
    if a.cmd=="report":
        from .report import run
        import zipfile
        try:
            print(json.dumps(run(a.session,a.investigation,a.review),ensure_ascii=False,indent=2))
        except (OSError, KeyError, TypeError, AttributeError, ValueError, RuntimeError, zipfile.BadZipFile):
            ap.error("无法核对导出。请依次提供 DSH v4 ZIP、调查 JSON、对应的已完成 D2 JSON，并核对回传与摘要。")
        return
    if a.cmd=="doctor":
        from .status import inspect
        result=inspect(dict(home=a.home,limit=int(os.environ.get("CASEWEAVE_CENTS",30000)),
                            path=os.pathsep.join(os.get_exec_path())),project=a.project)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        if result["status"]!="ok":
            raise SystemExit(1)
        return
    book=Book(a.home)
    if a.cmd=="workspace":
        from .routing import manage_workspace
        try:
            manage_workspace(book, a.project, a.action == "enable")
        except ValueError as exc:
            ap.error(str(exc))
        return
    if a.cmd=="asset":
        from .assets import manage
        try:
            result=manage(book,a.action,a.project,getattr(a,"alias",None),getattr(a,"directory",None))
        except (OSError, ValueError, RuntimeError) as exc:
            ap.error(str(exc))
        if result is not None:
            print(json.dumps(result,ensure_ascii=False,indent=2))
        return
    if a.cmd=="review":
        try:
            quick.run(book,a)
        except (ValueError, EOFError) as exc:
            ap.error(str(exc) or "终端输入中断")
        return
    if a.cmd=="add":
        book.register(a.project,a.root)
        print("DSH stdio command:",sys.executable)
        print("args:",["-I","-m","caseweave","--home",str(book.home),"mcp",a.project])
    elif a.cmd=="config":
        root=book.root(valid(a.project))
        args=["-I","-m","caseweave","--home",str(book.home),"mcp",a.project]
        command=sys.executable
        if a.windows:
            distro=os.environ.get("WSL_DISTRO_NAME")
            if not distro:
                ap.error("请在目标 WSL 发行版中运行")
            args=["-d",distro,"--cd",str(root),"--exec",command,*args]
            command=r"C:\Windows\System32\wsl.exe"
        import hashlib
        name="cw_"+a.project.replace(".","_")[:18]+"_"+hashlib.sha256(a.project.encode()).hexdigest()[:8]
        print(json.dumps(dict(id=name,name="@deepseek-ai/dsh-mcp-client",
                              config=dict(serverName=name,transport="stdio",command=command,args=args)),
                         ensure_ascii=False,indent=2))
    elif a.cmd=="backfill-d2":
        from .flow import backfill
        try:
            print(json.dumps(backfill(book, a.investigation), ensure_ascii=False, indent=2))
        except (ValueError, KeyError, TypeError) as exc:
            ap.error(str(exc))
    elif a.cmd=="recover":
        book.finish(a.ticket,"人工确认执行已中断，需对账。",error=True,attempt=a.attempt,category="interrupted")
    else:
        from .agents import serve_mcp
        serve_mcp(book,valid(a.project))

if __name__=="__main__":
    main()
