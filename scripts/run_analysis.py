"""Run the configured transaction analysis through Phase 05."""

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path
from typing import Optional, Sequence

import numpy as np
import pandas as pd


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    default_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--project-root",
        type=Path,
        default=default_root,
        help="Project root; defaults to the directory above scripts/",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=Path("config/analysis.json"),
        help="Config path, relative to project root unless absolute",
    )
    parser.add_argument(
        "--data",
        type=Path,
        help="Optional transaction input override",
    )
    return parser.parse_args(argv)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    project_root = args.project_root.expanduser().resolve()
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

    from src.pipeline import DataAnalyzer
    from src.visualization import (
        calculate_descriptive_statistics,
        calculate_monthly_sales,
        calculate_pairwise_correlations,
        generate_required_figures,
    )

    analyzer = DataAnalyzer(
        data_path=args.data,
        config_path=args.config,
        project_root=project_root,
    )
    frame = analyzer.load_data(validate_expected_shape=args.data is None)

    output_dir = project_root / "outputs" / "tables"
    output_dir.mkdir(parents=True, exist_ok=True)

    frame.head(10).to_csv(output_dir / "data_head.csv", index=False)

    info_buffer = io.StringIO()
    frame.info(buf=info_buffer, memory_usage="deep", show_counts=True)
    (output_dir / "data_info.txt").write_text(
        info_buffer.getvalue(), encoding="utf-8"
    )

    description = frame.describe(include="all")
    description.to_csv(output_dir / "data_describe.csv")

    dtypes = pd.DataFrame(
        {
            "column": frame.columns,
            "dtype": [str(dtype) for dtype in frame.dtypes],
            "non_null": [int(frame[column].notna().sum()) for column in frame.columns],
            "missing": [int(frame[column].isna().sum()) for column in frame.columns],
        }
    )
    dtypes.to_csv(output_dir / "data_dtypes.csv", index=False)

    missing = (
        frame.isna()
        .sum()
        .rename("missing_count")
        .to_frame()
        .assign(missing_rate=lambda table: table["missing_count"] / len(frame))
        .reset_index(names="column")
    )
    missing.to_csv(output_dir / "missing_values.csv", index=False)

    if analyzer.image_map_df is not None:
        analyzer.image_map_df.head(10).to_csv(
            output_dir / "product_image_map_head.csv", index=False
        )

    (output_dir / "load_summary.json").write_text(
        json.dumps(analyzer.quality_report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    quality_policy = analyzer.config["quality_policy"]
    imputation_policy = quality_policy["product_name_imputation"]
    group_column = imputation_policy["group_column"]
    target_column = imputation_policy["target_column"]
    group_before = (
        frame.groupby(group_column, dropna=False)[target_column]
        .agg(rows_before="size", missing_before=lambda values: int(values.isna().sum()))
        .reset_index()
    )
    group_before["all_missing_before"] = (
        group_before["rows_before"] == group_before["missing_before"]
    )

    cleaned = analyzer.handle_missing_values(
        strategy=imputation_policy["strategy"],
        group_col=group_column,
        target_col=target_column,
        fallback_strategy=imputation_policy["fallback_strategy"],
        fallback_value=imputation_policy["fallback_value"],
        drop_duplicates=quality_policy["duplicate_action"] == "keep_first_in_analysis_copy",
    )
    group_after = (
        cleaned.groupby(group_column, dropna=False)[target_column]
        .agg(rows_after="size", missing_after=lambda values: int(values.isna().sum()))
        .reset_index()
    )
    group_missing = group_before.merge(
        group_after, on=group_column, how="outer", validate="one_to_one"
    )
    group_missing.to_csv(output_dir / "group_missing_product_name.csv", index=False)

    all_columns = sorted(set(frame.columns).union(cleaned.columns))
    missing_comparison = pd.DataFrame(
        {
            "column": all_columns,
            "missing_before": [
                int(frame[column].isna().sum()) if column in frame else pd.NA
                for column in all_columns
            ],
            "missing_after": [
                int(cleaned[column].isna().sum()) if column in cleaned else pd.NA
                for column in all_columns
            ],
            "rate_before": [
                float(frame[column].isna().mean()) if column in frame else pd.NA
                for column in all_columns
            ],
            "rate_after": [
                float(cleaned[column].isna().mean()) if column in cleaned else pd.NA
                for column in all_columns
            ],
        }
    )
    missing_comparison.to_csv(output_dir / "missing_before_after.csv", index=False)

    cleaning = analyzer.quality_history["cleaning"]
    duplicate_summary = pd.DataFrame(
        [
            {
                "rows_before": cleaning["rows_before"],
                "duplicate_rows_detected": cleaning["duplicate_rows_detected"],
                "duplicate_rows_removed": cleaning["duplicate_rows_removed"],
                "rows_after": cleaning["rows_after"],
                "duplicate_amount_removed": cleaning["duplicate_amount_removed"],
            }
        ]
    )
    duplicate_summary.to_csv(output_dir / "duplicate_summary.csv", index=False)

    exclusion_rows = [
        {
            "reason": "missing_customer_otherwise_positive_purchase",
            "rows": cleaning["customer_missing_positive_purchase_rows"],
            "amount": cleaning["customer_missing_positive_purchase_amount"],
            "exclusive_category": True,
        },
        {
            "reason": "cancellation_prefix",
            "rows": int(cleaned["is_cancellation"].sum()),
            "amount": float(cleaned.loc[cleaned["is_cancellation"], "amount"].sum()),
            "exclusive_category": False,
        },
        {
            "reason": "negative_quantity_return",
            "rows": int(cleaned["is_return"].sum()),
            "amount": float(cleaned.loc[cleaned["is_return"], "amount"].sum()),
            "exclusive_category": False,
        },
        {
            "reason": "nonpositive_price",
            "rows": int((cleaned["unit_price"] <= 0).sum()),
            "amount": float(cleaned.loc[cleaned["unit_price"] <= 0, "amount"].sum()),
            "exclusive_category": False,
        },
        {
            "reason": "valid_purchase_after_duplicates",
            "rows": cleaning["valid_purchase_rows_after_duplicates"],
            "amount": cleaning["valid_purchase_amount_after_duplicates"],
            "exclusive_category": True,
        },
    ]
    pd.DataFrame(exclusion_rows).to_csv(
        output_dir / "quality_exclusions.csv", index=False
    )

    outlier_policy = quality_policy["outlier"]
    eda = analyzer.treat_outliers(
        column=outlier_policy["column"],
        threshold=outlier_policy["threshold"],
        method=outlier_policy["treatment"],
        output_col=outlier_policy["output_column"],
        valid_only=outlier_policy["population"].startswith("valid_purchase"),
    )
    outlier_report = analyzer.outlier_reports[outlier_policy["column"]]
    pd.DataFrame([outlier_report]).to_csv(output_dir / "iqr_amount_report.csv", index=False)

    valid_scope = eda["is_valid_purchase"].astype(bool)
    amount_describe = pd.DataFrame(
        {
            "amount_before": eda.loc[valid_scope, "amount"].describe(),
            "amount_after": eda.loc[valid_scope, "amount_eda"].describe(),
        }
    )
    amount_describe.to_csv(output_dir / "amount_iqr_describe.csv")

    comparison_path = project_root / "data" / "processed" / "amount_iqr_comparison.csv.gz"
    comparison_path.parent.mkdir(parents=True, exist_ok=True)
    eda.loc[
        valid_scope,
        [
            "source_sheet",
            "source_row_number",
            "order_id",
            "product_id",
            "customer_id",
            "amount",
            "amount_eda",
            "amount_is_outlier",
        ],
    ].to_csv(
        comparison_path,
        index=False,
        compression={"method": "gzip", "mtime": 0},
    )

    phase_three_report = {
        "load": analyzer.quality_report,
        "processing": analyzer.quality_history,
        "artifacts": {
            "amount_comparison": str(comparison_path.relative_to(project_root)),
        },
    }
    (output_dir / "quality_report_phase03.json").write_text(
        json.dumps(phase_three_report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    featured = analyzer.engineer_features(
        text_col="product_name",
        date_col="order_date",
        ddof=int(analyzer.config["image_policy"]["statistics_ddof"]),
    )
    if analyzer.image_features_df is None:
        raise RuntimeError("Image feature table was not created")
    analyzer.image_features_df.to_csv(output_dir / "image_features.csv", index=False)

    feature_columns = [
        "product_name_length",
        "product_name_word_count",
        "order_month",
        "order_weekday",
        "image_mean",
        "image_std",
    ]
    featured.loc[:, feature_columns].describe().to_csv(
        output_dir / "multimodal_feature_describe.csv"
    )
    featured.head(10).to_csv(output_dir / "multimodal_feature_head.csv", index=False)
    (output_dir / "multimodal_feature_summary.json").write_text(
        json.dumps(analyzer.feature_report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    feature_metric_rows = []
    for metric, value in analyzer.feature_report.items():
        if isinstance(value, (dict, list)):
            serialized = json.dumps(value, ensure_ascii=False, sort_keys=True)
        else:
            serialized = value
        feature_metric_rows.append({"metric": metric, "value": serialized})
    pd.DataFrame(feature_metric_rows).to_csv(
        output_dir / "multimodal_feature_summary.csv", index=False
    )

    featured_path = project_root / analyzer.config["paths"]["processed_transactions"]
    featured_path.parent.mkdir(parents=True, exist_ok=True)
    featured.to_csv(
        featured_path,
        index=False,
        compression={"method": "gzip", "mtime": 0},
    )

    phase_four_report = {
        "quality": phase_three_report,
        "features": analyzer.feature_report,
        "artifacts": {
            "image_features": "outputs/tables/image_features.csv",
            "featured_transactions": str(featured_path.relative_to(project_root)),
        },
    }
    (output_dir / "feature_report_phase04.json").write_text(
        json.dumps(phase_four_report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    rfm_config = analyzer.config["rfm"]
    rfm = analyzer.calculate_rfm(
        customer_col="customer_id",
        date_col="order_date",
        amount_col="amount",
        order_col="order_id",
        reference_date=analyzer.config["data_contract"]["reference_date"],
        start_date=analyzer.config["data_contract"]["analysis_start"],
        end_date=analyzer.config["data_contract"]["analysis_end"],
        quantiles=int(rfm_config["score_quantiles"]),
    )
    if analyzer.segment_summary_df is None:
        raise RuntimeError("Segment summary was not created")
    rfm.to_csv(output_dir / "rfm_customers.csv", index=False)
    analyzer.segment_summary_df.to_csv(
        output_dir / "segment_summary.csv", index=False
    )
    (output_dir / "rfm_report_phase05.json").write_text(
        json.dumps(analyzer.rfm_report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    valid_transactions = cleaned.loc[cleaned["is_valid_purchase"].astype(bool)].copy()
    transaction_statistics = calculate_descriptive_statistics(
        valid_transactions,
        columns=["quantity", "unit_price", "amount"],
        dataset="valid_transaction_lines",
        units={"quantity": "units", "unit_price": "GBP/unit", "amount": "GBP"},
        ddof=1,
    )
    rfm_statistics = calculate_descriptive_statistics(
        rfm,
        columns=["recency", "frequency", "monetary"],
        dataset="rfm_customers",
        units={"recency": "days", "frequency": "orders", "monetary": "GBP"},
        ddof=1,
    )
    descriptive_statistics = pd.concat(
        [transaction_statistics, rfm_statistics], ignore_index=True
    )
    descriptive_statistics.to_csv(
        output_dir / "descriptive_statistics.csv", index=False
    )

    correlation_pairs = calculate_pairwise_correlations(
        rfm,
        pairs=[
            ("recency", "frequency"),
            ("recency", "monetary"),
            ("frequency", "monetary"),
        ],
        dataset="rfm_customers",
    )
    correlation_pairs.to_csv(output_dir / "correlation_pairs.csv", index=False)
    correlation_matrix = rfm.loc[:, ["recency", "frequency", "monetary"]].corr(
        method="pearson"
    )
    correlation_matrix.to_csv(output_dir / "correlation_matrix.csv")

    monthly_sales = calculate_monthly_sales(valid_transactions)
    monthly_sales.to_csv(output_dir / "monthly_sales.csv", index=False)
    monthly_total = float(monthly_sales["sales"].sum())
    valid_total = float(valid_transactions["amount"].sum())
    if not np.isclose(monthly_total, valid_total):
        raise RuntimeError(
            "Monthly sales do not reconcile to valid transaction amount: "
            f"{monthly_total} != {valid_total}"
        )

    if analyzer.eda_df is None:
        raise RuntimeError("EDA before/after state was not created")
    eda_valid = analyzer.eda_df.loc[
        analyzer.eda_df["is_valid_purchase"].astype(bool)
    ]
    figure_dir = project_root / "outputs" / "figures"
    figure_paths = generate_required_figures(
        rfm=rfm,
        segment_summary=analyzer.segment_summary_df,
        eda_valid=eda_valid,
        outlier_report=outlier_report,
        correlation_matrix=correlation_matrix,
        monthly_sales=monthly_sales,
        output_dir=figure_dir,
    )
    expected_figure_names = {
        "01_histogram.png",
        "02_boxplot_before_after.png",
        "03_segment_bar.png",
        "04_correlation_heatmap.png",
        "05_scatter.png",
        "06_monthly_sales.png",
    }
    generated_names = {Path(path).name for path in figure_paths.values()}
    if generated_names != expected_figure_names:
        raise RuntimeError("Required Phase 06 figure set is incomplete")

    phase_six_report = {
        "statistics": {
            "standard_deviation_ddof": 1,
            "descriptive_variable_count": int(len(descriptive_statistics)),
            "correlation_pair_count": int(len(correlation_pairs)),
            "correlation_method_primary": "pearson",
            "correlation_method_robustness_check": "spearman",
        },
        "monthly_sales": {
            "months": int(len(monthly_sales)),
            "zero_sales_months": int((monthly_sales["sales"] == 0).sum()),
            "partial_boundary_months": monthly_sales.loc[
                monthly_sales["is_partial_month"], "year_month"
            ].tolist(),
            "monthly_total": monthly_total,
            "valid_transaction_total": valid_total,
            "totals_match": bool(np.isclose(monthly_total, valid_total)),
        },
        "boxplot": {
            "same_population_rows": int(len(eda_valid)),
            "iqr_upper_bound": float(outlier_report["upper_bound"]),
            "clipped_rows": int(outlier_report["outlier_rows"]),
            "shared_axis": "GBP log scale",
            "individual_fliers_rendered": False,
            "original_and_clipped_maxima_rendered": True,
        },
        "font_policy": {
            "font": "DejaVu Sans",
            "labels": "English labels used for portable rendering",
        },
        "figures": {
            name: str(Path(path).relative_to(project_root))
            for name, path in figure_paths.items()
        },
    }
    (output_dir / "visualization_report_phase06.json").write_text(
        json.dumps(phase_six_report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(
        f"Loaded {len(frame):,} rows x {frame.shape[1]} columns "
        f"from {analyzer.data_path}"
    )
    print(
        f"Cleaned {len(cleaned):,} rows; imputed "
        f"{cleaning['missing_before'] - cleaning['missing_after']:,} values; "
        f"removed {cleaning['duplicate_rows_removed']:,} duplicate rows"
    )
    print(
        f"IQR amount outliers: {outlier_report['outlier_rows']:,} "
        f"of {outlier_report['non_null_rows']:,} valid rows"
    )
    print(
        f"Engineered {len(analyzer.image_features_df):,} product image rows and "
        f"{len(featured):,} featured transaction rows"
    )
    print(
        f"Calculated RFM for {len(rfm):,} customers across "
        f"{analyzer.rfm_report['nonempty_segment_count']} non-empty segments"
    )
    print(
        f"Generated {len(figure_paths)} figures and reconciled "
        f"£{monthly_total:,.3f} across {len(monthly_sales)} months"
    )
    print(f"Profile artifacts: {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
