#!/bin/bash
# 05_回歸閘.sh — 文言輸出系統之守門閘（旨意 E-115，P3）
# 用法：bash scripts/05_回歸閘.sh
# 行為：重跑 04_校驗器_v2.py（v3 評測集），與 references/04_基線_20261201_v4.json 比對。
#       通過筆數下降、一致率下降，或有樣本由 pass 轉非 pass，即 exit 1。
set -euo pipefail

D="$(cd "$(dirname "$0")/.." && pwd)"
BASE="$D/references/04_基線_20261201_v4.json"
TMP="$(mktemp -t wy_gate).json"
REP="$(mktemp -t wy_gate_report).md"

[ -f "$BASE" ] || { echo "缺基線：$BASE"; exit 2; }

python3 "$D/scripts/04_校驗器_v2.py" \
  --input "$D/references/03_評測集_v4.jsonl" \
  --report "$REP" --baseline-out "$TMP" > /dev/null

python3 - "$BASE" "$TMP" <<'PY'
import json, sys
base = json.load(open(sys.argv[1]))
cur  = json.load(open(sys.argv[2]))
bad = []
if cur["auto_pass"] < base["auto_pass"]:
    bad.append(f"通過筆數下降：{base['auto_pass']} → {cur['auto_pass']}")
if cur["agree_rate"] < base["agree_rate"]:
    bad.append(f"一致率下降：{base['agree_rate']:.1%} → {cur['agree_rate']:.1%}")
for lvl, cap in (("d1", 0.75), ("d2", 0.80)):
    r = (cur.get("ratio_by_target") or {}).get(lvl)
    if r is not None and r > cap:
        bad.append(f"{lvl.upper()} 壓縮率超標：{r:.2f} > {cap:.2f}")
if cur.get("F_fail", 0) > base.get("F_fail", 0):
    bad.append(f"F 不合格增加：{base.get('F_fail',0)} → {cur.get('F_fail',0)}")
for k, v in base["verdicts"].items():
    if v == "pass" and cur["verdicts"].get(k) != "pass":
        bad.append(f"{k} 由 pass 轉 {cur['verdicts'].get(k)}")
print(f"基線 {base['auto_pass']} 通過／一致 {base['agree_rate']:.1%}｜"
      f"本次 {cur['auto_pass']} 通過／一致 {cur['agree_rate']:.1%}")
if bad:
    print("✗ 回歸："); [print("  - " + b) for b in bad]
    sys.exit(1)
print("✓ 無回歸")
PY
