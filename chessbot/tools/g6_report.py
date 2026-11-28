"""汇总 G6 CSV：胜负和、终止原因分布、每开局结果、平均回合数。

用法：
    python tools/g6_report.py experiments/results/g6_g6c_20261127_1900.csv
"""

from __future__ import annotations

import argparse
import collections
import csv
import os
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def main(argv=None):
    parser = argparse.ArgumentParser(description="G6 结果汇总")
    parser.add_argument("csv", nargs="+")
    args = parser.parse_args(argv)

    for path in args.csv:
        if not os.path.exists(path):
            print("跳过（不存在）：", path)
            continue
        with open(path, encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        if not rows:
            continue
        target = rows[0].get("black") if rows[0].get("white") else "?"
        # 被评估方 = 组里第二个引擎（CSV 里 white/black 每局不同，用出现次数少的那个）
        names = collections.Counter()
        for r in rows:
            names[r["white"]] += 1
            names[r["black"]] += 1
        target = [n for n, _ in names.most_common()][-1]

        win = draw = loss = 0
        terms = collections.Counter()
        plies = []
        for r in rows:
            as_white = (r["white"] == target)
            res = r["result"]
            if res == "1/2-1/2":
                draw += 1
            elif (res == "1-0" and as_white) or (res == "0-1" and not as_white):
                win += 1
            else:
                loss += 1
            terms[r.get("termination", "?")] += 1
            plies.append(int(r["plies"]))

        n = len(rows)
        score = win + 0.5 * draw
        print("\n=== %s" % os.path.basename(path))
        print("  被评估方：%s   %d 局：%d 胜 %d 和 %d 负" % (target, n, win, draw, loss))
        print("  得分率：%.1f%%   平均 %.0f 半回合" % (100 * score / n, sum(plies) / n))
        print("  终止原因：", dict(terms))
        draws = [r for r in rows if r["result"] == "1/2-1/2"]
        if draws:
            print("  和棋原因：", dict(collections.Counter(
                r.get("termination", "?") for r in draws)))
            print("  和棋平均 %d 半回合" % (sum(int(r["plies"]) for r in draws) / len(draws)))
        errs = [r for r in rows if r.get("error")]
        if errs:
            print("  异常局：", [r["game_id"] for r in errs])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
