"""工具层纯计算测试:不加载 LLM,直接调用 _compat.raw() 的原始函数。"""

from __future__ import annotations

import json

import pandas as pd
import pytest

from sales_agents import _compat
from sales_agents import tools


@pytest.fixture()
def frame() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "order_date": pd.to_datetime(
                ["2025-01-05", "2025-01-18", "2025-02-02", "2025-02-15", "2025-03-08", "2025-03-21"]
            ),
            "region": ["华东", "华北", "华东", "华南", "华北", "华东"],
            "category": ["手机", "耳机", "手机", "平板", "笔记本", "耳机"],
            "channel": ["线上自营", "线下门店", "线上自营", "第三方平台", "线下门店", "线上自营"],
            "units_sold": [2, 3, 1, 2, 1, 4],
            "revenue": [8400.0, 1800.0, 4200.0, 5200.0, 6500.0, 2400.0],
            "cost": [5600.0, 1200.0, 2900.0, 3600.0, 5000.0, 1500.0],
        }
    )


def test_tool_registration():
    names = _compat.registered_tools()
    for expected in ("compute_kpis", "group_summary", "render_chart", "forecast_series", "save_report"):
        assert expected in names


def test_compute_kpis(frame):
    tools.set_dataset(frame, source="test")
    text = _compat.raw("compute_kpis")()
    assert "总营收" in text
    assert "28500.0" in text


def test_group_summary(frame):
    tools.set_dataset(frame, source="test")
    text = _compat.raw("group_summary")(by="region", metric="revenue")
    assert "华东" in text


def test_forecast_degrades_gracefully(frame):
    tools.set_dataset(frame, source="test")
    text = _compat.raw("forecast_series")(date_col="order_date", metric="revenue", horizon=2)
    # 数据点少于 4 个月时给出明确提示而不是异常
    assert "不足" in text or "预测" in text


def test_load_sales_data_metadata(frame):
    tools.set_dataset(frame, source="test")
    payload = json.loads(_compat.raw("load_sales_data")())
    assert payload["rows"] == len(frame)
    assert "record_id" in payload["columns"]
    assert "data_version" in payload["columns"]
