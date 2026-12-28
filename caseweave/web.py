import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def execute(book,key):
    from .agents import execute as run
    run(book,key)

ASSETS={"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),"/app.css":("app.css","text/css")}

def handler(book,token,demo):
    class API(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def send(self,code,body,typ="application/json"):
            if not isinstance(body,bytes):
                body=json.dumps(body,ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type",typ+"; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.send_header("Content-Length",str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path in ASSETS:
                name,typ=ASSETS[self.path]
                self.send(200,Path(__file__).with_name(name).read_bytes(),typ)
            else:
                self.send(404,{})

        def do_POST(self):
            if (self.path!="/api" or self.headers.get("Host")!=f"127.0.0.1:{self.server.server_port}"
                or not secrets.compare_digest(self.headers.get("Authorization","").encode(),("Bearer "+token).encode())):
                return self.send(403,{"error":"请使用启动时的完整链接"})
            try:
                n=int(self.headers.get("Content-Length","0"))
                if not 0<n<20000: raise ValueError("请求长度异常")
                req=json.loads(self.rfile.read(n))
                action=req["action"]
                key=req.get("id")
                if action=="list":
                    return self.send(200,dict(**book.overview(),demo=demo))
                if action=="draft" and req.get("profile"):
                    project=req["project"]
                    key=book.propose(project,str(book.root(project)),req["issue"],req["question"],[],
                                     mode=req["mode"],inputs=req["inputs"],manual=True,
                                     profile=req["profile"],base=req.get("base",""),parent=req.get("parent",""))
                elif action=="draft":
                    key=book.manual(req["project"],req["issue"],req["question"],req["mode"],req["inputs"],req.get("parent",""))
                elif action!="detail":
                    book.decide(key,action,req.get("amount",0),req.get("note",""),req.get("scope","brief"),req.get("model",""),
                                settle_number=req.get("attempt"))
                    if action in ("codex","claude"):
                        if demo:
                            reply="[离线演示] 这是模拟答复。请对照输入检查最关键的假设，并追加验证记录。"
                            if book.detail(key)["packet"]:
                                reply=json.dumps(dict(answer=reply,followups=[dict(task="核对对象标识",reason="避免错误关联",stop="找到共同标识或确认缺失")]),ensure_ascii=False)
                            packet=book.detail(key)["packet"]
                            if packet.get("kind")=="d2":
                                reply=json.dumps(dict(json.loads(reply),verdicts=[
                                    dict(id=i+1,status="unknown",refs=[],reason="模拟答复，需核对原文") for i in range(packet["pivot_count"])]),ensure_ascii=False)
                            book.finish(key,reply,"demo-"+key if req.get("scope")=="workspace" else "","模拟调用，未使用 API")
                        else:
                            threading.Thread(target=execute,args=(book,key),daemon=True).start()
                item = book.detail(key)
                if item["packet"].get("kind") == "investigation" and item["status"] == "done":
                    from .delivery import export
                    item["delivery"] = export(book.home, key, item["project"])
                self.send(200,item)
            except (ValueError,KeyError,TypeError,AttributeError) as e:
                self.send(400,{"error":str(e)})
    return API

def serve(book,port,demo=False):
    token=secrets.token_urlsafe(32)
    with ThreadingHTTPServer(("127.0.0.1",port),handler(book,token,demo)) as server:
        print(f"http://127.0.0.1:{server.server_port}/#{token}",flush=True)
        try: server.serve_forever()
        except KeyboardInterrupt: pass
