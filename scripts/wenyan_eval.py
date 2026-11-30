#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wenyan_eval.py — 一次調用完成「套用改稿＋跑校驗＋只報要緊者」。

省 token 之要：改稿不塞命令參數，校驗不印全表。

用法：
  python3 wenyan_eval.py --set references/03_評測集_v3.jsonl --edits edits.json
  python3 wenyan_eval.py ... --apply     # 達標則寫回評測集
  python3 wenyan_eval.py ... --verbose   # 印全表

edits.json 形如 {"P002": "改後之文", "P003": "..."}，只列欲改之檔位（預設 d2）。

輸出（恆 ≤12 行）：失敗條目、D2 均值、通過筆數、一行判。
"""
import argparse, hashlib, json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
CHECKER = os.path.join(HERE, "04_校驗器_v2.py")
CACHE = os.path.expanduser("~/.cache/wenyan_eval.json")
TARGET = {"d1": 0.75, "d2": 0.80, "d3": 0.85}


def base_verdicts():
    p = os.path.join(HERE, "..", "references", "04_基線_20261201.json")
    try:
        return json.load(open(p, encoding="utf-8")).get("verdicts", {})
    except Exception:
        return {}


def run_check(set_path, rows, verbose=False):
    tmp = "/tmp/_wy_eval.jsonl"
    open(tmp, "w", encoding="utf-8").write("\n".join(json.dumps(r, ensure_ascii=False) for r in rows))
    cur_json = "/tmp/_wy_cur.json"
    p = subprocess.run([sys.executable, CHECKER, "--input", tmp, "--baseline-out", cur_json],
                       capture_output=True, text=True)
    out = p.stdout + p.stderr
    if verbose:
        print(out)
    base = base_verdicts()
    summary, fails = [], []
    for line in out.splitlines():
        if "總筆數" in line or re.match(r"\s+d[123]:", line):
            summary.append(line.strip())
    try:
        cur = json.load(open(cur_json, encoding="utf-8")).get("verdicts", {})
    except Exception:
        cur = {}
    back = [k for k, v in base.items() if v == "pass" and cur.get(k) != "pass"]
    for line in out.splitlines():
        if re.match(r"^[A-Z]\d+\s", line) and line.split()[0] in back:
            fails.append(line[:110])
    return summary, fails


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", required=True)
    ap.add_argument("--edits", required=True)
    ap.add_argument("--level", default="d2")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()

    rows = [json.loads(l) for l in open(a.set, encoding="utf-8") if l.strip()]
    edits = json.load(open(a.edits, encoding="utf-8"))
    key = hashlib.sha1((json.dumps(edits, sort_keys=True, ensure_ascii=False) + a.level).encode()).hexdigest()

    hit = None
    if os.path.exists(CACHE):
        try:
            c = json.load(open(CACHE, encoding="utf-8"))
            hit = c.get(key)
        except Exception:
            hit = None

    applied = 0
    for r in rows:
        if r["id"] in edits:
            r[a.level] = edits[r["id"]]
            applied += 1

    if hit and not a.verbose:
        summary, fails = hit["summary"], hit["fails"]
        note = "（同稿，用前次結果）"
    else:
        summary, fails = run_check(a.set, rows, a.verbose)
        note = ""
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        old = {}
        if os.path.exists(CACHE):
            try:
                old = json.load(open(CACHE, encoding="utf-8"))
            except Exception:
                old = {}
        old[key] = {"summary": summary, "fails": fails}
        json.dump(old, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False)

    print(f"改 {applied} 條{note}")
    for s in summary:
        print(s)
    if fails:
        print("較基線退步：")
        for f in fails[:6]:
            print("  " + f)
    else:
        print("無較基線之退步")

    if a.apply:
        line = next((s for s in summary if s.strip().startswith(f"{a.level}:")), "")
        m = re.search(r"平均壓縮 ([\d.]+)", line)
        rate = float(m.group(1)) if m else 1.0
        if rate <= TARGET.get(a.level, 0.80) and not fails:
            open(a.set, "w", encoding="utf-8").write("\n".join(json.dumps(r, ensure_ascii=False) for r in rows))
            print(f"已寫回 {a.set}（{a.level} {rate:.2f}）")
        else:
            print(f"未寫回：{a.level} {rate:.2f}（標 {TARGET.get(a.level,0.8):.2f}），退步 {len(fails)} 條")


if __name__ == "__main__":
    main()
