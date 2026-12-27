"""Offline paired-record audit for successful D2 exports, with no client calls."""
import argparse
from collections import Counter
from io import BytesIO
import json
from pathlib import Path
import zipfile

from corpus import INDEX, digest, need, read


def records(files, family, selected=None):
    """Return anomaly keys, matching stages and unique joined keys in the field window."""
    def rows(name):
        for i, line in enumerate(files[name].decode().splitlines(), 1):
            if selected is None or (name, i) in selected:
                yield line

    left, right, anomalies = Counter(), Counter(), set()
    if family == "Delta":
        for ext in [".1", ""]:
            for line in rows("incident/w21/access" + ext):
                _, _, trace, endpoint, _, _, mark = line.split()
                key = (*endpoint.split("/"), trace[-8:])
                left[key] += 1
                if mark == "ui=grey":
                    anomalies.add(key)
        for line in rows("incident/w21/trace.tsv"):
            token, node, suffix, *_ = line.split()
            if token != "token":
                right[node, token, suffix] += 1
    elif family == "Harbor":
        for ext in [".1", ""]:
            for line in rows("east/sink" + ext + ".log"):
                key, mark, _ = line.split()
                left[key] += 1
                if mark == "stale":
                    anomalies.add(key)
        for line in rows("east/bridge.log"):
            right[line.split()[0]] += 1
    elif family == "Mosaic":
        for ext in [".1", ""]:
            for line in rows("runs/b17/audit" + ext + ".log"):
                port, job, _, _, ok = line.split(",")
                left[port, job] += 1
                if ok == "0":
                    anomalies.add((port, job))
        for line in rows("runs/b17/acquire.log"):
            port, job, *_ = line.split(",")
            right[port, job] += 1
    else:
        raise ValueError("未定义关联口径 " + family)
    pairs = {k for k in anomalies if left[k] == right[k] == 1}
    return anomalies, pairs


def audit(z):
    def load(name):
        return json.loads(z.read(name + ".json"))
    meta, review, usage = load("run"), load("review"), load("usage")
    case = meta["case"]
    family, expected, *_ = INDEX[case]
    need(meta["archive_sha256"] == expected and meta["order"] == "D2"
         and usage["D2"]["status"] == "ok", "只接收匹配的成功 D2")
    manifest, files = read(case)
    for name, sha in meta["input_sha256"].items():
        need(digest(z.read(name)) == sha, "input mismatch: " + name)
    need(digest(z.read("D2.prompt.txt")) == review["prompt_sha256"], "prompt mismatch")
    need(digest(z.read("D2.answer.txt")) == meta["output_sha256"]["D2.answer.txt"],
         "answer mismatch")
    refs = load("ds-refs")
    need(review["selected"] == list(range(1, len(refs)+1)), "D2 引用不完整")
    chosen = set()
    for ref in refs:
        n, a, b = ref["file"], ref["start"], ref["end"]
        need(n in manifest and 1 <= a <= b, "invalid range")
        content = files[n].decode().splitlines()
        need(b <= len(content) and any(ref["anchor"] in x for x in content[a-1:b]),
             "invalid anchor")
        chosen.update((n, i) for i in range(a,b+1))
    all_bad, all_pairs = records(files, family)
    bad, pairs = records(files, family, chosen)
    linked = len(pairs & all_pairs)
    return dict(case=case, family=family, anomaly_keys=len(all_bad),
                joinable=len(all_pairs), cited_anomaly_keys=len(bad), cited_pairs=linked,
                fraction=linked/len(all_pairs) if all_pairs else None,
                ds_observed=usage["DS"]["audit"]["fields"]["total"]["observed"],
                ds_total=usage["DS"]["total"], codex_total=usage["D2"]["total"],
                reasoning=usage["D2"]["reasoning"])


def reports(path):
    with zipfile.ZipFile(path) as z:
        if "batch.json" not in z.namelist():
            yield audit(z)
            return
        for name in z.namelist():
            if name.endswith(".zip"):
                with zipfile.ZipFile(BytesIO(z.read(name))) as child:
                    if "D2.answer.txt" not in child.namelist():
                        yield dict(file=name, status="missing D2 answer")
                    else:
                        yield audit(child)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exports", type=Path, nargs="+")
    for path in parser.parse_args().exports:
        for row in reports(path):
            print(json.dumps(row, ensure_ascii=False))
