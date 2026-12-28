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


# Only the resulting files are staged. Neither this transform nor the evaluator
# belongs in the DSH project. Keep the launcher self-contained for git show -c.
B_SNAPSHOT = "66eae93feb96036973d400be603f8e592041aefab8a405b36fb3fcd2777008c1"


def derive_b(files):
    """Transform an already verified R20 capture, in memory. No random seed or clock."""
    aliases = dict(T07='T48', T14='T85', T19='T32', T23='T68',
                   T35='T11', T57='T04', T62='T72', T81='T53')
    data = {k: v.decode('utf8') for k, v in files.items()}
    data['ISSUE.md'] += (
        '\n请按采集编号说明哪些现象可以合并处理，哪些仍需保留其他解释。'
        '请给出一个有区分力的下一步台架试验及其预期结果。\n')
    data['platform/logging.txt'] += (
        'Field export only includes slots 2 and 6. Serial numbers are allocated globally;\n'
        'other clients and failed tail assembly may consume numbers between samples.\n'
        'A trace_drop marker is a host recorder gap, independent of the bus monitor.\n')
    data['platform/nq4-host-interface.txt'] += (
        'Power transition recovery permits retransmission of a retired notification.\n'
        'All four words must be preserved on replay. No order across bindings is promised.\n')

    for trip, gap in {'T07': 5, 'T14': 13, 'T19': 7, 'T23': 11, 'T57': 5, 'T62': 3}.items():
        prefix = 'trips/' + trip + '/'
        q, bus, snap, kernel = [prefix+n for n in ('qtrace.log','fabric.csv','snap.txt','dmesg.log')]
        lines = data[q].splitlines()
        arm = max(i for i, line in enumerate(lines) if ' arm q=6 ' in line)
        before, after = lines[:arm], lines[arm:]
        rows = [line.split(',') for line in data[bus].splitlines()]

        # Shift the entire post-resume serial stream, including main-screen jobs.
        # All selected windows stay within a single high word.
        def shift(m):
            return m[1] + hex(int(m[2], 16) + gap)
        after = [re.sub(r'(id=|value=|raw=0x\w+,)(0x[0-9a-f]+)', shift, line) for line in after]
        data[snap] = re.sub(r'(last_arm=|eop=)(0x[0-9a-f]+)', shift, data[snap])
        data[kernel] = re.sub(r'(oldest=)(0x[0-9a-f]+)', shift, data[kernel])
        for row in rows[1:]:
            row[3] = f'0x{int(row[3],16)+gap:08x}'

        if trip in ('T19', 'T57'):
            # Two short-lived empty attachments before the final bind.
            stamp = int(re.search(r'route=(\w+)', after[0])[1],16)
            pos = next(i for i, l in enumerate(before) if ' bind q=2 ' in l and i > len(before)-6)
            base = int(before[pos].split()[0][2:])
            before[pos:pos] = [
                f't={base-285+i*72} {op} q=6 route={stamp+i//2:#x} rc=0'
                for i, op in enumerate(('bind','off','bind','off'))]
            before[-2] = before[-2].replace('route='+hex(stamp), 'route='+hex(stamp+2))
            after = [l.replace('route='+hex(stamp), 'route='+hex(stamp+2)) for l in after]
            rows[1][2] = f'0x{stamp+2:04x}0006'
            if trip == 'T57':
                rows[3][5] = f'0x0090{stamp+2:04x}'
                after[2] = after[2].replace(hex(0x900000+stamp), hex(0x900000+stamp+2))

        if trip in ('T19','T23','T57'):
            retired = [l.split('raw=')[1] for l in before if ' raw=0x639,' in l]
            words = retired[-2 if trip == 'T19' else -1]
            # One shared IRQ drains both records. Preserve ring indices, including
            # every subsequent slot and the independently captured head.
            second = trip == 'T57'
            tick = int(rows[3][0],16) + (38 if second else -71)
            rows.insert(3 + second, [hex(tick & 0xffffffff), 'OUT',
                                    *(f'0x{int(x,16):08x}' for x in words.split(','))])
            rx = after[2]
            pair = [rx.split('raw=')[1], words] if second else [words, rx.split('raw=')[1]]
            t, p = map(int, re.match(r't=(\d+) rx p=(\d+)', rx).groups())
            def bump(m):
                return m[1]+str((int(m[2])+1) % 256)
            tail = [re.sub(r'(rx p=)(\d+)', bump, l) for l in after[3:]]
            tail = [re.sub(r'late=(\d+)', lambda m: 'late='+str(int(m[1])+1), l) for l in tail]
            after = after[:2] + [f't={t+i} rx p={(p+i)%256} raw={w}' for i,w in enumerate(pair)] + tail
            data[snap] = re.sub(r'(cq_head=)(\d+)', bump, data[snap])

        if trip == 'T07':
            # Lose the receive payload and counter samples, not the WB or fence.
            after[1:4] = [after[1].split()[0]+' trace_drop stream=irq,rx,stats']
            after = [l for l in after if ' snapshot q=6 ' not in l]
        data[q] = '\n'.join(before + after)+'\n'
        data[bus] = ''.join(','.join(row)+'\n' for row in rows)

    for old, new in aliases.items():
        data['bench.csv'] = data['bench.csv'].replace(old+',', new+',')
    return {re.sub(r'^trips/(T\d+)/', lambda m: 'trips/'+aliases[m[1]]+'/', k): v.encode('utf8')
            for k,v in data.items()}


def snapshot(files):
    entries = {k: hashlib.sha256(v).hexdigest() for k,v in files.items()}
    return hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()


def materials(repo, variant):
    raw = subprocess.check_output(['git','-C',str(repo),'cat-file','blob',BLOB])
    require(hashlib.sha256(raw).hexdigest() == DIGEST, 'R20.zip 完整性校验失败')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        manifest = json.loads(z.read('manifest.json'))
        require(len(manifest) == 82, '材料清单不全')
        files = {n:z.read('blind/'+n) for n in manifest}
        for n,d in manifest.items():
            require(hashlib.sha256(files[n]).hexdigest()==d, '校验失败 '+n)
    if variant == 'R20B':
        files = derive_b(files)
        require(snapshot(files) == B_SNAPSHOT, 'R20B 派生材料校验失败')
    return files


def write_project(files, root):
    root.mkdir(parents=True)
    for name, data in files.items():
        require('..' not in Path(name).parts and not Path(name).is_absolute(), '材料路径错误')
        dst = root / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        with dst.open('xb') as stream:
            stream.write(data)
        require(dst.read_bytes() == data, '写入校验失败 '+name)


def seed(repo, base, linux, variant):
    files = materials(repo, variant)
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
    write_project(files, root)
    (base/'fixture.json').write_text(json.dumps(dict(variant=variant, snapshot=snapshot(files)))+'\n')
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
    if args.export_only:
        require(not any((args.upgrade,args.issue,args.prepare_only)) and
                args.expect_sources is None and args.expect_revision is None, '独立导出不可与启动或升级参数组合')
        files = materials(args.repo, args.variant)
        write_project(files, args.export_only)
        print(args.variant, len(files), snapshot(files), args.export_only.resolve())
        return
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
        info = base/'fixture.json'
        original = json.loads(info.read_text())['variant'] if info.exists() else 'R20'
        require(original == args.variant, '题目不匹配，请指定原调查的 --variant')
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
        root = seed(args.repo, base, args.linux, args.variant)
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
        print(args.variant, 'SHA256 OK · 82 files · 0 tickets')
        task = '请用 Caseweave 调查 ISSUE.md 中的问题。'
    patch = host/'live.patch.yml'
    patchfile = str(patch) if args.linux else wpath(patch)
    note = '\n'.join(['Caseweave v'+args.version+' · '+args.variant+' · 停用旧 Caseweave MCP 及模拟插件',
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
    ap = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    ap.add_argument('--repo',type=Path,default=Path.cwd())
    ap.add_argument('--variant', choices=('R20','R20B'), default='R20')
    ap.add_argument('--export-only', type=Path, metavar='NEW_DIR', help='仅导出盲测材料，无需模型或 WSL')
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
