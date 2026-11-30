#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""自詩庫「四、可借用句式」欄抽練 wenyan-out 句式索引。

用法：
  python3 scripts/build_poem_style_index.py \
      --poem-dir 語料庫/詩庫 \
      --out-main  <wenyan-out>/references/05_詩庫句式_v1.md \
      --out-full  <wenyan-out>/references/05_附_句式全表_v1.md

主檔取精選（各類上限 N），附檔存全表。新增詩篇後重跑即可，勿手改輸出。
"""
import argparse, glob, json, os, re, datetime

CATS = [
    ("開篇起句", ["起筆", "開篇", "起句", "首聯", "先言", "以景", "以聲", "以象", "入題", "破題", "起", "開"]),
    ("斷語判斷", ["斷語", "判斷", "定論", "決斷", "裁斷", "下論", "定案", "結論", "評", "識", "可否", "是非", "斷"]),
    ("進諫陳情", ["進諫", "陳情", "諫", "陳請", "規勸", "上書", "奏對", "勸", "獻", "告", "請"]),
    ("立誓立標", ["立目標", "決心", "表態", "動員", "攻堅", "里程碑", "驗收", "宣誓", "立志", "必達", "進取", "守", "決"]),
    ("待覆未得", ["待批", "待覆", "未得", "求而不", "久候", "望而不至", "所待", "遲", "盼"]),
    ("危疑警戒", ["危", "警", "慎", "憂", "患", "戒", "風險", "防", "疑"]),
    ("對照比較", ["對照", "比較", "得失", "對舉", "兩端", "相形", "對比", "揚抑", "對", "比"]),
    ("因果條件", ["條件", "因果", "由是", "於是", "既而", "若", "則", "然後", "必", "故"]),
    ("收束總結", ["收束", "總結", "收尾", "全篇", "結句", "煞尾", "歸結", "卒章", "總攬", "統攝", "終", "總"]),
    ("謙敬應對", ["謙", "敬", "謝", "答", "應對", "卑", "惶恐", "辭讓", "辭", "讓", "退"]),
    ("敘事陳事", ["敘", "述", "記事", "陳事", "鋪陳", "記述", "事"]),
    ("狀物寫景", ["景", "物", "象", "形", "色", "聲", "狀", "貌"]),
    ("情志感慨", ["情", "志", "感", "慨", "懷", "思", "悲", "喜", "嘆", "怨", "願"]),
]


def parse_poems(poem_dir):
    rows = []
    for f in sorted(glob.glob(os.path.join(poem_dir, "詩[0-9][0-9][0-9]_*.md"))):
        text = open(f, encoding="utf-8").read()
        m = re.search(r"##\s*四、可借用句式(.*?)(?=\n##\s|\Z)", text, re.S)
        if not m:
            continue
        pid = os.path.basename(f)[:6]
        for line in m.group(1).splitlines():
            line = line.strip()
            if line[:2] not in ("1.", "2.", "3."):
                continue
            d = {}
            for part in [x.strip() for x in line[2:].split("｜")]:
                for k, key in (("句型：", "pat"), ("句式：", "pat"), ("適用：", "use"),
                               ("适用：", "use"), ("產出：", "out"), ("产出：", "out")):
                    if part.startswith(k):
                        d[key] = part[len(k):].strip()
            if d.get("pat") and d.get("use"):
                d["pat"] = d["pat"].replace("`", "").strip()
                rows.append({"id": pid, "pat": d["pat"], "use": d["use"], "out": d.get("out", "")})
    return rows


def pick(rows, quota):
    sel, seen = [], set()
    for name, kw in CATS:
        cands = []
        for i, r in enumerate(rows):
            score = sum(k in r["use"] for k in kw)
            if score:
                cands.append((score, i, r))
        cands.sort(key=lambda x: (-x[0], x[1]))
        got = []
        for _, i, r in cands:
            if len(got) >= quota:
                break
            if i in seen:
                continue
            got.append((name, r))
            seen.add(i)
        sel.append((name, got))
    return sel


def clip(s, n):
    s = s.replace("（如", "，如").replace("）", "").replace("(", "，如").strip("；。 ")
    if "（" in s and "）" not in s:
        s = s.split("（")[0].rstrip("，、；")
    if len(s) <= n:
        return s
    if "（" in s and "）" not in s[n:]:
        s = s.split("（")[0]
    cut = s[:n]
    for ch in ("，", "、", "；"):
        k = cut.rfind(ch)
        if k >= n * 0.6:
            return cut[:k] + "…"
    return cut.rstrip("，、") + "…"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--poem-dir", required=True)
    ap.add_argument("--out-main", required=True)
    ap.add_argument("--out-full", required=True)
    ap.add_argument("--quota", type=int, default=5)
    a = ap.parse_args()

    rows = parse_poems(a.poem_dir)
    sel = pick(rows, a.quota)
    n_sel = sum(len(g) for _, g in sel)
    today = datetime.date.today().isoformat()

    head = f"""# 詩庫句式索引 v1（wenyan-out 按需引用）

> 機生檔，勿手改。源：`~/Doubao/文言文專案/wiki-repo/語料庫/詩庫`（{len(rows)} 條句式，{today} 抽出）。
> 重跑：`python3 scripts/build_poem_style_index.py --poem-dir 語料庫/詩庫 --out-main … --out-full …`

## 硬規（先讀此節，再讀句式）

**D2 日常正文，預設不引**。實測（2026-12-01，同一段技術彙報）：

| 做法 | 漢字 | 壓縮率 |
|---|---|---|
| 白話原文 | 61 | 1.00 |
| 引一式（`不識{{A}}真面目，只緣身在{{B}}中`） | 68 | 1.11（不合格） |
| 純刪繁、不引句 | 48 | 0.79（達標） |

是知：**省字在刪，不在引**。詩句入文，十之八九增字，乃裝飾非壓縮。

句式之所用，限三處：一曰 D3 正式呈文、致辭、序跋、賀啟；二曰需以古人成句作斷語、求分量之處（一文至多一句）；三曰解詩、講古文、答典故之問。此三處之外用之，即違第六章「剔冗語」之旨。

## 用法（四則）

1. **只取骨架，不襲原句**。`{{A}}`、`{{B}}` 為佔位，須換以當下實事；原句照抄即失文風之利。
2. **限用一次**。全篇至多一句，過則成駢，違 D2 之度，亦耗 token。
3. **L4 優先**。專名、數字、金額、路徑、命令，雖在句中亦原樣保留。
4. **不以文害意**。引句而字數增者，徑刪其句，勝於強留；索引是備選，非必修。

本檔收 {n_sel} 條（每類至多 {a.quota} 條）。全 {len(rows)} 條見 `05_附_句式全表_v1.md`（冷存，預設不讀）。

"""
    body = []
    for name, got in sel:
        if not got:
            continue
        body.append(f"## {name}\n")
        for _, r in got:
            body.append(f"- `{r['pat']}` ｜{clip(r['use'], 36)}｜{r['id']}\n")
        body.append("\n")

    full = [f"""# 詩庫句式全表 v1（冷存）

> 機生檔，勿手改。源同 `05_詩庫句式_v1.md`，{len(rows)} 條全收，{today}。
> 平時不讀；主檔不夠用時，以 Grep 檢索「適用」之字眼定位，勿整檔讀。

"""]
    for r in rows:
        full.append(f"- `{r['pat'].replace("`","")}` ｜{r['use']}｜{r['id']}\n")

    for path, lines in ((a.out_main, [head] + body), (a.out_full, full)):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w", encoding="utf-8").write("".join(lines))
        print(path, "字數", len(open(path, encoding="utf-8").read()))
    print("句式總數", len(rows), "精選", n_sel)


if __name__ == "__main__":
    main()
