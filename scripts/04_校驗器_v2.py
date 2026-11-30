# -*- coding: utf-8 -*-
"""
04_校驗器_v2.py — 文言輸出系統 可回歸校驗器（旨意 E-115，補 P1–P3）

沿用 v1 之 A–E 五項守恆檢，新增：
  F 壓縮率：目標檔位字數 ÷ 白話原文字數。≤0.85 通過（省 ≥15%，對齊 SKILL 之 20–30% 目標）；
            0.85–1.00 警示；≥1.00（越譯越長）不合格。
  G 節制與冗語：一句「之」不過二、「而」不過一；禁冗語表（總的來說、綜上所述…）出現即記。
            僅記錄與警示，不改判定（語感類，待人工複核）。

判定：
  A/B/C/E 目標檔 fail → fallback；D fail、F fail → reject；全過 → pass。
  G 不參與判定，只計數並入報告。

用法：
  python3 04_校驗器_v2.py --input ../references/03_評測集_v2.jsonl \
      --report ../references/04_校驗報告_v2.md \
      --baseline-out ../references/04_基線_20261130.json
僅用 Python 標準庫。
"""
import argparse
import importlib.util
import json
import os
import re
import sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
V1_PATH = os.path.join(HERE, "04_校驗器_v1.py")

# F 壓縮率門檻
COMP_PASS = 0.80      # 省 ≥20%（SKILL 目標帶 20–30%）
COMP_LONG = 1.00      # 與白話等長或更長，視為不合格
COMP_THIN = 0.55      # 疑過度刪削，僅警示

# 白話複述夾註（刻意保留，不計入壓縮）
GLOSS = re.compile(r"（(?:白話|白話複述)：[^）]*）")

# G 冗語表（SKILL 十之 2）
REDUNDANT = [
    "總的來說", "綜上所述", "需要指出的是", "值得注意的是",
    "首先其次最後", "希望對你有幫助", "如有需要隨時告訴我",
]

# 句讀切分
RE_SENT = re.compile(r"[。！？；!?;\n]+")


def load_v1():
    spec = importlib.util.spec_from_file_location("wy_v1", V1_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _len(t, strip_gloss=True):
    t = t or ""
    if strip_gloss:
        t = GLOSS.sub("", t)   # 白話夾註為刻意保留，不計入壓縮
    return len(re.sub(r"\s", "", t))


def check_f_compression(src, d_levels, target):
    s_len = _len(src)
    t_len = _len(d_levels[target])
    ratio = (t_len / s_len) if s_len else 1.0
    if ratio >= COMP_LONG:
        return "fail", f"越譯越長：{t_len}/{s_len} = {ratio:.2f}（已剔白話夾註）"
    if ratio < COMP_THIN:
        return "warn", f"疑過度刪削：{t_len}/{s_len} = {ratio:.2f}"
    if ratio > COMP_PASS:
        return "warn", f"未達目標：{t_len}/{s_len} = {ratio:.2f}（宜 ≤{COMP_PASS:.2f}）"
    return "pass", f"壓縮 {ratio:.2f}（省 {100*(1-ratio):.0f}%）"


def check_g_austerity(d_levels, target):
    text = d_levels[target]
    bad_sent, worst = 0, ""
    for sent in filter(None, (s.strip() for s in RE_SENT.split(text))):
        nz, ne = sent.count("之"), sent.count("而")
        if nz > 2 or ne > 1:
            bad_sent += 1
            if not worst:
                worst = sent
    red = [w for w in REDUNDANT if w in text]
    parts = []
    if bad_sent:
        parts.append(f"虛詞超限 {bad_sent} 句（例：{worst[:24]}…）")
    if red:
        parts.append("冗語：" + "、".join(red))
    if parts:
        return "warn", "；".join(parts)
    return "pass", "虛詞節制、無冗語"


def resolve_target(r):
    t = r.get("target")
    if t in ("d1", "d2", "d3"):
        return t, "欄位"
    m = re.search(r"\[target:(d[123])\]", r.get("notes", ""))
    if m:
        return m.group(1), "notes"
    return "d2", "推定"


def verdict(st):
    if any(st[k] == "fail" for k in ("A", "B", "C", "E")):
        return "fallback"
    if st["D"] == "fail" or st["F"] == "fail":
        return "reject"
    return "pass"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--report", default=None)
    ap.add_argument("--baseline-out", default=None)
    args = ap.parse_args()

    v1 = load_v1()
    rows = [json.loads(l) for l in open(args.input, encoding="utf-8") if l.strip()]

    results = []
    for r in rows:
        target, tsrc = resolve_target(r)
        d = {"d1": r["d1"], "d2": r["d2"], "d3": r["d3"]}
        backs = {"d1": r["back_d1"], "d2": r["back_d2"], "d3": r["back_d3"]}
        chk = {
            "A": v1.check_a_identifiers(r["source_zh"], d, target),
            "B": v1.check_b_numbers(r["source_zh"], d, target),
            "C": v1.check_c_neg_cond(r["source_zh"], d, target),
            "D": v1.check_d_residue(d),
            "E": v1.check_e_backtranslation(r["source_zh"], backs, target),
            "F": check_f_compression(r["source_zh"], d, target),
            "G": check_g_austerity(d, target),
        }
        st = {k: v[0] for k, v in chk.items()}
        auto = verdict(st)
        results.append({"row": r, "target": target, "target_src": tsrc,
                        "checks": chk, "status": st, "auto": auto,
                        "agree": auto == r["verdict"]})

    total = len(results)
    n_pass = sum(x["auto"] == "pass" for x in results)
    n_agree = sum(x["agree"] for x in results)
    human_pass = sum(x["row"]["verdict"] == "pass" for x in results)

    # 壓縮率統計
    ratios = {}
    raw = {}
    for x in results:
        r, t = x["row"], x["target"]
        sl = max(1, _len(r["source_zh"]))
        ratios[r["id"]] = _len(r[t]) / sl
        raw[r["id"]] = _len(r[t], False) / sl
    by_target = defaultdict(list)
    by_domain = defaultdict(list)
    for x in results:
        by_target[x["target"]].append(ratios[x["row"]["id"]])
        by_domain[x["row"]["domain"]].append(ratios[x["row"]["id"]])

    def agg(vals):
        return (sum(vals) / len(vals), min(vals), max(vals)) if vals else (0, 0, 0)

    print(f"{'id':6} {'tgt':4} {'dom':4} {'A':5}{'B':5}{'C':5}{'D':5}{'E':5}{'F':5}{'G':5} "
          f"{'auto':9}{'人工':9} 一致 壓縮")
    print("-" * 100)
    for x in results:
        r, s = x["row"], x["status"]
        print(f"{r['id']:6} {x['target']:4} {r['domain']:4} "
              f"{s['A']:5}{s['B']:5}{s['C']:5}{s['D']:5}{s['E']:5}{s['F']:5}{s['G']:5} "
              f"{x['auto']:9}{r['verdict']:9} {'✓' if x['agree'] else '✗'}  "
              f"{ratios[r['id']]:.2f}")
    print("-" * 100)
    print(f"總筆數 {total}｜自動通過 {n_pass}｜一致率 {n_agree}/{total} = {n_agree/total:.1%}"
          f"｜F 不合格 {sum(x['status']['F']=='fail' for x in results)}"
          f"｜G 警示 {sum(x['status']['G']=='warn' for x in results)}")
    for tgt in ("d1", "d2", "d3"):
        a, lo, hi = agg(by_target.get(tgt, []))
        print(f"  {tgt}: n={len(by_target.get(tgt,[]))} 平均壓縮 {a:.2f}（{lo:.2f}–{hi:.2f}）")

    report = args.report or os.path.join(os.path.dirname(args.input), "04_校驗報告_v2.md")
    lines = ["# 04 校驗報告 v2 — 白話轉文言輸出系統", "",
             f"- 評測集：`{os.path.basename(args.input)}`（target 欄顯式標註）",
             f"- 總筆數：**{total}**｜自動通過 **{n_pass}**｜自動攔下 **{total-n_pass}**",
             f"- 人工判定通過：**{human_pass}**｜一致率 **{n_agree}/{total} = {n_agree/total:.1%}**",
             "", "## 一、分檔分域壓縮率（F 項）", "",
             "| 檔位 | 筆數 | 平均壓縮 | 最小 | 最大 | 目標帶 0.70–0.80 | 判定 |",
             "|---|---|---|---|---|---|---|"]
    for tgt in ("d1", "d2", "d3"):
        vals = by_target.get(tgt, [])
        a, lo, hi = agg(vals)
        ok = "達標" if 0.70 <= a <= 0.80 else ("偏長" if a > 0.80 else "偏短")
        lines.append(f"| {tgt} | {len(vals)} | {a:.2f} | {lo:.2f} | {hi:.2f} | — | {ok} |")
    lines += ["", "### 交付總量（正文＋夾註）", "",
              "| 檔位 | 平均交付比 | 上限 1.00，責任場景 1.10 |", "|---|---|---|"]
    for tgt in ("d1", "d2", "d3"):
        vals = [raw[x["row"]["id"]] for x in results if x["target"] == tgt]
        lines.append(f"| {tgt} | {(sum(vals)/len(vals) if vals else 0):.2f} | — |")
    lines += ["", "### 分域", "", "| 域 | 筆數 | 平均壓縮 |", "|---|---|---|"]
    for dom in sorted(by_domain):
        a, _, _ = agg(by_domain[dom])
        lines.append(f"| {dom} | {len(by_domain[dom])} | {a:.2f} |")

    lines += ["", "## 二、F／G 明細", "",
              "| id | 檔 | F | F 說明 | G | G 說明 |", "|---|---|---|---|---|---|"]
    for x in results:
        r = x["row"]
        if x["status"]["F"] != "pass" or x["status"]["G"] != "pass":
            lines.append(f"| {r['id']} | {x['target']} | {x['status']['F']} | {x['checks']['F'][1]} | "
                         f"{x['status']['G']} | {x['checks']['G'][1]} |")

    lines += ["", "## 三、守恆類攔截與分歧", "",
              "| id | 檔 | 人工 | 自動 | 觸發 | 說明 |", "|---|---|---|---|---|---|"]
    for x in results:
        bad = [k for k in ("A", "B", "C", "D", "E", "F") if x["status"][k] != "pass"]
        if bad or not x["agree"]:
            reasons = "；".join(f"{k}: {x['checks'][k][1]}" for k in bad)
            lines.append(f"| {x['row']['id']} | {x['target']} | {x['row']['verdict']} | {x['auto']} | "
                         f"{','.join(bad) or '—'} | {reasons or '判定路徑不同'} |")
    lines += ["", "> G 僅警示，不入判定；語感／典故／敬辭仍須人工 rubric 複核（R04 即此類漏網）。", ""]
    open(report, "w", encoding="utf-8").write("\n".join(lines))
    print(f"報告：{report}")

    if args.baseline_out:
        base = {
            "generated": "2026-11-30",
            "checker": "04_校驗器_v2.py",
            "input": os.path.basename(args.input),
            "total": total, "auto_pass": n_pass, "human_pass": human_pass,
            "agree": n_agree, "agree_rate": round(n_agree / total, 4),
            "verdicts": {x["row"]["id"]: x["auto"] for x in results},
            "ratio": {k: round(v, 4) for k, v in ratios.items()},
            "ratio_by_target": {t: round(agg(by_target[t])[0], 4) for t in by_target},
            "ratio_raw_by_target": {
                t: round(sum(raw[x["row"]["id"]] for x in results if x["target"] == t) /
                         max(1, len([x for x in results if x["target"] == t])), 4)
                for t in ("d1", "d2", "d3")},
            "F_fail": [x["row"]["id"] for x in results if x["status"]["F"] == "fail"],
            "G_warn": [x["row"]["id"] for x in results if x["status"]["G"] == "warn"],
        }
        json.dump(base, open(args.baseline_out, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)
        print(f"基線：{args.baseline_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
