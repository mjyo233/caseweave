import json
from pathlib import Path
import tempfile
import unittest

from lab import nova
import exact


class Numbers(unittest.TestCase):
    def calc(self, op, a, b):
        args = [[1, 1, a], [1, 2, b]]
        return nova.review.compute(dict(op=op, args=args), {(1,1):a, (1,2):b})["result"]

    def test_exact(self):
        for op, a, b, expected in [
            ("add","0.1","0.2","0.3"),("sub","-0xA","+2",-12),
            ("add","1/3","2/3",1),("mul","-1/3","2.00","-2/3"),
            ("ratio","1","8","0.125"),("eq","1/2",".5",True),
            ("add","-0.00000000000000000001","0","-0.00000000000000000001"),
            ("and","0xff","0x0f",15),("lt","-1","-0.1",True),
        ]:
            self.assertEqual(self.calc(op,a,b),expected)
        self.assertEqual(nova.chain.expression(
            ["mul",["ratio",[1,1,"1"],[1,1,"3"]],[1,1,"3"]],
            {(1,1):"1 and 3"},None,None),1)

    def test_prompt_compatibility(self):
        checks = [dict(args=[[1,1,"15"],[1,1,"2"]], result=17)]
        self.assertEqual(nova.review.rules(checks), nova.review.RULES)
        checks[0]["args"][0][2] = "15.0"
        self.assertIn("精确字符串", nova.review.rules(checks))

    def test_invalid(self):
        for line, token in [("1/2","2"),("1/2","1"),("-3.25","3.25"),
                            ("2e-3","-3"),("0.5","0"),("v1.0","1.0"),
                            ("1/0","1/0"),("1.23","1.2"),("0xabc","0xab")]:
            with self.assertRaises(ValueError):
                exact.literal(token,line)
        for args in [("ratio","1","0"),("xor","0.1","1"),("mul","9"*20,"9"*20)]:
            with self.assertRaises(ValueError):
                self.calc(*args)

    def test_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"data").write_text("p=0.1 q=0.2")
            refs = [dict(file="data",start=1,end=1)]
            ok = dict(op="add",args=[[1,1,"0.1"],[1,1,"0.2"]])
            plan = dict(pivots=[dict(question="q",if_false="r",refs=[1])],
                        checks=[ok,dict(op="add",args=[[2,1,"secret"],[1,1,"0.1"]]),ok])
            raw,audit = nova.review.compile_packet(root,refs,plan,"issue",all_refs=True)
            self.assertEqual([c.get("result") for c in audit["checks"]],["0.3",None,"0.3"])
            self.assertNotIn("secret",raw)
            self.assertEqual(json.loads(raw)["calculations"][1]["index"],2)
            self.assertEqual(len(audit["warnings"]),1)
            plan["checks"] = [dict(op="add",args=[["secret",1,"1"],[1,1,"2"]])]
            raw, _ = nova.review.compile_packet(root,refs,plan,"issue",all_refs=True)
            self.assertNotIn("secret", raw)
            self.assertIn("skipped", raw)
