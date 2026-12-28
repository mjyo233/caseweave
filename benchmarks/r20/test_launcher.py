"""Offline compatibility check. Run in a clone with both release commits."""
from pathlib import Path
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing

REPO = Path(__file__).resolve().parents[2]
START = REPO/'benchmarks/r20/start.sh'
ISSUE = 'IVI8421-RESUME'


class Launcher(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='r20 offline ')
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.env = dict(os.environ, HOME=tmp.name, PATH=tmp.name+':'+os.environ['PATH'], CASEWEAVE_CENTS='300')
        for exe in ['codex','claude','dsh']:
            f = self.base/exe
            f.write_text('#!/bin/sh\ntouch "$HOME/unexpected"\nexit 1\n')
            f.chmod(0o700)

    def invoke(self,*args,ok=True):
        p = subprocess.run(['bash',str(START),'--linux','--prepare-only',*args],cwd=REPO,
                           env=self.env,text=True,capture_output=True,timeout=30)
        self.assertEqual(p.returncode==0,ok,p.stderr)
        self.assertFalse((self.base/'unexpected').exists())
        return p.stdout

    def test_new(self):
        self.assertIn('v0.4.2',self.invoke())
        self.assertIn('v0.4.1',self.invoke('--version','0.4.1'))
        self.invoke('--version','unknown',ok=False)
        self.invoke('--upgrade','r20-missing','--issue',ISSUE,ok=False)

    def test_r20b(self):
        self.assertIn('R20B SHA256 OK', self.invoke('--variant','R20B'))
        run, = (self.base/'.local/state/caseweave-bench').glob('r20-*')
        self.assertEqual(json.loads((run/'fixture.json').read_text())['variant'],'R20B')
        self.assertTrue((run/'lab/IVI-8421/trips/T32/fabric.csv').is_file())
        self.assertFalse((run/'lab/IVI-8421/fixture.json').exists())
        self.invoke('--upgrade',run.name,'--issue',ISSUE,ok=False)
        self.assertFalse(list(run.glob('upgrade-*')))

    def test_upgrade(self):
        self.invoke('--version','0.4.1')
        run, = (self.base/'.local/state/caseweave-bench').glob('r20-*')
        home = run/'state'
        root = run/'lab/IVI-8421'
        # Use the original v0.4.1 code, not the current checkout, to create the ledger.
        subprocess.run([sys.executable,'-I','-c',"""
import sys
sys.path.insert(0,sys.argv[1])
sys.path.append(sys.argv[2])
from test_flow import OBS,TRACE,CHALLENGE,FINAL
from caseweave import flow
from caseweave.core import Book
from pathlib import Path
b=Book(sys.argv[3])
issue=sys.argv[4]
root=b.root('r20')
(root/'trial.csv').write_text('time=0x10\\ntime=0.5\\n')
(root/'extra').write_text(''.join('sample %d\\n'%i for i in range(69)))
flow.start(b,'r20',issue,'Timing?')
items=[dict(file='extra',start=i,end=i,anchor='sample') for i in range(1,70)]
for rev,data in enumerate([OBS,dict(sources=items),dict(note='a'),dict(note='b'),TRACE,CHALLENGE,FINAL]):
    r=flow.advance(b,'r20',issue,rev,data)
    assert r['accepted'],r
assert r['ticket']
""",str(run/'runtime'),str(REPO/'tests'),str(home),ISSUE],check=True,env=self.env)
        (root/'extra').unlink()  # The receipt must be reproducible from snapshots alone.
        db = home/'cases.sqlite3'
        original = db.read_bytes()
        args = ['--upgrade',run.name,'--issue',ISSUE,'--expect-revision','7','--expect-sources','71']
        self.invoke(*args[:-1],'70',ok=False)
        self.invoke(*args,'--issue','OTHER',ok=False)
        self.invoke(*args,'--version','0.4.1',ok=False)
        self.assertEqual(original,db.read_bytes())
        first = self.invoke(*args)
        self.assertIn('pending',first)
        self.assertEqual(original,db.read_bytes())
        backup, = run.glob('upgrade-042-*/before.sqlite3')
        with closing(sqlite3.connect(backup)) as c:
            ticket, = c.execute("SELECT id FROM requests WHERE status='pending'").fetchone()
            self.assertIn(ticket,first)
        self.assertIn(ticket,self.invoke(*args))
        self.assertEqual(original,db.read_bytes())
        profile, = [p for p in home.glob('host-*.json') if json.loads(p.read_text()).get('version')
                    and json.loads(p.read_text())['output'] in (run/'start-v042.txt').read_text()]
        cfg = json.loads(profile.read_text())
        runtime = run/Path(cfg['output']).name.removeprefix('host-')/'runtime'
        def call(op,args):
            return json.loads(subprocess.check_output(
                [sys.executable,'-I',str(runtime/'integrations/dsh/prepare.py'),'--bridge',str(profile)],
                env=self.env,input=json.dumps(dict(workspace=str(root),session='new-chat',op=op,args=args)),text=True))
        self.assertEqual(call('status',{})['binding'],'unbound')
        result = call('start',dict(issue=ISSUE))
        self.assertEqual((result['revision'],result['evidence_count'],result['ticket']),(7,71,ticket))
        self.assertEqual(call('status',{})['review'],'pending')
        # EOF instead of an approval must leave the original ticket pending.
        preview, cancel = map(json.loads, subprocess.check_output(
            [sys.executable,'-I',str(runtime/'integrations/dsh/prepare.py'),'--bridge',str(profile)],
            env=self.env,input=json.dumps(dict(workspace=str(root),session='new-chat',op='review',args={}))
            +'\n',text=True,timeout=10).splitlines())
        self.assertEqual(preview['status'],'preview')
        self.assertEqual(preview['offers']['codex'],dict(model='gpt-6-astra',cents=300))
        self.assertEqual((cancel['status'],cancel['ticket']),('cancel',ticket))
        self.assertEqual(call('status',{})['review'],'pending')
        self.assertFalse((self.base/'unexpected').exists())
        with closing(sqlite3.connect(db)) as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM requests').fetchone()[0],2)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM review_attempts').fetchone()[0],0)
            c.execute("UPDATE requests SET status='running' WHERE id=?",(ticket,))
            c.commit()
        self.invoke(*args,ok=False)


if __name__ == '__main__':
    unittest.main()
