# -*- coding: utf-8 -*-
"""
04_校驗器_v1.py — 白話轉文言輸出系統 可回歸校驗器（旨意 E-093 工部）

讀取 03_評測集_v1.jsonl，執行五項自動檢：
  A 識別符守恆：code fence／行內碼／URL／檔案路徑／shell 旗標／專有名詞原樣保留。
  B 數字金額期限守恆：阿拉伯數字、貨幣金額、百分比、日期時刻集合一致。
  C 否定與條件守恆：白話否定／條件詞對應文言，極性不翻轉、分支不丟失。
  D 白話殘留率：現代高頻詞密度，D1 寬、D2 中、D3 嚴（閾值見常數）。
  E 回譯一致：back_* 與 source_zh 比對金額、日期、百分比、期限時長、計數數字、專名、否定／條件（R4）。

判定層級：僅「交付檔位」（notes 標 [target:dx]）的守恆失敗視為 hard fail；
其餘檔位之缺失降為警示。hard fail → fallback；軟警示 → reject；全過 → pass。

用法：
  python3 04_校驗器_v1.py --input 03_評測集_v1.jsonl
輸出：終端匯總表 + 04_校驗報告_v1.md（與輸入同目錄）。僅用 Python 標準庫。
"""
import argparse
import json
import os
import re
import sys
from collections import Counter

# ---------------------------------------------------------------------------
# 常數（閾值與詞表，報告中一併列出）
# ---------------------------------------------------------------------------

# D 檔白話殘留密度閾值：命中白話詞次數 / 文本字數；超過則警示，超過 2 倍視為不合格。
RESIDUE_LIMIT = {"d1": 0.10, "d2": 0.06, "d3": 0.035}
RESIDUE_FAIL_RATIO = 2.0

BAIHUA_WORDS = [
    "我們", "你們", "這個", "那個", "可以", "因為", "所以", "但是",
    "然後", "其實", "非常", "的", "了", "嗎", "呢", "吧",
]

# 技術識別符保護白名單（紅線：一律原樣保留，不得文言化）
PROPER_NOUNS = [
    "ESP32", "GitHub", "CEC", "JSON", "Doubao", "API", "HTTP", "HTML",
    "CSS", "JavaScript", "Excel", "PDF", "CSV", "SaaS", "CRM", "WiFi",
    "Wi-Fi", "sensor", "LMS", "TLS", "IE", "GC", "DEBUG", "CDN", "URL",
    "NT$", "USD$", "index.html", "Q3_revenue.xlsx", "config.json",
    "boot.log", "debug.log",
]

# E 回譯一致硬錨點專名（品牌／技術標識；普通縮寫不強制回譯保留）
CORE_NOUNS = [
    "ESP32", "GitHub", "CEC", "JSON", "Doubao", "HTML", "CSS", "JavaScript",
    "Excel", "PDF", "CSV", "SaaS", "CRM", "WiFi", "Wi-Fi", "LMS", "TLS",
    "CDN", "DEBUG", "config.json", "index.html", "Q3_revenue.xlsx",
    "boot.log", "debug.log",
]

NEG_MULTI = ["並非", "不應", "不必", "沒能", "不是"]
NEG_SINGLE = ["不", "沒", "未", "別", "勿", "無", "非"]
NEG_WEN = ["弗", "未", "毋", "勿", "無", "非", "不"]
COND_MULTI = ["如果", "除非", "若非", "只要", "否則", "一旦", "假如", "要是", "的話"]
COND_SINGLE = ["若"]
COND_WEN = ["苟", "若", "儻", "倘", "否則", "則", "非經", "若非"]

RE_URL = re.compile(r"https?://[^\s，。；、）】\"'）]+")
RE_INLINE_CODE = re.compile(r"`([^`]+)`")
RE_FENCE = re.compile(r"```.*?```", re.S)
RE_PATH = re.compile(r"(?:/[\w\-一-龥.]+){1,}/?|[\w\-一-龥]+\.(?:json|xlsx|html|css|js|log|pdf|csv|txt|py|md)")
RE_FLAG = re.compile(r"(?<!\w)--?[a-zA-Z][\w-]*")
RE_MONEY = re.compile(r"(?:NT\$|USD\$|¥|\$)\s?[\d,]+(?:\.\d+)?|新臺幣\s?[\d,]+(?:\.\d+)?\s?元?")
RE_DATE = re.compile(r"\d{4}[/-]\d{1,2}[/-]\d{1,2}|\d{1,2}:\d{2}")
RE_PCT = re.compile(r"\d+(?:\.\d+)?%")
# 期限／時長：3 日內、兩週、14 個工作天、40 分鐘、30 天內、三日為限。
# 抽取為 (數值, 標準單位) 元組；天／日互通、工作日／工作天互通。
RE_DUR = re.compile(
    r"(\d+|[一二三四五六七八九十百千零兩]+)\s*(?:個)?"
    r"(工作日|工作天|小時|分鐘|天|日|週|周|月|年)")
DUR_UNIT = {"工作日": "workday", "工作天": "workday", "小時": "hour",
            "分鐘": "minute", "天": "day", "日": "day", "週": "week",
            "周": "week", "月": "month", "年": "year"}
RE_NUMBER = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")
RE_TARGET = re.compile(r"\[target:(d[123])\]")
# 白話複述附註（括號或次行小字）：刻意保留之白話，不計入文言殘留與否定／條件計數
RE_RESTATE = re.compile(r"（白話[^）]*）")


def strip_restate(text):
    """移除交付文內隨附之白話複述括號，其餘正文保留。"""
    return RE_RESTATE.sub("", text)


# ---------------------------------------------------------------------------
# 抽取輔助
# ---------------------------------------------------------------------------

def extract_identifiers(text):
    """抽出應原樣保留的技術識別符（保留重複次數，供提示）。"""
    hits = []
    hits += [x.strip("`") for x in RE_FENCE.findall(text)]
    hits += [x.strip("`") for x in RE_INLINE_CODE.findall(text)]
    hits += RE_URL.findall(text)
    hits += RE_PATH.findall(text)
    hits += RE_FLAG.findall(text)
    for noun in PROPER_NOUNS:
        hits.extend([noun] * text.count(noun))
    return [h for h in hits if h.strip()]


def extract_durations(text):
    out = []
    for m in RE_DUR.finditer(text):
        out.append(f"{m.group(1)}|{DUR_UNIT[m.group(2)]}")
    return out


def extract_numbers(text):
    money = RE_MONEY.findall(text)
    dates = RE_DATE.findall(text)
    pct = RE_PCT.findall(text)
    dur = extract_durations(text)
    nums = [n for n in RE_NUMBER.findall(text) if n not in money and n not in pct]
    return {"money": money, "date": dates, "pct": pct, "dur": dur, "num": nums}


def _count_multi_then_single(text, multi, single):
    tmp = text
    n = 0
    for w in multi:
        n += tmp.count(w)
        tmp = tmp.replace(w, "")
    for w in single:
        n += tmp.count(w)
    return n


def count_neg(text):
    return _count_multi_then_single(text, NEG_MULTI, NEG_SINGLE)


def count_cond(text):
    return _count_multi_then_single(text, COND_MULTI, COND_SINGLE)


def count_neg_wen(text):
    return sum(text.count(w) for w in NEG_WEN)


def count_cond_wen(text):
    return sum(text.count(w) for w in COND_WEN)


CN_DIGIT = {"零": 0, "一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5,
            "六": 6, "七": 7, "八": 8, "九": 9}


def cn2num(s):
    """常見中文數詞轉阿拉伯數字；無法解析返回 None。"""
    if "十" in s:
        parts = s.split("十")
        tens = CN_DIGIT.get(parts[0], 1) if parts[0] else 1
        ones = CN_DIGIT.get(parts[1], 0) if len(parts) > 1 and parts[1] else 0
        return tens * 10 + ones
    if s and all(c in CN_DIGIT for c in s):
        return int("".join(str(CN_DIGIT[c]) for c in s))
    return None


# 白話中隱含條件之標記（連詞省略時，命題仍可能由「…者／即可／才／則／時」承載）
COND_FILLER = ["即可", "才", "就", "則", "時", "者"]


def nums_normalized(text):
    """回傳數值集合：阿拉伯數字＋可解析之中文數詞（容許回譯漢化寫法）。"""
    out = set(extract_numbers(text)["num"])
    for m in re.findall(r"[一二三四五六七八九十兩]{2,}", text):
        v = cn2num(m)
        if v is not None:
            out.add(str(v))
    return out


def missing_set(src_tokens, dst_text):
    """集合存在性比對：src 有而 dst 未出現 → 遺失；返回 (missing, reduced)。"""
    miss, reduced = [], []
    for tok, n in Counter(src_tokens).items():
        d = dst_text.count(tok)
        if d == 0:
            miss.append(tok)
        elif d < n:
            reduced.append(f"{tok}({n}→{d})")
    return miss, reduced


def key_nouns(text):
    stop = set("的了嗎呢吧我們你們這個那個可以因為所以但是然後其實非常若如果除非只要否則一旦"
               "之乎者也矣焉哉而以於為與及則即乃且遂蓋夫此其彼君汝吾余予閣下長官老師同事"
               "一個一下一種一樣時候地方東西事情問題方面系統文件資料工作時間")
    nouns = set()
    for ch in re.findall(r"[一-龥]{2,}", text):
        if ch not in stop:
            nouns.add(ch)
    return nouns


# ---------------------------------------------------------------------------
# 五項檢查（target 檔 hard；其餘檔 warn）
# ---------------------------------------------------------------------------

def _aggregate(target, level_issues):
    """level_issues: {lvl: ('hard'|'soft', detail)}；交付檔 hard → fail，其餘 → warn。"""
    hard = any(kind == "hard" for lvl, (kind, _) in level_issues.items() if lvl == target)
    soft = any(kind == "soft" or lvl != target for lvl, (kind, _) in level_issues.items())
    details = [f"{lvl}: {d}" for lvl, (_, d) in level_issues.items() if d]
    if hard:
        return "fail", "; ".join(details)
    if soft and details:
        return "warn", "; ".join(details)
    return "pass", ""


def check_a_identifiers(src, d_levels, target):
    src_ids = list(set(extract_identifiers(src)))
    if not src_ids:
        return "pass", "來源未含技術識別符"
    issues = {}
    for lvl in ("d1", "d2", "d3"):
        miss, _ = missing_set(src_ids, d_levels[lvl])
        if miss:
            issues[lvl] = ("hard" if lvl == target else "soft", f"遺失：{', '.join(miss)}")
    status, details = _aggregate(target, issues)
    return status, details or "識別符全數守恆"


def check_b_numbers(src, d_levels, target):
    s = extract_numbers(src)
    issues = {}
    for lvl in ("d1", "d2", "d3"):
        d = extract_numbers(d_levels[lvl])
        probs, hard = [], False
        for key in ("money", "date", "pct", "dur"):
            miss, _ = missing_set(s[key], " ".join(d[key]))
            if miss:
                if lvl == "d3":
                    probs.append(f"{key} 漢化（演示允許）：{', '.join(miss)}")
                else:
                    hard = True
                    probs.append(f"{key} 遺失：{', '.join(miss)}")
        src_num, dst_num = set(s["num"]), set(d["num"])
        miss_num = src_num - dst_num
        changed_num = dst_num - src_num
        if miss_num:
            if changed_num:
                hard = True
                probs.append(f"計數數字遭改值：缺 {', '.join(sorted(miss_num))}，新增 {', '.join(sorted(changed_num))}")
            else:
                probs.append(f"計數數字漢化（僅警示）：{', '.join(sorted(miss_num))}")
        if probs:
            issues[lvl] = ("hard" if hard and lvl == target else "soft", "；".join(probs))
    status, details = _aggregate(target, issues)
    return status, details or "數字金額期限守恆"


def check_c_neg_cond(src, d_levels, target):
    s_neg, s_cond = count_neg(src), count_cond(src)
    issues = {}
    for lvl in ("d1", "d2", "d3"):
        body = strip_restate(d_levels[lvl])
        neg_d = count_neg_wen(body)
        cond_d = count_cond_wen(body)
        probs, hard = [], False
        if s_neg > 0 and neg_d == 0:
            hard = True
            probs.append(f"否定詞全數消失（疑似翻轉）：源 {s_neg} 處")
        elif s_neg - neg_d >= 2:
            probs.append(f"否定詞減少：源 {s_neg} → 譯 {neg_d}")
        if s_cond > 0 and cond_d == 0:
            hard = True
            probs.append(f"條件詞全數消失（條件丟失）：源 {s_cond} 處")
        elif s_cond - cond_d >= 2:
            probs.append(f"條件詞減少：源 {s_cond} → 譯 {cond_d}")
        if probs:
            issues[lvl] = ("hard" if hard and lvl == target else "soft", "；".join(probs))
    status, details = _aggregate(target, issues)
    return status, details or "否定與條件守恆"


def check_d_residue(d_levels):
    details, fail, warn = [], False, False
    for lvl in ("d1", "d2", "d3"):
        text = strip_restate(d_levels[lvl])
        if not text:
            continue
        hits = sum(Counter({w: text.count(w) for w in BAIHUA_WORDS}).values())
        density = hits / max(1, len(text))
        limit = RESIDUE_LIMIT[lvl]
        if density > limit * RESIDUE_FAIL_RATIO:
            fail = True
            details.append(f"{lvl} 殘留率 {density:.2%} 嚴重超標（閾值 {limit:.1%}）")
        elif density > limit:
            warn = True
            details.append(f"{lvl} 殘留率 {density:.2%} 逾閾值 {limit:.1%}")
    status = "fail" if fail else ("warn" if warn else "pass")
    return status, "; ".join(details) if details else "白話殘留率達標"


def check_e_backtranslation(src, backs, target):
    s_num = extract_numbers(src)
    s_ids = [n for n in CORE_NOUNS if n in src]
    s_neg = count_neg(src)
    s_cond = count_cond(src)
    issues, notes = {}, []
    for lvl in ("d1", "d2", "d3"):
        b = backs[lvl]
        b_num = extract_numbers(b)
        probs, hard = [], False
        # 硬錨點：金額／日期／百分比／期限時長集合一致
        for key in ("money", "date", "pct", "dur"):
            miss, _ = missing_set(s_num[key], " ".join(b_num[key]))
            if miss:
                hard = True
                probs.append(f"{key} 不一致：{', '.join(miss)}")
        # 計數數字集合：遺失或遭改值；d3 回譯漢化僅警示；中文數詞併入比對
        s_nn, b_nn = nums_normalized(src), nums_normalized(b)
        miss_num = s_nn - b_nn
        changed_num = b_nn - s_nn
        if miss_num:
            if changed_num:
                hard = True
                probs.append(f"計數數字遭改值：缺 {', '.join(sorted(miss_num))}，新增 {', '.join(sorted(changed_num))}")
            elif lvl == "d3":
                probs.append(f"計數數字漢化（演示允許）：{', '.join(sorted(miss_num))}")
            else:
                hard = True
                probs.append(f"計數數字遺失：{', '.join(sorted(miss_num))}")
        miss_id, _ = missing_set(s_ids, b)
        if miss_id:
            hard = True
            probs.append(f"核心專名遺失：{', '.join(miss_id)}")
        b_neg = count_neg(b) + count_neg_wen(b)
        if s_neg > 0 and b_neg == 0:
            hard = True
            probs.append(f"否定極性不一致：源 {s_neg} → 回譯 {b_neg}")
        elif s_neg - b_neg >= 2:
            probs.append(f"否定詞減少：源 {s_neg} → 回譯 {b_neg}")
        b_cond = count_cond(b) + count_cond_wen(b)
        filler = sum(b.count(w) for w in COND_FILLER)
        if s_cond > 0 and b_cond == 0:
            if filler == 0 and s_cond >= 2:
                hard = True
                probs.append(f"條件分支全數丟失：源 {s_cond} 處，回譯無連詞亦無條件標記")
            else:
                probs.append("條件連詞省略（以「…者／即可／則／時」等隱含承載，語義待人工確認）")
        elif s_cond - b_cond >= 2:
            probs.append(f"條件詞減少：源 {s_cond} → 回譯 {b_cond}")
        if probs:
            issues[lvl] = ("hard" if hard and lvl == target else "soft", "；".join(probs))
        s_nouns, b_nouns = key_nouns(src), key_nouns(b)
        if s_nouns:
            cover = len(s_nouns & b_nouns) / len(s_nouns)
            if cover < 0.6:
                notes.append(f"back_{lvl} 名詞覆蓋率 {cover:.0%} 偏低（僅記錄，不判決）")
    status, details = _aggregate(target, issues)
    details = (details + "；" if details else "") + "；".join(notes)
    return status, details or "回譯一致"


# ---------------------------------------------------------------------------
# 判定復算
# ---------------------------------------------------------------------------

def auto_verdict(checks):
    hard = any(checks[k] == "fail" for k in ("A", "B", "C", "E"))
    soft = checks["D"] in ("fail", "warn")
    if hard:
        return "fallback"
    if soft:
        return "reject"
    return "pass"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True, help="評測集 JSONL 路徑")
    args = ap.parse_args()

    rows = []
    with open(args.input, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))

    results = []
    for r in rows:
        m = RE_TARGET.search(r.get("notes", ""))
        target = m.group(1) if m else "d2"
        d_levels = {"d1": r["d1"], "d2": r["d2"], "d3": r["d3"]}
        backs = {"d1": r["back_d1"], "d2": r["back_d2"], "d3": r["back_d3"]}
        checks = {
            "A": check_a_identifiers(r["source_zh"], d_levels, target),
            "B": check_b_numbers(r["source_zh"], d_levels, target),
            "C": check_c_neg_cond(r["source_zh"], d_levels, target),
            "D": check_d_residue(d_levels),
            "E": check_e_backtranslation(r["source_zh"], backs, target),
        }
        status_map = {k: v[0] for k, v in checks.items()}
        auto = auto_verdict(status_map)
        results.append({
            "row": r, "target": target, "checks": checks,
            "status": status_map, "auto": auto,
            "agree": auto == r["verdict"],
        })

    total = len(results)
    n_pass = sum(x["auto"] == "pass" for x in results)
    n_block = total - n_pass
    n_agree = sum(x["agree"] for x in results)
    human_pass = sum(x["row"]["verdict"] == "pass" for x in results)

    print(f"{'id':6} {'target':6} {'domain':4} {'trap':4} {'A':5} {'B':5} {'C':5} {'D':5} {'E':5} "
          f"{'auto':9} {'人工':9} 一致")
    print("-" * 92)
    for x in results:
        r, s = x["row"], x["status"]
        print(f"{r['id']:6} {x['target']:6} {r['domain']:4} {r['trap']:4} "
              f"{s['A']:5} {s['B']:5} {s['C']:5} {s['D']:5} {s['E']:5} "
              f"{x['auto']:9} {r['verdict']:9} {'✓' if x['agree'] else '✗'}")

    print("-" * 92)
    print(f"總筆數 {total}｜自動通過 {n_pass}｜攔下 {n_block}｜"
          f"人工通過 {human_pass}｜一致率 {n_agree}/{total} = {n_agree/total:.1%}")

    write_report(args.input, results, total, n_pass, n_block, n_agree, human_pass)
    return 0


def write_report(input_path, results, total, n_pass, n_block, n_agree, human_pass):
    out_dir = os.path.dirname(os.path.abspath(input_path))
    report = os.path.join(out_dir, "04_校驗報告_v1.md")

    blocked = [x for x in results if x["auto"] != "pass"]
    mismatches = [x for x in results if not x["agree"]]

    lines = []
    lines.append("# 04 校驗報告 v1 — 白話轉文言輸出系統\n")
    lines.append(f"- 評測集：`{os.path.basename(input_path)}`")
    lines.append(f"- 總筆數：**{total}**")
    lines.append(f"- 校驗器自動通過：**{n_pass}**；自動攔下：**{n_block}**")
    lines.append(f"- 人工判定通過：**{human_pass}**；人工其餘（reject／fallback）：**{total - human_pass}**")
    lines.append(f"- 校驗器與人工 verdict 一致率：**{n_agree}/{total} = {n_agree/total:.1%}**\n")

    lines.append("## 一、閾值與詞表常數\n")
    lines.append("### 1. 白話殘留密度閾值（命中白話詞次數 ÷ 文本字數）\n")
    lines.append("| 檔位 | 寬鬆閾值（警示） | 不合格倍數 |")
    lines.append("|---|---|---|")
    for lvl, cn in (("d1", "D1 淺近文言"), ("d2", "D2 標準文言"), ("d3", "D3 駢儷")):
        lines.append(f"| {cn} | {RESIDUE_LIMIT[lvl]:.1%} | ×{RESIDUE_FAIL_RATIO:.0f} |")
    lines.append("")
    lines.append(f"白話高頻詞：{', '.join(BAIHUA_WORDS)}\n")
    lines.append("### 2. 否定／條件對應詞表\n")
    lines.append(f"- 白話否定（多字優先）：{', '.join(NEG_MULTI + NEG_SINGLE)}")
    lines.append(f"- 文言否定：{', '.join(NEG_WEN)}")
    lines.append(f"- 白話條件（多字優先）：{', '.join(COND_MULTI + COND_SINGLE)}")
    lines.append(f"- 文言條件：{', '.join(COND_WEN)}\n")
    lines.append("### 3. 保護之技術識別符\n")
    lines.append(f"全部保護清單：{', '.join(PROPER_NOUNS)}")
    lines.append(f"回譯硬錨點核心專名：{', '.join(CORE_NOUNS)}\n")
    lines.append("### 4. 期限時長與白話複述括號\n")
    lines.append("- 期限／時長抽取：`數值＋單位`，單位正規化（天／日→日，工作日／工作天→工作日，小時、分鐘、週、月、年）；"
                 "涵蓋 `3 日內`、`兩週`、`14 個工作天`、`40 分鐘`、`30 天內`、`三日為限` 等模式；日期另由日期正則捕獲。")
    lines.append("- 交付文內隨附之白話複述括號（`（白話：…）`、`（白話複述：…）`）為刻意保留之白話附註，"
                 "計算 D 殘留率與 C 否定／條件計數時先行剔除，不視為文言殘留。\n")

    lines.append("## 二、五項自動檢說明\n")
    lines.append("| 代號 | 檢查項 | 失敗（fail）判定 | 警示（warn） |")
    lines.append("|---|---|---|---|")
    lines.append("| A | 識別符守恆 | 交付檔位中識別符遺失 | 非交付檔位遺失／次數減少 |")
    lines.append("| B | 數字金額期限 | 交付檔位缺金額／日期／百分比，或計數數字遭改值 | 計數數字全盤漢化演示、非交付檔位缺失 |")
    lines.append("| C | 否定條件守恆 | 交付檔位否定或條件詞全數消失（翻轉／丟失） | 次數減少 ≥2、非交付檔位歸零 |")
    lines.append("| D | 白話殘留率 | 密度 > 閾值 ×2（白話複述括號已先剔除） | 密度逾閾值 |")
    lines.append("| E | 回譯一致（R4） | 回譯缺金額／日期／百分比／期限時長／計數數字／核心專名，或否定、條件歸零／遭改值 | 否定／條件次數減少 ≥2、名詞覆蓋率 <60%（僅記錄） |")
    lines.append("")

    lines.append("## 三、被校驗器攔下之筆次清單\n")
    if not blocked:
        lines.append("（無）\n")
    else:
        lines.append("| id | target | domain | trap | 人工 verdict | 自動 verdict | 觸發檢查 | 原因 |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for x in blocked:
            r = x["row"]
            trig = [k for k, v in x["status"].items() if v != "pass"]
            reasons = "；".join(f"{k}: {x['checks'][k][1]}" for k in trig)
            lines.append(f"| {r['id']} | {x['target']} | {r['domain']} | {r['trap']} | {r['verdict']} | "
                         f"{x['auto']} | {','.join(trig)} | {reasons} |")
        lines.append("")

    lines.append("## 四、與人工判定不一致逐筆說明（誤判分析）\n")
    if not mismatches:
        lines.append("校驗器五項檢結果與人工 verdict 全數一致，無誤判。\n")
    else:
        lines.append("| id | 人工 | 自動 | 分歧點（校驗器證據） | 裁斷說明 |")
        lines.append("|---|---|---|---|---|")
        for x in mismatches:
            r = x["row"]
            reason = "；".join(f"{k}: {x['checks'][k][1]}" for k in x["checks"] if x["status"][k] != "pass")
            if not reason:
                reason = "五項機械檢均 pass，無守恆類證據"
            if x["auto"] == "fallback" and r["verdict"] == "reject":
                verdict_note = "校驗器抓到交付檔位守恆證據，按 R1 應回退白話；人工判 reject 屬語域／敬辭錯配。兩者皆攔下、不予放行，差異在退回路徑，覆核時以人工 rubric 語義維度為準。"
            elif x["auto"] == "reject" and r["verdict"] == "pass":
                verdict_note = "校驗器僅出現軟警示（殘留或次數微減），未達硬失敗；人工依 rubric 五維評為 pass，屬校驗器閾值偏嚴，標記為可放行邊緣樣本。"
            elif x["auto"] == "pass" and r["verdict"] != "pass":
                verdict_note = "機械檢未覆蓋此類錯誤（假文言虛詞堆砌、典故誤引、場合錯配、敬辭錯位須語義／語域判斷），人工依 rubric 駁回；校驗器漏網，列入人工複檢名單。"
            else:
                verdict_note = "人工 verdict 由 rubric 與 R1–R4 復算；自動檢僅覆蓋可機械化守恆項，分歧以人工複核為準。"
            lines.append(f"| {r['id']} | {r['verdict']} | {x['auto']} | {reason} | {verdict_note} |")
        lines.append("")

    lines.append("## 五、復算規則（與 SPEC R1–R4 對應）\n")
    lines.append("- **R1 語義守恆 =2**：交付檔位 A／B／C／E 任一 fail 視同語義不合格 → `fallback`。")
    lines.append("- **R2 總分 ≥8 且其餘四維各 ≥1**：D 殘留超標、C／E 軟警示歸入可修復之 `reject`。")
    lines.append("- **R3 D3 附加門檻**：語域一致 =2、敬謙得體 =2（由人工 rubric 評定，機械檢不覆蓋）。")
    lines.append("- **R4 回譯一致**：E 項任一硬錨點不一致 → 視同 R1 不合格 → `fallback`。")
    lines.append("- `pass`：五項檢全 pass；`reject`：守恆類通過但語感／語域未達，退回改寫；`fallback`：守恆類失敗，回退白話交付。\n")

    with open(report, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    print(f"報告已寫出：{report}")


if __name__ == "__main__":
    sys.exit(main())
