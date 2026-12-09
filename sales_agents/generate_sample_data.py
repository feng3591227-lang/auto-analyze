"""生成演示用销售数据集:python -m sales_agents.generate_sample_data [行数]"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from config import settings

REGIONS = ("华东", "华北", "华南", "西南", "华中")
CATEGORIES = ("手机", "笔记本", "平板", "耳机", "配件")
CHANNELS = ("线上自营", "第三方平台", "线下门店")


def generate(rows: int = 3000, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    start = pd.Timestamp("2024-01-01")
    dates = start + pd.to_timedelta(rng.integers(0, 730, rows), unit="D")

    region = rng.choice(REGIONS, rows)
    category = rng.choice(CATEGORIES, rows)
    channel = rng.choice(CHANNELS, rows, p=(0.5, 0.3, 0.2))

    base_price = {"手机": 4200, "笔记本": 6500, "平板": 2600, "耳机": 600, "配件": 150}
    price = np.array([base_price[c] for c in category]) * rng.uniform(0.75, 1.2, rows)
    units = rng.integers(1, 6, rows)
    revenue = np.round(price * units, 2)
    cost = np.round(revenue * rng.uniform(0.55, 0.8, rows), 2)

    # 给部分行注入缺失与重复,方便审查/清洗环节有活干
    frame = pd.DataFrame(
        {
            "order_date": dates.strftime("%Y-%m-%d"),
            "region": region,
            "category": category,
            "channel": channel,
            "units_sold": units,
            "revenue": revenue,
            "cost": cost,
        }
    )
    missing_idx = rng.choice(rows, size=max(1, rows // 100), replace=False)
    frame.loc[missing_idx[: len(missing_idx) // 2], "cost"] = np.nan
    frame.loc[missing_idx[len(missing_idx) // 2 :], "channel"] = None
    duplicates = frame.sample(max(1, rows // 200), random_state=seed)
    return pd.concat([frame, duplicates], ignore_index=True)


def main() -> None:
    rows = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
    settings.ensure_dirs()
    target: Path = settings.sample_data_path
    frame = generate(rows)
    frame.to_csv(target, index=False, encoding="utf-8-sig")
    print(f"已生成示例数据 {len(frame)} 行 -> {target}")


if __name__ == "__main__":
    main()
