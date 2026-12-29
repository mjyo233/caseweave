"""Run the checked-out DSH plugin against a private snapshot of a reviewed R20."""
import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [str(HERE), str(REPO)]
from launcher import launch, require, run, wpath
from caseweave import delivery, dsh, handoff
from caseweave.core import Book, valid
from caseweave.status import VERSION


def snapshot(db, dest, args):
    require(db.is_file(), '原账本不存在')
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True)) as src:
        src.execute('PRAGMA trusted_schema=OFF')
        src.execute('BEGIN')
        require(src.execute('SELECT name FROM projects').fetchall() == [('r20',)], '需要独立 R20 账本')
        with closing(sqlite3.connect(dest)) as c:
            src.backup(c)
    with closing(sqlite3.connect(dest)) as c:
        c.row_factory = sqlite3.Row
        require(c.execute('PRAGMA quick_check').fetchone()[0] == 'ok', '账本副本损坏')
        root = Path(c.execute('SELECT root FROM projects').fetchone()[0])
        require(root.parent != root and root.is_dir() and root.resolve() == root
                and not dest.is_relative_to(root), '原工作区不匹配')
        rows = c.execute("""SELECT r.id FROM requests r JOIN packets p ON r.id=p.id
                          WHERE r.project='r20' AND r.issue=? AND p.kind='investigation'""",
                         (valid(args.issue),)).fetchall()
        require(len(rows) == 1, '须精确匹配一份调查')
        key = rows[0][0]
        saved = delivery.read(c, key, 'r20')
        require(saved['status'] == 'reviewed_with_gaps' and saved['draft_id'] == args.draft
                and len(saved['errors']) >= 2 and saved['report'] and saved['review'],
                '需要已有复审答复、指定未验收草稿和多次拒绝记录，停止启动')
        state = handoff.metadata(c, key)
        require(len(state['sources']) == args.sources and state['revision'] == args.revision,
                '原证据数或版本不符')
        ticket = Book.get(c, saved['ticket'], 'r20')
        dsh.inspect(Book, c, ticket, dict(project='r20', root=str(root)))
        return root, saved


def main():
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    ap.add_argument('run')
    ap.add_argument('issue')
    for flag in ('sources', 'revision', 'draft'):
        ap.add_argument('--'+flag, type=int, required=True)
    ap.add_argument('--linux', action='store_true')
    ap.add_argument('--prepare-only', action='store_true')
    args = ap.parse_args()
    require(re.fullmatch(r'r20-[A-Za-z0-9_-]+', args.run), '请指定原 R20 目录名')
    parent = (Path.home()/'.local/state/caseweave-bench').resolve()
    db = parent/args.run/'state/cases.sqlite3'
    require(db.resolve(strict=True) == db, '原账本不得为符号链接')
    home = Path(tempfile.mkdtemp(prefix='verify-delivery-', dir=parent))
    try:
        root, saved = snapshot(db, home/'cases.sqlite3', args)
    except Exception:
        shutil.rmtree(home)
        raise
    host = root.parent/('host-'+home.name)
    project = str(root) if args.linux else wpath(root)
    cmd = [sys.executable, '-I', '-X', 'utf8', str(REPO/'integrations/dsh/prepare.py')]
    # Persist the zero cap in this Host profile even if the month changes.
    os.environ['CASEWEAVE_CENTS'] = '0'
    run(cmd+['--home', str(home), '--output', str(host), '--all-projects', '--hard-budget', '--registered-only']
        + ([] if args.linux else ['--windows']))
    profile, = home.glob('host-*.json')
    config = json.loads(profile.read_text(encoding='utf8'))
    require(config['limit'] == 0 and not config['soft_budget'], '测试预算应为硬上限零')

    def probe(op, **kwargs):
        msg = dict(session=home.name, workspace=project, op=op, args=kwargs)
        return json.loads(run(cmd+['--bridge', str(profile)], input=json.dumps(msg)+'\n', timeout=30))

    status = probe('status')
    require(status.get('version') == VERSION and status.get('project') == 'r20'
            and status.get('status') == 'ok' and status['budget']['limit'] == 0, 'Host 预检失败')
    state = probe('start', issue=args.issue)
    require(state.get('pause_revision') and state.get('evidence_count') == args.sources
            and state.get('revision') == args.revision, '未暂停自动修订')
    result = probe('delivery')
    require(all(result.get(k) == saved[k] for k in ('ticket','issue','status','draft_id','draft_accepted'))
            and {'report','review','draft','errors'} <= set(result['available']), '交付预检失败')
    patch = host/'live.patch.yml'
    patchfile = str(patch) if args.linux else wpath(patch)
    print('Caseweave', VERSION, '桥接预检通过，独立副本', home, '高级模型预算为零')
    print('D2', saved['ticket'], saved['status'], '未验收草稿', args.draft, '拒绝记录', len(saved['errors']))
    print('打开原工作区', project, '并新建会话。')
    print('dsh web --patch "'+patchfile+'"', flush=True)
    if not args.prepare_only:
        return launch(root, patchfile, args.linux)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as error:
        sys.exit(str(error))
