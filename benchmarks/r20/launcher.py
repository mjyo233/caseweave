"""R20 launcher. The fixture and the selected Caseweave runtime are independent."""
import argparse
from contextlib import closing
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile

VERSIONS = {
    "0.4.1": "042386acb083bf2f018ce071e41812c55c72e238",
    "0.4.2": "9feed77511f56bada0305f0f409107482cd5316b",
}
BLOB = "9dac3ba5a9736332847905454f29c9b04d8df54c"
DIGEST = "030d9c9d08879819d4b6aee2d04307c8c399e92f2bb5792f4ea0a1401d7edc54"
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


def checkout(repo, dest, rev):
    git = ['git', '--no-replace-objects', '-C', str(repo)]
    if subprocess.run(git + ['cat-file', '-e', rev+'^{commit}'], stderr=subprocess.DEVNULL).returncode:
        subprocess.run(git + ['fetch', '--no-tags', 'origin', rev], check=True)
    files = run(git + ['ls-tree', '-r', '--name-only', rev, '--', 'caseweave',
                       'integrations/dsh/prepare.py', 'integrations/dsh/live.mjs'])
    for name in files.splitlines():
        require(not name.startswith('/') and '..' not in Path(name).parts, '非法路径')
        f = dest / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(subprocess.check_output(git + ['cat-file', 'blob', rev+':'+name]))
    return dest / 'integrations/dsh/prepare.py'


def seed(repo, base, linux):
    raw = subprocess.check_output(['git','-C',str(repo),'cat-file','blob',BLOB])
    require(hashlib.sha256(raw).hexdigest() == DIGEST, 'R20.zip 完整性校验失败')
    if linux:
        out = base / 'lab'
    else:
        parent = os.getenv('R20_PARENT')
        if not parent:
            win = run([PS, '-NoProfile', '-NonInteractive', '-Command',
                       '[Console]::OutputEncoding=[Text.Encoding]::UTF8; [Console]::Write($env:LOCALAPPDATA)'],
                      cwd='/mnt/c')
            parent = run(['/usr/bin/wslpath', '-u', win])
        require(re.match(r'^/mnt/[a-z]/', parent), '请设置 R20_PARENT 指向 Windows 盘上的私有目录')
        out = Path(tempfile.mkdtemp(prefix='CW-R20-', dir=parent)).resolve()
    root = out / 'IVI-8421'
    root.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        manifest = json.loads(z.read('manifest.json'))
        require(len(manifest) == 82, '材料清单不全')
        for name, digest in manifest.items():
            require('..' not in Path(name).parts and not Path(name).is_absolute(), '材料路径错误')
            dst = root / name
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(z.read('blind/'+name))
            require(hashlib.sha256(dst.read_bytes()).hexdigest() == digest, '校验失败 '+name)
    return root


def inspect_existing(home, args, backup=None):
    """No schema initialization, binding, approval, or recapture of mutable project files."""
    from caseweave import dsh, handoff
    from caseweave.core import Book
    db = home / 'cases.sqlite3'
    require(db.is_file() and not db.is_symlink(), '原账本不存在，禁止新建')
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True)) as c:
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA trusted_schema=OFF')
        c.execute('BEGIN')
        require(c.execute('PRAGMA quick_check').fetchone()[0] == 'ok', '账本校验失败')
        projects = c.execute('SELECT name,root FROM projects').fetchall()
        require(len(projects) == 1 and projects[0]['name'] == 'r20', '仅支持独立 R20 账本')
        root = Path(projects[0]['root'])
        require(root.name == 'IVI-8421' and root.resolve(strict=True) == root and root.is_dir()
                and not root.is_relative_to(home) and not home.is_relative_to(root), '原工作区不匹配')
        rows = c.execute("""SELECT r.id,r.status FROM requests r JOIN packets p ON r.id=p.id
                            WHERE project='r20' AND issue=? AND p.kind='investigation'""",
                         (args.issue,)).fetchall()
        require(len(rows) == 1, '必须精确匹配原调查，禁止新建或猜测')
        key = rows[0][0]
        state = handoff.metadata(c, key)
        require(rows[0]['status'] == 'done' and state['phase'] == 'done', '仅接管已完成调查')
        count = len(state['sources'])
        require(args.expect_sources is None or count == args.expect_sources, '原始证据数不符')
        require(args.expect_revision is None or state['revision'] == args.expect_revision, '调查版本不符')
        ticket = state.get('ticket')
        require(ticket and not state.get('amendment'), '需要原调查已有待审批票')
        row = Book.get(c, ticket, 'r20')
        require(row['status'] == 'pending' and not row['reserve']
                and not c.execute('SELECT 1 FROM review_attempts WHERE ticket=?', (ticket,)).fetchone()
                and not c.execute("SELECT 1 FROM requests WHERE status='running'").fetchone(),
                '票已处理、已预留或有调用正在运行，停止接管')
        card = dsh.inspect(Book, c, row, dict(project='r20',root=str(root)))
        require(card['investigation'] == key, '票号关联不符')
        if backup:
            with closing(sqlite3.connect(backup)) as dest:
                c.backup(dest)
                require(dest.execute('PRAGMA quick_check').fetchone()[0] == 'ok', '备份校验失败')
        return root, dict(investigation=key, revision=state['revision'], sources=count,
                          ticket=ticket, status='pending', sha256=card['digest'],
                          evidence=hashlib.sha256(json.dumps(state,sort_keys=True).encode()).hexdigest())


def setup(args):
    require(sys.version_info >= (3,10), '需要 Python 3.10+')
    if not args.linux:
        require(os.getenv('WSL_DISTRO_NAME') and Path('/usr/bin/wslpath').exists(), '请在 WSL 里执行')
    require(shutil.which('codex'), '请在能使用 codex 的 shell 运行')
    require(int(os.getenv('CASEWEAVE_CENTS','300')) >= 300, '当前额度小于 300 美分，未提高限额')
    os.environ['CASEWEAVE_CENTS'] = '300'
    parent = (Path.home()/'.local/state/caseweave-bench').resolve()
    if args.upgrade is not None:
        require(args.version == '0.4.2' and args.issue and re.fullmatch(r'r20-[A-Za-z0-9_-]+',args.upgrade),
                '升级需指定 0.4.2、原 r20-目录名及 --issue')
        base = parent / args.upgrade
        require(base.resolve(strict=True) == base and (base/'state').resolve(strict=True) == base/'state',
                '请使用原测试目录，拒绝符号链接')
        work = Path(tempfile.mkdtemp(prefix='upgrade-042-',dir=base))
    else:
        require(args.issue is None and args.expect_sources is None and args.expect_revision is None,
                '恢复参数必须配合 --upgrade 使用')
        parent.mkdir(parents=True,exist_ok=True)
        base = work = Path(tempfile.mkdtemp(prefix='r20-', dir=parent))
    home = base / 'state'
    prepare = checkout(args.repo, work/'runtime', VERSIONS[args.version])
    sys.path.insert(0,str(work/'runtime'))
    from caseweave.core import Book
    if args.upgrade:
        root, before = inspect_existing(home, args, work/'before.sqlite3')
        print('原账本备份',work/'before.sqlite3',flush=True)
        host = root.parent / ('host-'+work.name)
    else:
        root = seed(args.repo, base, args.linux)
        Book(home).register('r20',root)
        host = root.parent / 'host'
    project = str(root) if args.linux else wpath(root)
    cmd = [sys.executable,'-I','-X','utf8',str(prepare)]
    old = set(home.glob('host-*.json'))
    subprocess.run(cmd+['--all-projects','--home',str(home),'--output',str(host),
                       '--codex-model','gpt-6-astra','--usd','3']+([] if args.linux else ['--windows']),
                   check=True, stdout=subprocess.PIPE)
    profiles = set(home.glob('host-*.json')) - old
    require(len(profiles) == 1, '新配置不唯一，请关闭旧服务后重试')
    profile = profiles.pop()
    cfg = json.loads(profile.read_text(encoding='utf8'))
    require(cfg['multi'] and cfg['limit']==cfg['reserve']==300 and cfg['models']['codex']=='gpt-6-astra',
            'Host 预检失败')
    modern = args.version == '0.4.2'
    check = dict(op='status' if modern else 'review',session='r20-probe-'+work.name,workspace=project,args={})
    probe = json.loads(run(cmd+['--bridge',str(profile)],input=json.dumps(check)+'\n'))
    if modern:
        require(probe.get('status') == 'ok' and probe['version']==args.version and probe['project']=='r20'
                and probe['clients']['codex'] and probe['budget']['remaining']>=300,
                '请检查工作区、Codex 路径和预算 '+str(probe))
    else:
        require(probe.get('status')=='unbound_session', '工作区映射预检失败 '+str(probe))
    if args.upgrade:
        require(inspect_existing(home,args)==(root,before), '升级期间原调查或冻结简报发生变化，停止启动')
        print('保留原调查、证据和 D2',args.issue,before,flush=True)
        task = f'仅用 Caseweave 恢复已有工单 {args.issue}，打开原 D2 审批卡，不重新调查。工具不可用时停止，不执行命令。'
    else:
        require(not Book(home).overview()['rows'],'新账本应为空')
        print('R20.zip SHA256 OK · 82 files · 0 tickets')
        task = '请用 Caseweave 调查 ISSUE.md 中的问题。'
    patch = host/'live.patch.yml'
    patchfile = str(patch) if args.linux else wpath(patch)
    note = '\n'.join(['Caseweave v'+args.version+' · R20 · 停用旧 Caseweave MCP 及模拟插件',
                      'DSH 打开此根目录 → '+project,'账本 → '+str(home),
                      '审批仅选 Codex · gpt-6-astra · USD 3.00',
                      'dsh web --patch "'+patchfile+'"','新会话 → '+task])
    (work/'start.txt').write_text(note+'\n',encoding='utf8')
    if args.upgrade:
        shutil.copyfile(work/'start.txt',work/'start.new')
        (work/'start.new').replace(base/'start-v042.txt')
    print(note+'\n启动信息 → '+str(work/'start.txt'),flush=True)
    if args.prepare_only:
        return
    return launch(root, patchfile, args.linux)


def launch(root, patchfile, linux):
    if linux:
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
    ap = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    ap.add_argument('--repo',type=Path,default=Path.cwd())
    ap.add_argument('--version',choices=VERSIONS,default='0.4.2')
    ap.add_argument('--linux',action='store_true')
    ap.add_argument('--prepare-only',action='store_true')
    ap.add_argument('--upgrade',metavar='RUN')
    ap.add_argument('--issue')
    ap.add_argument('--expect-sources',type=int)
    ap.add_argument('--expect-revision',type=int)
    try:
        return setup(ap.parse_args())
    except (ValueError,OSError,subprocess.CalledProcessError,KeyError,sqlite3.Error,zipfile.BadZipFile) as err:
        print('R20 setup:',err,file=sys.stderr)
        return 1


if __name__=='__main__':
    sys.exit(main())
