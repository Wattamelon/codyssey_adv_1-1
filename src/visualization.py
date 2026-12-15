"""Reusable statistics and static figures for the Online Retail analysis."""

from __future__ import annotations

import inspect
import os
import tempfile
from pathlib import Path
from typing import Dict, Mapping, Optional, Sequence, Tuple, Union

os.environ.setdefault(
    "MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "codyssey-matplotlib-cache")
)
os.environ.setdefault(
    "XDG_CACHE_HOME", str(Path(tempfile.gettempdir()) / "codyssey-xdg-cache")
)

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns


PathLike = Union[str, Path]


def calculate_descriptive_statistics(
    frame: pd.DataFrame,
    columns: Sequence[str],
    dataset: str,
    units: Optional[Mapping[str, str]] = None,
    ddof: int = 1,
) -> pd.DataFrame:
    """Return explicit descriptive statistics for numeric columns."""

    if ddof < 0:
        raise ValueError("ddof must be non-negative")
    missing = set(columns).difference(frame.columns)
    if missing:
        raise KeyError(f"Missing descriptive-stat columns: {sorted(missing)}")
    rows = []
    for column in columns:
        numeric = pd.to_numeric(frame[column], errors="coerce")
        values = numeric.dropna()
        if values.empty:
            raise ValueError(f"No numeric observations for {column!r}")
        array = values.to_numpy(dtype=float)
        if not np.isfinite(array).all():
            raise ValueError(f"Non-finite observations for {column!r}")
        rows.append(
            {
                "dataset": dataset,
                "variable": column,
                "unit": (units or {}).get(column, ""),
                "count": int(values.size),
                "missing": int(numeric.isna().sum()),
                "mean": float(values.mean()),
                "median": float(values.median()),
                "std": float(values.std(ddof=ddof)) if len(values) > ddof else np.nan,
                "std_ddof": int(ddof),
                "q1": float(values.quantile(0.25)),
                "q3": float(values.quantile(0.75)),
                "min": float(values.min()),
                "max": float(values.max()),
                "skew": float(values.skew()) if len(values) >= 3 else np.nan,
            }
        )
    return pd.DataFrame(rows)


def calculate_pairwise_correlations(
    frame: pd.DataFrame,
    pairs: Sequence[Tuple[str, str]],
    dataset: str,
) -> pd.DataFrame:
    """Calculate Pearson and Spearman coefficients with explicit NaN reasons."""

    rows = []
    for left, right in pairs:
        missing = {left, right}.difference(frame.columns)
        if missing:
            raise KeyError(f"Missing correlation columns: {sorted(missing)}")
        pair = frame.loc[:, [left, right]].apply(pd.to_numeric, errors="coerce")
        finite = np.isfinite(pair[left]) & np.isfinite(pair[right])
        pair = pair.loc[finite].dropna()
        if len(pair) < 2:
            status = "insufficient_observations"
            pearson = np.nan
            spearman = np.nan
        elif pair[left].nunique() < 2 or pair[right].nunique() < 2:
            status = "constant_variable"
            pearson = np.nan
            spearman = np.nan
        else:
            status = "ok"
            pearson = float(pair[left].corr(pair[right], method="pearson"))
            spearman = float(pair[left].corr(pair[right], method="spearman"))
        rows.append(
            {
                "dataset": dataset,
                "variable_x": left,
                "variable_y": right,
                "valid_observations": int(len(pair)),
                "pearson": pearson,
                "spearman": spearman,
                "status": status,
            }
        )
    return pd.DataFrame(rows)


def calculate_monthly_sales(
    valid_transactions: pd.DataFrame,
    date_col: str = "order_date",
    amount_col: str = "amount",
    order_col: str = "order_id",
    customer_col: str = "customer_id",
) -> pd.DataFrame:
    """Aggregate valid line amounts by calendar month, filling missing months."""

    required = {date_col, amount_col, order_col, customer_col}
    missing = required.difference(valid_transactions.columns)
    if missing:
        raise KeyError(f"Missing monthly-sales columns: {sorted(missing)}")
    if valid_transactions.empty:
        raise ValueError("Cannot calculate monthly sales from empty data")

    working = valid_transactions.loc[:, list(required)].copy()
    working[date_col] = pd.to_datetime(working[date_col], errors="coerce")
    working[amount_col] = pd.to_numeric(working[amount_col], errors="coerce")
    if working[[date_col, amount_col]].isna().any().any():
        raise ValueError("Monthly sales input contains invalid date or amount values")
    if not np.isfinite(working[amount_col].to_numpy(dtype=float)).all():
        raise ValueError("Monthly sales amount contains non-finite values")

    working["period"] = working[date_col].dt.to_period("M")
    grouped = working.groupby("period", observed=True).agg(
        sales=(amount_col, "sum"),
        line_count=(amount_col, "size"),
        order_count=(order_col, "nunique"),
        customer_count=(customer_col, "nunique"),
    )
    periods = pd.period_range(
        working["period"].min(), working["period"].max(), freq="M"
    )
    monthly = grouped.reindex(periods, fill_value=0).rename_axis("period").reset_index()
    monthly["month_start"] = monthly["period"].dt.to_timestamp()
    monthly["year_month"] = monthly["period"].astype(str)
    monthly["is_partial_month"] = False
    monthly.loc[monthly.index[[0, -1]], "is_partial_month"] = True
    return monthly.loc[
        :,
        [
            "month_start",
            "year_month",
            "sales",
            "line_count",
            "order_count",
            "customer_count",
            "is_partial_month",
        ],
    ]


def _style() -> None:
    sns.set_theme(style="whitegrid", context="notebook")
    plt.rcParams.update(
        {
            "font.family": "DejaVu Sans",
            "axes.titleweight": "bold",
            "axes.titlesize": 13,
            "figure.dpi": 120,
        }
    )


def _save_and_close(fig: plt.Figure, path: PathLike) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        fig.tight_layout()
        fig.savefig(destination, dpi=160, bbox_inches="tight", facecolor="white")
    finally:
        plt.close(fig)
    return destination


def plot_monetary_histogram(rfm: pd.DataFrame, path: PathLike) -> Path:
    _style()
    values = pd.to_numeric(rfm["monetary"], errors="raise")
    fig, ax = plt.subplots(figsize=(9, 5.5))
    sns.histplot(np.log1p(values), bins=50, color="#3274A1", ax=ax)
    ax.axvline(np.log1p(values.median()), color="#C44E52", linestyle="--", label="Median")
    ax.set_title("Customer Monetary Distribution")
    ax.set_xlabel("log1p(Monetary, GBP)")
    ax.set_ylabel("Customers")
    ax.legend(frameon=False)
    ax.text(
        0.99,
        0.96,
        f"Raw median: £{values.median():,.2f}\nRaw maximum: £{values.max():,.2f}",
        transform=ax.transAxes,
        ha="right",
        va="top",
        bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.88},
    )
    return _save_and_close(fig, path)


def plot_amount_boxplot_before_after(
    before: pd.Series,
    after: pd.Series,
    upper_bound: float,
    outlier_count: int,
    path: PathLike,
) -> Path:
    _style()
    before_values = pd.to_numeric(before, errors="raise").to_numpy(dtype=float)
    after_values = pd.to_numeric(after, errors="raise").to_numpy(dtype=float)
    if len(before_values) != len(after_values):
        raise ValueError("Before/after boxplot populations must have equal size")
    fig, ax = plt.subplots(figsize=(8, 5.8))
    label_parameter = (
        "tick_labels" if "tick_labels" in inspect.signature(ax.boxplot).parameters else "labels"
    )
    boxes = ax.boxplot(
        [before_values, after_values],
        patch_artist=True,
        showfliers=False,
        medianprops={"color": "#222222", "linewidth": 1.5},
        **{label_parameter: ["Original amount", "IQR-clipped amount"]},
    )
    for patch, color in zip(boxes["boxes"], ["#DD8452", "#55A868"]):
        patch.set_facecolor(color)
        patch.set_alpha(0.8)
    ax.set_yscale("log")
    maxima = [float(before_values.max()), float(after_values.max())]
    positive_minimum = float(
        min(before_values[before_values > 0].min(), after_values[after_values > 0].min())
    )
    ax.set_ylim(positive_minimum * 0.5, max(maxima) * 4.0)
    ax.scatter([1, 2], maxima, marker="D", s=42, color="#C44E52", zorder=4)
    for position, maximum in zip([1, 2], maxima):
        ax.annotate(
            f"Max £{maximum:,.2f}",
            xy=(position, maximum),
            xytext=(7, 5),
            textcoords="offset points",
            fontsize=9,
        )
    ax.set_title("Valid Line Amount Before and After IQR Clipping")
    ax.set_xlabel("Treatment (same transaction population)")
    ax.set_ylabel("Line amount (GBP, log scale)")
    ax.text(
        0.98,
        0.96,
        f"Upper boundary: £{upper_bound:,.3f}\nClipped rows: {outlier_count:,}\nIndividual fliers hidden",
        transform=ax.transAxes,
        ha="right",
        va="top",
        bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.88},
    )
    return _save_and_close(fig, path)


def plot_segment_bar(segment_summary: pd.DataFrame, path: PathLike) -> Path:
    _style()
    data = segment_summary.sort_values("customer_count", ascending=True)
    fig, ax = plt.subplots(figsize=(8.5, 5.5))
    bars = ax.barh(data["segment"], data["customer_count"], color="#4C72B0")
    ax.bar_label(bars, labels=[f"{value:,}" for value in data["customer_count"]], padding=4)
    ax.set_title("Customers by RFM Segment")
    ax.set_xlabel("Customers")
    ax.set_ylabel("Segment")
    ax.set_xlim(0, data["customer_count"].max() * 1.14)
    return _save_and_close(fig, path)


def plot_correlation_heatmap(
    correlation_matrix: pd.DataFrame, path: PathLike
) -> Path:
    _style()
    fig, ax = plt.subplots(figsize=(7, 5.8))
    sns.heatmap(
        correlation_matrix,
        annot=True,
        fmt=".3f",
        cmap="vlag",
        vmin=-1,
        vmax=1,
        center=0,
        square=True,
        linewidths=0.5,
        cbar_kws={"label": "Pearson correlation"},
        ax=ax,
    )
    ax.set_title("Customer RFM Pearson Correlations")
    ax.set_xlabel("RFM variable")
    ax.set_ylabel("RFM variable")
    return _save_and_close(fig, path)


def plot_frequency_monetary_scatter(rfm: pd.DataFrame, path: PathLike) -> Path:
    _style()
    fig, ax = plt.subplots(figsize=(9, 6))
    sns.scatterplot(
        data=rfm,
        x="frequency",
        y="monetary",
        hue="segment",
        hue_order=["VIP", "Loyal", "New", "At Risk", "Promising", "Others"],
        palette="colorblind",
        alpha=0.5,
        s=24,
        linewidth=0,
        ax=ax,
    )
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_title("Order Frequency and Customer Monetary")
    ax.set_xlabel("Unique valid orders (log scale)")
    ax.set_ylabel("Monetary (GBP, log scale)")
    ax.legend(title="RFM segment", frameon=False, bbox_to_anchor=(1.02, 1), loc="upper left")
    return _save_and_close(fig, path)


def plot_monthly_sales(monthly: pd.DataFrame, path: PathLike) -> Path:
    _style()
    fig, ax = plt.subplots(figsize=(11, 5.8))
    ax.plot(
        monthly["month_start"],
        monthly["sales"],
        color="#4C72B0",
        marker="o",
        markersize=4,
        linewidth=2,
        label="Monthly valid-purchase amount",
    )
    partial = monthly["is_partial_month"].astype(bool)
    ax.scatter(
        monthly.loc[partial, "month_start"],
        monthly.loc[partial, "sales"],
        facecolors="white",
        edgecolors="#C44E52",
        s=65,
        linewidths=1.5,
        label="Partial boundary month",
        zorder=3,
    )
    ax.set_title("Monthly Valid-Purchase Amount")
    ax.set_xlabel("Order month")
    ax.set_ylabel("Amount (GBP)")
    ax.ticklabel_format(axis="y", style="plain")
    ax.legend(frameon=False)
    fig.autofmt_xdate(rotation=45)
    return _save_and_close(fig, path)


def generate_required_figures(
    rfm: pd.DataFrame,
    segment_summary: pd.DataFrame,
    eda_valid: pd.DataFrame,
    outlier_report: Mapping[str, object],
    correlation_matrix: pd.DataFrame,
    monthly_sales: pd.DataFrame,
    output_dir: PathLike,
) -> Dict[str, str]:
    """Generate the six required figures and return their paths."""

    output = Path(output_dir)
    figures = {
        "histogram": plot_monetary_histogram(rfm, output / "01_histogram.png"),
        "boxplot": plot_amount_boxplot_before_after(
            eda_valid["amount"],
            eda_valid["amount_eda"],
            float(outlier_report["upper_bound"]),
            int(outlier_report["outlier_rows"]),
            output / "02_boxplot_before_after.png",
        ),
        "bar": plot_segment_bar(segment_summary, output / "03_segment_bar.png"),
        "heatmap": plot_correlation_heatmap(
            correlation_matrix, output / "04_correlation_heatmap.png"
        ),
        "scatter": plot_frequency_monetary_scatter(
            rfm, output / "05_scatter.png"
        ),
        "line": plot_monthly_sales(monthly_sales, output / "06_monthly_sales.png"),
    }
    return {name: str(path) for name, path in figures.items()}
