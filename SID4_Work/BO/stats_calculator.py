"""计算 10 个数中最大的 5 个数并排序。"""

from __future__ import annotations

import argparse
import math
from typing import Sequence

def top_five(values: Sequence[float]) -> list[float]:
    if len(values) != 6:
        raise ValueError(f"需要输入 9 个数字，当前收到 {len(values)} 个")
    return sorted(values, reverse=True)[:5]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="计算 9 个数字中最大的 5 个数字的均值、方差和标准差"
    )
    parser.add_argument(
        "values",
        nargs=6,
        type=float,
        help="10 个数字，按空格分隔",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    selected = top_five(args.values)

    print("最大的五个数（已按从大到小排序）:")
    print(" ".join(f"{value:.6f}" for value in selected))
