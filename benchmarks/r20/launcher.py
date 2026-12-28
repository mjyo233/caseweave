"""R20. Python 3.10+, stdlib. Run this zip with python3 -I from WSL."""
import argparse, hashlib, json, os, shutil, sqlite3, subprocess, sys, tempfile, zipfile
from pathlib import Path

REV='042386acb083bf2f018ce071e41812c55c72e238'
PS='/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe'
def require(ok,msg):
    if not ok: raise ValueError(msg)
def run(args,**kw):
    return subprocess.check_output(args, text=True, encoding='utf-8',**kw).strip()
def wpath(root):
    raw=run(['/usr/bin/wslpath','-w',str(root)])
    require(run(['/usr/bin/wslpath','-u',raw])==str(root),'WSL 路径无法原样往返，请使用 Windows 本地盘。')
    return raw
def shell(script,wd):
    return subprocess.run([PS,'-NoLogo','-NoProfile','-NonInteractive','-Command',script],cwd=wd).returncode
def checkout(repo,dest):
    git=['git','-C',str(repo)]
    require(repo.is_dir(),'未找到 Caseweave，请用 --repo 指定仓库。')
    if subprocess.run(git+['cat-file','-e',REV+'^{commit}'],stderr=subprocess.DEVNULL).returncode:
        subprocess.run(git+['fetch','--no-tags','origin',REV],check=True)
    names=run(git+['ls-tree','-r','--name-only',REV,'--','caseweave','integrations/dsh/prepare.py','integrations/dsh/live.mjs']).splitlines()
    for name in names:
        require(not name.startswith('/') and '..' not in Path(name).parts,'非法路径')
        f=dest/name
        f.parent.mkdir(parents=True,exist_ok=True)
        f.write_bytes(subprocess.check_output(git+['cat-file','blob',REV+':'+name]))
    return dest/'integrations/dsh/prepare.py'
def setup(args):
    require(sys.version_info>=(3,10),'需要 WSL Python 3.10+。')
    require(shutil.which('git'),'未检测到 git。')
    app=Path(sys.argv[0]).resolve()
    if not args.linux:
        require(os.environ.get('WSL_DISTRO_NAME') and Path('/usr/bin/wslpath').exists(),'请在 WSL 里执行。')
        require(app.is_relative_to('/mnt') and len(app.parts[2])==1,'请将压缩包放在 Windows 本地盘，例如 Downloads。')
    client=shutil.which('codex')
    require(client and os.path.isabs(client),'WSL PATH 中找不到 codex。请切到平时使用 Codex 的 WSL shell 后再执行。')
    require(int(os.environ.get('CASEWEAVE_CENTS','300'))>=300,'当前 CASEWEAVE_CENTS 小于 300 美分，已停止，未提高限额。')
    parent=Path.home()/'.local/state/caseweave-bench'
    parent.mkdir(parents=True,exist_ok=True)
    base=Path(tempfile.mkdtemp(prefix='r20-',dir=parent)).resolve()
    prepare=checkout(args.repo.expanduser().resolve(),base/'runtime')
    home=base/'state'
    if args.linux:
        out=base/'lab'
        out.mkdir()
    else:
        out=Path(tempfile.mkdtemp(prefix='CW-R20-',dir=app.parent)).resolve()
    root=out/'IVI-8421'
    root.mkdir()
    with zipfile.ZipFile(app) as z:
        manifest=json.loads(z.read('manifest.json'))
        require(len(manifest)==82,'附件清单不全。')
        for name,digest in manifest.items():
            require('..' not in Path(name).parts and not Path(name).is_absolute(),'附件路径错误。')
            data=z.read('blind/'+name)
            dst=root/name
            dst.parent.mkdir(parents=True,exist_ok=True)
            dst.write_bytes(data)
            require(hashlib.sha256(dst.read_bytes()).hexdigest()==digest, '校验失败 '+name)
    project=str(root) if args.linux else wpath(root)
    cmd=[sys.executable,'-I','-X','utf8',str(prepare)]
    os.environ['CASEWEAVE_CENTS']='300'
    sys.path.insert(0,str(base/'runtime'))
    from caseweave.core import Book
    book=Book(home)
    book.register('r20',root)
    proc=run(cmd+['--all-projects','--home',str(home),'--output',str(out/'host'),'--codex-model','gpt-6-astra','--usd','3']+([] if args.linux else ['--windows']))
    profile=next(home.glob('host-*.json'))
    cfg=json.loads(profile.read_text())
    require(cfg['multi'] and cfg['limit']==cfg['reserve']==300 and cfg['models']['codex']=='gpt-6-astra','Host 预检失败')
    check=dict(op='review',session='r20-probe',workspace=project,args={})
    probe=json.loads(run(cmd+['--bridge',str(profile)],input=json.dumps(check)+'\n'))
    require(probe['status']=='unbound_session','工作区映射预检失败 '+str(probe))
    require(not book.overview()['rows'],'新账本应当为空。')
    patch=out/'host/live.patch.yml'
    patchfile=str(patch) if args.linux else wpath(patch)
    launch='dsh web --patch "'+patchfile+'"'
    note='\n'.join(['Caseweave v0.4.1 · R20 · 82 files · 0 tickets', 'DSH 打开此根目录 → '+project,
                    '账本 → '+str(home),'Codex CLI → '+client,'审批仅选 Codex · gpt-6-astra · USD 3.00',
                    '再次启动时沿用同一补丁，在运行 DSH 的系统执行',launch,
                    '新会话仅发 → 请用 Caseweave 调查 ISSUE.md 中的问题。'])
    (base/'start.txt').write_text(note+'\n',encoding='utf8')
    print(note+'\n启动信息 → '+str(base/'start.txt'),flush=True)
    if not args.web:return
    if args.linux:
        return subprocess.call(['dsh','web','--patch',patchfile],cwd=root)
    code="""$ErrorActionPreference='Stop'
$cli = Get-Command -Name dsh.cmd,dsh.exe,dsh.ps1 -CommandType Application,ExternalScript -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $cli) { Write-Host 'No DSH on Windows PATH'; exit 2 }
& $cli.Source web --patch '""" + patchfile.replace("'","''") + """'
exit $LASTEXITCODE"""
    try:status=shell(code,root)
    except OSError:status=1
    if status:
        print('自动启动未成功。无需重建。请在 Windows 终端执行上面打印的 dsh web --patch 命令。')
    return status

def main():
    os.umask(0o077)
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--repo',type=Path,default=Path.home()/'dev/caseweave')
    ap.add_argument('--web',action='store_true',help='Start DSH Web in foreground. No model is called by setup.')
    ap.add_argument('--linux',action='store_true',help='Use native Linux DSH instead of Windows.')
    args=ap.parse_args()
    try:return setup(args)
    except (ValueError,OSError,subprocess.CalledProcessError,KeyError,zipfile.BadZipFile) as err:
        print('R20 setup:',err,file=sys.stderr)
        return 1
if __name__=='__main__':sys.exit(main())
