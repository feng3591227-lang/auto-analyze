"""共享函数工具集。

设计原则:
  1. 工具是纯计算 —— 只依赖 pandas / statsmodels / matplotlib,不碰 LLM。
     这样多个 Agent 可以放心共用,也便于脱离模型单测。
  2. 工具只读/写一个按执行上下文隔离的数据集上下文(_state,基于 ContextVar),
     由编排层统一 set_dataset,并发场景下天然互不干扰。
  3. 列名做了容错解析(_resolve_col),用户 CSV 里叫 "销售额" / "Sales" / "revenue"
     都能识别,避免 Agent 因为列名不匹配而"胡说"。

Agent 负责"决定调用哪个工具、怎么解读结果";工具负责"算得对"。
"""

from __future__ import annotations

import json
from contextvars import ContextVar
from datetime import datetime
from typing import Any, Sequence

import numpy as np
import pandas as pd

from config import settings
from sales_agents._compat import tool

# --------------------------------------------------------------------------- #
# 数据集上下文
# --------------------------------------------------------------------------- #

# 数据集上下文按执行上下文隔离:每个请求 / 任务 / Agent 运行各自持有一份,
# 并发时不会互相覆盖(进程级全局字典存在多用户串数据隐患)。
_state: ContextVar[dict[str, Any] | None] = ContextVar("sales_dataset_state", default=None)


def set_dataset(df: pd.DataFrame, source: str = "memory") -> None:
    """编排层在流水线 / 单 Agent 开始时调用一次,绑定到当前执行上下文。"""
    from data_layer import ensure_dataset_metadata

    _state.set({"df": ensure_dataset_metadata(df), "source": source})


def get_source(default: str = "memory") -> str:
    current = _state.get()
    return (current or {}).get("source", default)


def get_dataset(autoload: bool = True) -> pd.DataFrame:
    current = _state.get()
    if current is None and autoload:
        from data_layer import get_repository

        repo = get_repository()
        set_dataset(repo.load(), repo.describe())
        current = _state.get()
    if current is None:
        raise RuntimeError("尚未加载数据集,请先调用 set_dataset()。")
    return current["df"]


# --------------------------------------------------------------------------- #
# 列名容错解析
# --------------------------------------------------------------------------- #

_COL_ALIASES: dict[str, tuple[str, ...]] = {
    "date": ("order_date", "date", "日期", "订单日期", "下单时间", "order_datetime"),
    "region": ("region", "地区", "区域", "省份", "location"),
    "category": ("category", "product", "品类", "商品", "product_name", "类目"),
    "channel": ("channel", "渠道", "销售渠道", "source"),
    "units": ("units_sold", "quantity", "qty", "数量", "销量", "units"),
    "revenue": ("revenue", "sales", "amount", "销售额", "营收", "金额", "gmv"),
    "cost": ("cost", "成本", "cost_amount"),
    "profit": ("profit", "利润", "毛利"),
}


def _is_date_col(name: object) -> bool:
    lowered = str(name).strip().lower()
    return lowered in {alias.lower() for alias in _COL_ALIASES["date"]} or any(
        marker in str(name) for marker in ("日期", "时间")
    )


def _parse_date_series(values: pd.Series) -> pd.Series:
    """统一解析日期，避免混合格式被按本地环境误判。"""
    if pd.api.types.is_datetime64_any_dtype(values):
        return pd.to_datetime(values, errors="coerce")

    result = pd.Series(pd.NaT, index=values.index, dtype="datetime64[ns]")
    numeric = pd.to_numeric(values, errors="coerce")
    serial_mask = numeric.notna() & numeric.between(1, 100000)
    if serial_mask.any():
        result.loc[serial_mask] = pd.to_datetime(
            numeric.loc[serial_mask], unit="D", origin="1899-12-30", errors="coerce"
        )

    text = values.astype("string").str.strip()
    text = text.str.replace(r"年|月", "-", regex=True).str.replace("日", "", regex=False)
    text = text.str.replace(r"[.]", "/", regex=True)
    text_mask = text.notna() & ~serial_mask
    formats = (
        "%Y/%m/%d",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
        "%Y-%m-%d",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y%m%d",
    )
    pending = text_mask.copy()
    for fmt in formats:
        if not pending.any():
            break
        parsed = pd.to_datetime(text.loc[pending], format=fmt, errors="coerce")
        valid = parsed.notna()
        if valid.any():
            result.loc[parsed.index[valid]] = parsed.loc[valid]
            pending.loc[parsed.index[valid]] = False

    if pending.any():
        result.loc[pending] = pd.to_datetime(
            text.loc[pending], errors="coerce", dayfirst=False
        )
    return result


def _resolve_col(name: str, df: pd.DataFrame) -> str:
    """把逻辑列名解析成实际列名;失败则抛错并列出可用列,便于 Agent 自我纠正。"""
    if name in df.columns:
        return name
    lowered = {str(c).strip().lower(): c for c in df.columns}
    for alias in _COL_ALIASES.get(name, ()):  # 逻辑名 -> 别名
        if alias.lower() in lowered:
            return lowered[alias.lower()]
    for alias in _COL_ALIASES.get(name, ()):  # 直接传别名
        if alias.lower() == str(name).strip().lower():
            return name
    raise ValueError(f"找不到列 '{name}'。数据集现有列:{list(df.columns)}")


def _metric_col(df: pd.DataFrame, metric: str) -> str:
    metric = (metric or "revenue").strip()
    if metric.lower() == "profit" and "profit" not in df.columns:
        rev = _resolve_col("revenue", df)
        cost = _resolve_col("cost", df)
        df["profit"] = pd.to_numeric(df[rev], errors="coerce").fillna(0) - pd.to_numeric(
            df[cost], errors="coerce"
        ).fillna(0)
    if metric.lower() not in {c.lower() for c in df.columns}:
        metric = {"销售额": "revenue", "利润": "profit", "销量": "units"}.get(metric, metric)
    return _resolve_col(metric, df)


def _md_table(df: pd.DataFrame, max_rows: int = 30) -> str:
    """输出 Markdown 表格 —— 对 LLM 最友好的结构化格式。"""
    return df.head(max_rows).to_markdown(index=False)


# --------------------------------------------------------------------------- #
# 工具 1:数据全貌
# --------------------------------------------------------------------------- #


@tool
def load_sales_data() -> str:
    """加载销售数据集并返回数据源、行列数、列名清单与 5 行样例。"""
    df = get_dataset()
    sample = df.head(5).to_dict(orient="records")
    return json.dumps(
        {
            "source": get_source(),
            "rows": int(len(df)),
            "columns": [str(c) for c in df.columns],
            "sample_rows": sample,
        },
        ensure_ascii=False,
        default=str,
        indent=2,
    )


# --------------------------------------------------------------------------- #
# 工具 2:数据质量画像
# --------------------------------------------------------------------------- #


@tool
def profile_dataset() -> str:
    """对数据集做质量画像:字段类型、缺失率、重复行、数值分布、异常值数量。

    返回 Markdown,可直接作为"数据审查报告"的正文。
    """
    df = get_dataset()
    rows: list[dict[str, Any]] = []
    for col in df.columns:
        series = df[col]
        item = {
            "字段": str(col),
            "类型": str(series.dtype),
            "缺失数": int(series.isna().sum()),
            "缺失率": f"{series.isna().mean():.1%}",
            "唯一值": int(series.nunique(dropna=True)),
        }
        if pd.api.types.is_numeric_dtype(series):
            q1, q3 = series.quantile(0.25), series.quantile(0.75)
            iqr = q3 - q1
            outliers = int(
                ((series < q1 - 1.5 * iqr) | (series > q3 + 1.5 * iqr)).sum()
            ) if iqr > 0 else 0
            item["最小值"] = round(float(series.min()), 2)
            item["中位数"] = round(float(series.median()), 2)
            item["最大值"] = round(float(series.max()), 2)
            item["离群数"] = outliers
        rows.append(item)

    summary = pd.DataFrame(rows)
    header = f"**总行数**:{len(df)} ｜ **总列数**:{len(df.columns)} ｜ **完全重复行**:{int(df.duplicated().sum())}"
    return f"{header}\n\n{_md_table(summary, max_rows=60)}"


# --------------------------------------------------------------------------- #
# 工具 3:核心指标
# --------------------------------------------------------------------------- #


@tool
def compute_kpis() -> str:
    """计算核心 KPI:总营收、总利润、订单量、销量、客单价、利润率。"""
    df = get_dataset()
    revenue = pd.to_numeric(df[_resolve_col("revenue", df)], errors="coerce").fillna(0)
    try:
        cost = pd.to_numeric(df[_resolve_col("cost", df)], errors="coerce").fillna(0)
    except ValueError:
        cost = pd.Series(0.0, index=df.index)
    profit = revenue - cost
    try:
        units = pd.to_numeric(df[_resolve_col("units", df)], errors="coerce").fillna(0)
    except ValueError:
        units = pd.Series(1.0, index=df.index)
    orders = len(df)
    kpis = {
        "总营收": round(float(revenue.sum()), 2),
        "总利润": round(float(profit.sum()), 2),
        "利润率": f"{(profit.sum() / revenue.sum()):.1%}" if revenue.sum() else "n/a",
        "订单量": orders,
        "销量": int(units.sum()),
        "客单价": round(float(revenue.sum() / orders), 2) if orders else 0,
    }
    return "\n".join(f"- **{k}**:{v}" for k, v in kpis.items())


# --------------------------------------------------------------------------- #
# 工具 4:分组聚合
# --------------------------------------------------------------------------- #


@tool
def group_summary(by: str, metric: str = "revenue", top_n: int = 10) -> str:
    """按维度分组聚合指标并降序排列。

    参数:
        by: 分组维度,如 region / category / channel(也支持"地区""品类")
        metric: 聚合指标,如 revenue / profit / units
        top_n: 返回前 N 组
    """
    df = get_dataset()
    key = _resolve_col(by, df)
    value = _metric_col(df, metric)
    grouped = (
        df.assign(_v=pd.to_numeric(df[value], errors="coerce").fillna(0))
        .groupby(key, dropna=False)["_v"]
        .agg(["sum", "count", "mean"])
        .sort_values("sum", ascending=False)
        .head(int(top_n))
        .reset_index()
        .rename(columns={key: "分组", "sum": f"{metric}合计", "count": "订单数", "mean": f"{metric}均值"})
    )
    for col in grouped.columns:
        if grouped[col].dtype.kind == "f":
            grouped[col] = grouped[col].round(2)
    return _md_table(grouped)


# --------------------------------------------------------------------------- #
# 工具 5:同期对比 / 归因
# --------------------------------------------------------------------------- #


@tool
def compare_periods(date_col: str, metric: str, period_a: str, period_b: str) -> str:
    """比较两个时间段的指标差异,并按维度下钻,用于归因分析。

    参数:
        date_col: 日期列
        metric: 指标列
        period_a / period_b: 形如 "2026-Q1"、"2026-03"、"2026-01-01:2026-03-31"
    """
    df = get_dataset()
    date_key = _resolve_col(date_col, df)
    value_key = _metric_col(df, metric)
    work = df.copy()
    work[date_key] = _parse_date_series(work[date_key])
    work["_v"] = pd.to_numeric(work[value_key], errors="coerce").fillna(0)

    def _slice(spec: str) -> pd.DataFrame:
        spec = spec.strip()
        if ":" in spec:
            start, end = spec.split(":", 1)
            mask = (work[date_key] >= pd.Timestamp(start)) & (
                work[date_key] <= pd.Timestamp(end)
            )
        elif "Q" in spec.upper():
            year, q = spec.upper().split("Q")
            start = pd.Timestamp(f"{year}-{int(q) * 3 - 2:02d}-01")
            end = start + pd.offsets.QuarterEnd()
            mask = (work[date_key] >= start) & (work[date_key] <= end)
        else:
            mask = work[date_key].dt.strftime("%Y-%m") == spec
        return work[mask]

    a, b = _slice(period_a), _slice(period_b)
    delta = b["_v"].sum() - a["_v"].sum()
    pct = (delta / a["_v"].sum()) if a["_v"].sum() else float("nan")

    lines = [
        f"**{period_a}** 合计:{a['_v'].sum():,.2f}({len(a)} 单)",
        f"**{period_b}** 合计:{b['_v'].sum():,.2f}({len(b)} 单)",
        f"**变化**:{delta:+,.2f}({pct:+.1%})" if pd.notna(pct) else f"**变化**:{delta:+,.2f}",
        "",
        "按维度下钻(贡献变化最大的前几项):",
    ]
    for dim in ("region", "category", "channel"):
        try:
            col = _resolve_col(dim, df)
        except ValueError:
            continue
        lhs = a.groupby(col)["_v"].sum()
        rhs = b.groupby(col)["_v"].sum()
        diff = (rhs - lhs).sort_values()
        if diff.empty:
            continue
        head = pd.concat([diff.head(3), diff.tail(3)]).drop_duplicates()
        tbl = head.reset_index()
        tbl.columns = [dim, "变化"]
        tbl["变化"] = tbl["变化"].round(2)
        lines.append(f"\n*{dim}*\n\n{_md_table(tbl, max_rows=8)}")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# 工具 6:异常检测
# --------------------------------------------------------------------------- #


@tool
def detect_anomalies(date_col: str, metric: str, method: str = "iqr") -> str:
    """按时间聚合后检测异常点。

    参数:
        method: iqr(四分位距) 或 zscore(标准分)
    """
    df = get_dataset()
    date_key = _resolve_col(date_col, df)
    value_key = _metric_col(df, metric)
    work = df.copy()
    work[date_key] = _parse_date_series(work[date_key])
    work["_v"] = pd.to_numeric(work[value_key], errors="coerce").fillna(0)
    monthly = work.groupby(work[date_key].dt.to_period("M"))["_v"].sum()
    monthly.index = monthly.index.astype(str)

    if float(monthly.std(ddof=0)) == 0.0:
        return "序列无波动,未检出异常。"
    if method.lower() == "zscore":
        z = (monthly - monthly.mean()) / monthly.std(ddof=0)
        anomaly = monthly[z.abs() > 2]
    else:
        q1, q3 = monthly.quantile(0.25), monthly.quantile(0.75)
        iqr = q3 - q1
        anomaly = monthly[(monthly < q1 - 1.5 * iqr) | (monthly > q3 + 1.5 * iqr)]

    if anomaly.empty:
        return f"使用 {method} 方法未检出明显异常点({len(monthly)} 个月)。"
    tbl = anomaly.reset_index()
    tbl.columns = ["月份", f"{metric}合计"]
    tbl[f"{metric}合计"] = tbl[f"{metric}合计"].round(2)
    tbl["偏离中位数"] = (anomaly - monthly.median()).round(2).values
    return f"检出 {len(tbl)} 个异常月份(方法:{method})\n\n{_md_table(tbl)}"


# --------------------------------------------------------------------------- #
# 工具 7:执行清洗(唯一会写数据的工具)
# --------------------------------------------------------------------------- #


@tool
def clean_dataset(
    drop_duplicates: bool = True,
    fill_numeric: str = "median",
    fill_categorical: str = "Unknown",
    clip_outliers: bool = True,
    drop_na_subset: str = "",
) -> str:
    """按声明式参数清洗数据集,清洗结果会写回上下文并落盘。

    参数:
        drop_duplicates: 是否删除完全重复行
        fill_numeric: 数值列缺失填充策略 median / mean / zero
        fill_categorical: 文本列缺失填充值
        clip_outliers: 是否对营收/销量列做 IQR 截断
        drop_na_subset: 逗号分隔的列名,这些列有缺失则直接删行
    """
    df = get_dataset().copy()
    before = len(df)
    log: list[str] = []

    # 1) 日期列规范化
    for col in df.columns:
        if _is_date_col(col):
            parsed = _parse_date_series(df[col])
            if parsed.notna().any() and not pd.api.types.is_datetime64_any_dtype(df[col]):
                df[col] = parsed
                log.append(f"`{col}` → 解析为日期类型")

    # 2) 数值列规范化
    numeric_aliases = set(_COL_ALIASES["revenue"] + _COL_ALIASES["cost"] + _COL_ALIASES["units"])
    for col in df.columns:
        if str(col).strip().lower() in numeric_aliases:
            df[col] = pd.to_numeric(df[col], errors="coerce")
            log.append(f"`{col}` → 转为数值类型")

    # 3) 去重
    if drop_duplicates:
        removed = int(df.duplicated().sum())
        if removed:
            df = df.drop_duplicates()
            log.append(f"删除完全重复行 {removed} 条")

    # 4) 按列删空
    if drop_na_subset.strip():
        cols = [c.strip() for c in drop_na_subset.split(",") if c.strip()]
        cols = [c for c in cols if c in df.columns]
        if cols:
            removed = int(df[cols].isna().any(axis=1).sum())
            df = df.dropna(subset=cols)
            log.append(f"删除关键列 {cols} 缺失的行 {removed} 条")

    # 5) 缺失值填充
    filled_num = 0
    for col in df.select_dtypes(include=[np.number]).columns:
        if df[col].isna().any():
            if fill_numeric == "mean":
                value = df[col].mean()
            elif fill_numeric == "zero":
                value = 0
            else:
                value = df[col].median()
            filled_num += int(df[col].isna().sum())
            df[col] = df[col].fillna(value)
    if filled_num:
        log.append(f"数值缺失填充 {filled_num} 个(策略:{fill_numeric})")

    filled_cat = 0
    for col in df.select_dtypes(include=["object"]).columns:
        if df[col].isna().any():
            filled_cat += int(df[col].isna().sum())
            df[col] = df[col].fillna(fill_categorical)
    if filled_cat:
        log.append(f"文本缺失填充 {filled_cat} 个(值:{fill_categorical})")

    # 6) 离群截断
    if clip_outliers:
        for logical in ("revenue", "units"):
            try:
                col = _resolve_col(logical, df)
            except ValueError:
                continue
            q1, q3 = df[col].quantile(0.25), df[col].quantile(0.75)
            iqr = q3 - q1
            if iqr <= 0:
                continue
            lower, upper = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            hits = int(((df[col] < lower) | (df[col] > upper)).sum())
            if hits:
                df[col] = df[col].clip(lower, upper)
                log.append(f"`{col}` 截断离群值 {hits} 个 → [{lower:,.1f}, {upper:,.1f}]")

    # 写回上下文 + 落盘清洗版本(原始版本通过 source_version 保留追溯关系)
    from data_layer import DATA_VERSION, SOURCE_VERSION, ensure_dataset_metadata, get_repository

    source_version = str(df.get(DATA_VERSION, pd.Series(["unknown"])).iloc[0])
    df = ensure_dataset_metadata(df)
    df[SOURCE_VERSION] = source_version
    set_dataset(df, source=f"{get_source()} (cleaned:{df[DATA_VERSION].iloc[0]})")

    settings.ensure_dirs()
    target = settings.cleaned_dir / f"sales_cleaned_{df[DATA_VERSION].iloc[0]}.csv"
    df.to_csv(target, index=False, encoding="utf-8-sig")
    storage_target = get_repository().save_cleaned(df)

    if not log:
        log.append("数据本身很干净,未做任何改动")
    body = "\n".join(f"- {item}" for item in log)
    return (
        f"清洗完成:{before} 行 → {len(df)} 行(减少 {before - len(df)} 行)\n\n"
        f"{body}\n\n清洗后数据已保存至:`{target}`\n存储记录:`{storage_target}`\n数据版本:`{df[DATA_VERSION].iloc[0]}`"
    )


# --------------------------------------------------------------------------- #
# 工具 8:可视化
# --------------------------------------------------------------------------- #


@tool
def render_chart(
    chart_type: str,
    x: str,
    y: str = "revenue",
    title: str = "",
    top_n: int = 10,
) -> str:
    """生成图表并保存为 PNG,返回文件相对路径供报告引用。

    参数:
        chart_type: line(趋势) / bar(排名) / pie(占比) / scatter(散点)
        x: 横轴字段(通常是 date / region / category)
        y: 纵轴指标
    """
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams["font.sans-serif"] = [
        "Microsoft YaHei",
        "SimHei",
        "Noto Sans CJK SC",
        "WenQuanYi Zen Hei",
        "DejaVu Sans",
    ]
    plt.rcParams["axes.unicode_minus"] = False

    df = get_dataset()
    x_key = _resolve_col(x, df)
    y_key = _metric_col(df, y)
    work = df.copy()
    work["_y"] = pd.to_numeric(work[y_key], errors="coerce").fillna(0)

    is_date = pd.api.types.is_datetime64_any_dtype(work[x_key]) or "date" in str(
        x_key
    ).lower() or any(a in str(x_key).lower() for a in ("日期", "时间"))
    if is_date:
        if not pd.api.types.is_datetime64_any_dtype(work[x_key]):
            work[x_key] = _parse_date_series(work[x_key])
        agg = work.groupby(work[x_key].dt.to_period("M"))["_y"].sum()
        agg.index = agg.index.astype(str)
    else:
        agg = work.groupby(x_key)["_y"].sum().sort_values(ascending=False).head(int(top_n))

    settings.ensure_dirs()
    fig, ax = plt.subplots(figsize=(9, 4.5), dpi=120)
    kind = chart_type.lower()
    if kind == "pie":
        ax.pie(agg.values, labels=agg.index, autopct="%1.1f%%", startangle=90)
        ax.axis("equal")
    elif kind == "scatter":
        plot = work
        if len(plot) > 5000:  # 10 万级数据散点全画既慢又糊,抽样到 5000 点
            plot = plot.sample(5000, random_state=0)
        ax.scatter(plot[x_key], plot["_y"], alpha=0.6, s=12)
        ax.set_xlabel(str(x_key))
        ax.set_ylabel(str(y_key))
    else:
        if kind == "line":
            ax.plot(agg.index, agg.values, marker="o", linewidth=1.8, color="#534AB7")
        else:
            ax.bar([str(i) for i in agg.index], agg.values, color="#378ADD")
        ax.tick_params(axis="x", rotation=45, labelsize=8)
        ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.set_title(title or f"{y_key} by {x_key}")
    fig.tight_layout()

    stamp = datetime.now().strftime("%H%M%S%f")[:9]
    path = settings.charts_dir / f"{kind}_{x_key}_{stamp}.png"
    fig.savefig(path)
    plt.close(fig)
    return json.dumps({"chart_path": str(path), "points": int(len(agg))}, ensure_ascii=False)


# --------------------------------------------------------------------------- #
# 工具 9:预测
# --------------------------------------------------------------------------- #


@tool
def forecast_series(
    date_col: str, metric: str, horizon: int = 3, method: str = "arima"
) -> str:
    """对时间序列做未来 N 期预测。

    参数:
        horizon: 预测期数(月)
        method: arima / holt_winters / moving_average
    """
    df = get_dataset()
    date_key = _resolve_col(date_col, df)
    value_key = _metric_col(df, metric)
    work = df.copy()
    work[date_key] = _parse_date_series(work[date_key])
    work["_v"] = pd.to_numeric(work[value_key], errors="coerce").fillna(0)
    series = work.groupby(work[date_key].dt.to_period("M"))["_v"].sum()
    series.index = series.index.astype(str)
    if len(series) < 4:
        return f"数据点不足({len(series)} 个月),至少需要 4 个月才能预测。"

    method = method.lower()
    x_axis = np.arange(len(series))
    last = series.index[-1]
    future_labels = [
        (pd.Period(last, freq="M") + i).strftime("%Y-%m") for i in range(1, horizon + 1)
    ]

    used = method
    preds: list[float] = []
    try:
        if method == "arima":
            from statsmodels.tsa.arima.model import ARIMA

            model = ARIMA(series.values, order=(1, 1, 1)).fit()
            preds = list(np.asarray(model.forecast(horizon)))
        elif method == "holt_winters":
            from statsmodels.tsa.holtwinters import ExponentialSmoothing

            model = ExponentialSmoothing(series.values, trend="add", seasonal=None).fit()
            preds = list(np.asarray(model.forecast(horizon)))
        else:
            raise ImportError
    except Exception:  # noqa: BLE001 - 降级到移动平均
        used = "moving_average(fallback)"
        window = min(3, len(series))
        base = float(series.values[-window:].mean())
        slope = float(np.polyfit(x_axis[-window:], series.values[-window:], 1)[0]) if window >= 2 else 0.0
        preds = [base + slope * (i + 1) for i in range(horizon)]

    forecast_df = pd.DataFrame(
        {"月份": future_labels, f"{metric}预测": [round(float(p), 2) for p in preds]}
    )
    history_tbl = pd.DataFrame(
        {
            "月份": list(series.index)[-6:],
            f"{metric}实际": [round(float(v), 2) for v in series.values[-6:]],
        }
    )
    return (
        f"**方法**:{used} ｜ **预测期数**:{horizon}\n\n"
        f"近期实际值:\n\n{_md_table(history_tbl)}\n\n"
        f"预测结果:\n\n{_md_table(forecast_df)}"
    )


# --------------------------------------------------------------------------- #
# 工具 10:落盘报告
# --------------------------------------------------------------------------- #


@tool
def save_report(content: str, filename: str = "report", fmt: str = "md") -> str:
    """把 Markdown/HTML 正文保存到 output/reports/。

    参数:
        fmt: md 或 html
    """
    settings.ensure_dirs()
    fmt = fmt.lower().lstrip(".")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe = "".join(ch for ch in filename if ch.isalnum() or ch in "-_") or "report"
    path = settings.reports_dir / f"{safe}_{stamp}.{fmt}"
    if fmt == "html" and not content.lstrip().lower().startswith(("<!doctype", "<html")):
        content = (
            "<!doctype html><html lang='zh'><head><meta charset='utf-8'>"
            "<style>body{font-family:system-ui,-apple-system,'Microsoft YaHei',sans-serif;"
            "max-width:900px;margin:40px auto;padding:0 20px;line-height:1.7;color:#2C2C2A;}"
            "table{border-collapse:collapse;width:100%;}th,td{border:1px solid #B4B2A9;"
            "padding:6px 10px;text-align:left;font-size:14px;}th{background:#F1EFE8;}"
            "img{max-width:100%;}h1{font-size:22px;}h2{font-size:18px;}</style></head>"
            f"<body>{content}</body></html>"
        )
    path.write_text(content, encoding="utf-8")
    return str(path)


# 供 Agent 绑定使用的工具清单
ALL_TOOLS: Sequence[Any] = (
    load_sales_data,
    profile_dataset,
    compute_kpis,
    group_summary,
    compare_periods,
    detect_anomalies,
    clean_dataset,
    render_chart,
    forecast_series,
    save_report,
)
