"""Offline evaluator only. Never stage this file in a model workspace."""
import csv
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

if __package__:
    from . import launcher
else:
    import launcher

REPO = Path(__file__).resolve().parents[2]


def field(text, key):
    return int(re.search(r'\b'+key+r'=(0x[\da-f]+|\d+)', text)[1], 0)


def words(line):
    return tuple(int(v,16) for v in line.split('raw=')[1].split(','))


class Variant(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = launcher.materials(REPO, 'R20B')

    def test_reproducible_and_isolated(self):
        baseline = launcher.materials(REPO, 'R20')
        self.assertEqual(launcher.snapshot(baseline),
                         '7cf96bde310703b2b437183ff3b949f787109893f1fac4c19e863ef0d0890e39')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)/'项目 A'
            args = [sys.executable,'-I',str(Path(launcher.__file__).resolve()),'--repo',str(REPO),
                    '--variant','R20B','--export-only',str(root)]
            subprocess.run(args, check=True, capture_output=True)
            self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)
            self.assertEqual({f.relative_to(root).as_posix(): f.read_bytes()
                              for f in root.rglob('*') if f.is_file()}, self.files)
            self.assertEqual(len(self.files),82)
            def normalize(paths):
                return sorted(re.sub('trips/T[0-9]+/', 'trips/*/', k) for k in paths)
            self.assertEqual(normalize(self.files),normalize(baseline))
            self.assertEqual(list(root.parent.iterdir()), [root])

    def test_cross_capture(self):
        bench = list(csv.DictReader(self.files['bench.csv'].decode().splitlines()))
        self.assertEqual(len(bench),8)
        seen = {}
        for run in bench:
            key = run['trip']
            with self.subTest(key=key):
                seen[key] = self.inspect_trip(key, run, self.files)
        # (current route minus observed route, positions of retired notifications)
        self.assertEqual(seen, {'T85':(1,[]), 'T32':(3,[0]), 'T04':(0,[1]), 'T68':(0,[0]),
                                'T11':(0,[]), 'T72':(0,[]), 'T48':'gap', 'T53':'legacy'})

    def inspect_trip(self, key, run, files):
        def read(name):
            return files['trips/'+key+'/'+name].decode()
        meta, snap, log = map(read, ('meta.txt','snap.txt','qtrace.log'))
        self.assertEqual(meta.split()[0], snap.split()[0])
        pending = int(run['flip_ms']) > 400
        self.assertEqual(field(snap,'driver_pending'),pending)
        self.assertEqual(field(snap,'out_fence_157'),not pending)
        if run['monitor']=='off':
            self.assertEqual(run['kmd'],'rc69')
            self.assertNotIn('trips/'+key+'/fabric.csv',files)
            return 'legacy'
        lines = log.splitlines()
        start = max(i for i,l in enumerate(lines) if ' arm q=6 ' in l)
        arm = lines[start]
        route, serial = field(arm,'route'), field(arm,'id')
        self.assertEqual(route,field([l for l in lines if ' bind q=6 ' in l][-1],'route'))
        self.assertEqual(field(snap,'last_arm'),serial)
        self.assertEqual(field(snap,'eop'),serial)
        self.assertEqual(field(snap,'wb_addr'),field(arm,'wb'))
        if pending:
            self.assertEqual(field(read('dmesg.log'),'oldest'),serial)
            self.assertGreaterEqual(field(snap,'boottime_ns')//1000-field(arm,'t'),400000)
        rows = list(csv.DictReader(read('fabric.csv').splitlines()))
        ticks = [(int(r['tick'],16)-field(meta,'anchor_tick')) % 2**32 for r in rows]
        self.assertEqual(ticks, sorted(set(ticks)))
        def time(i):
            return field(meta,'anchor_boot_us')+ticks[i]/19.2
        def payload(r):
            return tuple(int(r[k],16) for k in 'abcd' if r[k])
        lo, hi = serial & 0xffffffff, serial >> 32
        self.assertEqual([r['tap'] for r in rows[:2]],['IN','WB'])
        self.assertEqual(payload(rows[0]),(route<<16|6,lo,hi,field(arm,'n')))
        self.assertEqual(payload(rows[1]),(field(arm,'wb')-field(meta,'wb_base'),lo,hi))
        self.assertLessEqual(field(arm,'t'),time(0))
        self.assertLess(time(1),field(snap,'boottime_ns')/1000)
        tail = lines[start:]
        for line in tail:
            if ' arm q=2 ' in line:
                main = field(line,'id')
                self.assertGreater(main,serial)
                self.assertIn(f'raw=0x239,{main & 0xffffffff:#x},{main>>32:#x},',log)
        other = next(r for r in rows if r['tap']=='IN' and payload(r)[0]&255==2)
        self.assertEqual(payload(other)[1] | (payload(other)[2]<<32),
                         field(next(l for l in tail if ' arm q=2 ' in l),'id'))
        outs = [(i,payload(r)) for i,r in enumerate(rows) if r['tap']=='OUT' and payload(r)[0]==0x639]
        rx = [l for l in tail if ' raw=0x639,' in l]
        self.assertEqual([words(l) for l in rx],[w for _,w in outs])
        if run['monitor']=='partial':
            self.assertFalse(outs)
            self.assertIn('trace_drop',log)
            self.assertFalse(any('late=' in l for l in tail))
            self.assertGreater(field(snap,'monitor_lost'),0)
            return 'gap'
        irq = field(next(l for l in tail if ' irq ' in l),'t')
        earlier = {words(l) for l in lines[:start] if ' raw=0x639,' in l}
        replay, current = [], []
        for idx,(i,w) in enumerate(outs):
            self.assertLessEqual(time(i),irq)
            if w[1:3]==(lo,hi):
                current.append(route-(w[3]&0xffff))
            else:
                self.assertIn(w,earlier)
                replay.append(idx)
        self.assertEqual(len(current),1)
        self.assertEqual(bool(current[0]),pending)
        stats = [l for l in lines if ' stats q=6 ' in l][-2:]
        self.assertEqual(field(stats[1],'late')-field(stats[0],'late'),len(replay)+pending)
        self.assertEqual(field(stats[1],'complete')-field(stats[0],'complete'),int(not pending))
        indices = [field(l,'p') for l in tail if ' rx p=' in l]
        self.assertEqual(indices,[(indices[0]+i)%256 for i in range(len(indices))])
        self.assertEqual(field(snap,'cq_head'),(indices[-1]+1)%256 if pending else (indices[len(rx)]+1)%256)
        return current[0], replay

    def test_tampered_wire_detected(self):
        files = dict(self.files)
        name = 'trips/T32/fabric.csv'
        files[name] = files[name].replace(b'0x009001ad', b'0x009001b0',1)
        with self.assertRaises(AssertionError):
            self.inspect_trip('T32',dict(flip_ms='477',monitor='full'),files)


if __name__=='__main__':
    unittest.main()
