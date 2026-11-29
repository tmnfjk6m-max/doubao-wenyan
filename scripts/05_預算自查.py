#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""wenyan_budget.py — 文言輸出預算與冗語自查（省 token 用）

用法：
  python3 wenyan_budget.py --file reply.md          # 出報告
  echo "..." | python3 wenyan_budget.py             # 讀 stdin
  python3 wenyan_budget.py --file r.md --strip -o r.min.md   # 去冗語後另存
判定（預設門檻，可用 --cap 覆寫）：
  L0 純查詢 ≤150 字｜L1 帶建議 ≤320 字｜L2 報告正文 ≤700 字（其餘入檔）
"""
import argparse, re, sys

REDUNDANT = [
    "總的來說", "總而言之", "綜上所述", "需要指出的是", "值得注意的是", "值得一提的是",
    "首先", "其次", "最後", "另外", "此外", "同時", "不僅如此",
    "希望對你有幫助", "希望對您有幫助", "如有需要", "如有問題", "隨時告訴我",
    "我可以幫你", "讓我知道", "非常重要的是", "需要強調的是",
    "在這個過程中", "從某種意義上說", "在一定程度上", "眾所周知",
]
# 過度鋪陳的連接與收尾（不影響語義者）
SOFT = ["那麼", "其實", "基本上", "相對來說", "可以說", "事實上"]

CJK = re.compile(r"[\u4e00-\u9fff]")


def measure(text: str) -> dict:
    chars = len(text)
    cjk = len(CJK.findall(text))
    paras = len([p for p in text.split("\n\n") if p.strip()])
    heads = len(re.findall(r"^\s{0,3}#{1,6}\s", text, re.M))
    bullets = len(re.findall(r"^\s*[-*]\s", text, re.M))
    numbered = len(re.findall(r"^\s*\d+\.\s", text, re.M))
    tables = len(re.findall(r"^\s*\|.*\|", text, re.M))
    hits = {w: text.count(w) for w in REDUNDANT if w in text}
    soft = {w: text.count(w) for w in SOFT if w in text}
    # 粗略 token 估：漢字 1:1、其餘字元 1:0.35、換行併入
    est = int(cjk * 1.0 + (chars - cjk) * 0.35)
    return dict(chars=chars, cjk=cjk, paras=paras, heads=heads, bullets=bullets,
                numbered=numbered, tables=tables, redundant=hits, soft=soft, est_tokens=est)


def grade(m: dict, cap: int) -> str:
    if m["cjk"] <= cap:
        return "合格"
    return f"超限 {m['cjk'] - cap} 字"


def strip_text(text: str) -> str:
    out = text
    for w in REDUNDANT:
        # 刪詞及其後的頓號／逗號
        out = re.sub(w + r"[，、]?", "", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    out = re.sub(r"([，。；：、])\1+", r"\1", out)   # 併重複標點
    out = re.sub(r"[，、；：]+(。)", r"\1", out)     # 句前殘逗
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file")
    ap.add_argument("--cap", type=int, default=320, help="字數上限（L1 預設 320）")
    ap.add_argument("--strip", action="store_true")
    ap.add_argument("-o", "--out")
    a = ap.parse_args()
    text = open(a.file, encoding="utf-8").read() if a.file else sys.stdin.read()
    if a.strip:
        t2 = strip_text(text)
        if a.out:
            open(a.out, "w", encoding="utf-8").write(t2)
        else:
            print(t2)
        m1, m2 = measure(text), measure(t2)
        print(f"[strip] {m1['cjk']} → {m2['cjk']} 字（省 {m1['cjk']-m2['cjk']}）", file=sys.stderr)
        return
    m = measure(text)
    print("字數 %d｜漢字 %d｜段 %d｜標題 %d｜清單 %d｜表列 %d"
          % (m["chars"], m["cjk"], m["paras"], m["heads"], m["bullets"] + m["numbered"], m["tables"]))
    print("估 token ≈ %d｜上限 %d｜判定：%s" % (m["est_tokens"], a.cap, grade(m, a.cap)))
    if m["redundant"]:
        print("冗語：" + "、".join(f"{k}×{v}" for k, v in m["redundant"].items()))
    if m["soft"]:
        print("軟語：" + "、".join(f"{k}×{v}" for k, v in m["soft"].items()))
    if m["heads"] > 4:
        print("警示：標題過多，宜併節")
    if m["bullets"] + m["numbered"] > 12:
        print("警示：清單過長，宜摘要後入檔")


if __name__ == "__main__":
    main()
