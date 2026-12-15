from __future__ import annotations

import gzip
import json
import struct
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

from src.pipeline import DataAnalyzer, DataValidationError, SchemaValidationError
from src.visualization import (
    calculate_descriptive_statistics,
    calculate_monthly_sales,
    calculate_pairwise_correlations,
    generate_required_figures,
)


class DataAnalyzerLoaderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary_directory.name)
        (self.root / "config").mkdir()
        (self.root / "data" / "raw").mkdir(parents=True)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    @staticmethod
    def valid_frame() -> pd.DataFrame:
        return pd.DataFrame(
            {
                "Invoice": ["000001", "C00002", "000003"],
                "StockCode": ["00123", "00456", "00123"],
                "Description": ["Item A", "Item B", "Item A"],
                "Quantity": [2, -1, 1],
                "InvoiceDate": [
                    "2011-01-01 10:00:00",
                    "2011-01-02 10:00:00",
                    "2011-01-03 10:00:00",
                ],
                "Price": [3.5, 4.0, 3.5],
                "Customer ID": ["00042", "00043", "00042"],
                "Country": ["United Kingdom"] * 3,
            }
        )

    def write_idx_files(self, count: int = 4) -> None:
        images_path = self.root / "data" / "raw" / "images.gz"
        labels_path = self.root / "data" / "raw" / "labels.gz"
        pixels = np.arange(count * 4, dtype=np.uint8).reshape(count, 2, 2)
        labels = np.arange(count, dtype=np.uint8) % 10
        with gzip.open(images_path, "wb") as stream:
            stream.write(struct.pack(">IIII", 2051, count, 2, 2))
            stream.write(pixels.tobytes())
        with gzip.open(labels_path, "wb") as stream:
            stream.write(struct.pack(">II", 2049, count))
            stream.write(labels.tobytes())

    def write_project(self, frame: pd.DataFrame) -> None:
        workbook_path = self.root / "data" / "raw" / "transactions.xlsx"
        with pd.ExcelWriter(workbook_path, engine="openpyxl") as writer:
            frame.to_excel(writer, sheet_name="Transactions", index=False)
        self.write_idx_files()

        config = {
            "sources": {
                "transactions": {
                    "workbook_path": "data/raw/transactions.xlsx",
                    "sheets": ["Transactions"],
                },
                "fashion_mnist": {
                    "images_path": "data/raw/images.gz",
                    "labels_path": "data/raw/labels.gz",
                },
            },
            "paths": {
                "product_image_map": "data/interim/product_image_map.csv",
                "processed_transactions": "data/processed/output.csv.gz",
                "outputs": "outputs",
            },
            "column_mapping": {
                "Invoice": "order_id",
                "StockCode": "product_id",
                "Description": "product_name",
                "Quantity": "quantity",
                "InvoiceDate": "order_date",
                "Price": "unit_price",
                "Customer ID": "customer_id",
                "Country": "country",
            },
            "data_contract": {
                "expected_raw_rows": len(frame),
                "expected_raw_columns": 8,
            },
            "quality_policy": {"cancellation_order_prefix": "C"},
            "image_policy": {
                "random_seed": 42,
                "height": 2,
                "width": 2,
                "channels": 1,
                "dtype": "uint8",
                "pixel_min": 0,
                "pixel_max": 255,
            },
        }
        (self.root / "config" / "analysis.json").write_text(
            json.dumps(config), encoding="utf-8"
        )

    def analyzer(self) -> DataAnalyzer:
        return DataAnalyzer(project_root=self.root)

    def test_load_data_preserves_ids_rows_amount_and_state(self) -> None:
        self.write_project(self.valid_frame())
        analyzer = self.analyzer()

        result = analyzer.load_data()

        self.assertEqual(len(result), 3)
        self.assertEqual(result["order_id"].tolist(), ["000001", "C00002", "000003"])
        self.assertEqual(result["product_id"].tolist(), ["00123", "00456", "00123"])
        self.assertEqual(result["customer_id"].tolist(), ["00042", "00043", "00042"])
        self.assertAlmostEqual(result["amount"].sum(), 6.5)
        self.assertEqual(result["source_row_number"].tolist(), [2, 3, 4])
        self.assertEqual(result["is_cancellation"].tolist(), [False, True, False])
        self.assertEqual(result["is_valid_purchase"].tolist(), [True, False, True])
        self.assertEqual(result["image_index"].nunique(), 2)
        self.assertIs(result, analyzer.raw_df)
        self.assertIsNone(analyzer.cleaned_df)
        self.assertIsNone(analyzer.eda_df)
        self.assertIs(result, analyzer.df)

    def test_missing_required_column_raises_clear_error(self) -> None:
        frame = self.valid_frame().drop(columns="Country")
        self.write_project(frame)

        with self.assertRaisesRegex(SchemaValidationError, "Country"):
            self.analyzer().load_data(validate_expected_shape=False)

    def test_invalid_date_is_not_silently_dropped(self) -> None:
        frame = self.valid_frame()
        frame.loc[1, "InvoiceDate"] = "not-a-date"
        self.write_project(frame)

        with self.assertRaisesRegex(DataValidationError, "invalid datetimes"):
            self.analyzer().load_data()

    def test_duplicate_lookup_key_is_rejected(self) -> None:
        left = pd.DataFrame({"product_id": ["A", "B"], "amount": [1.0, 2.0]})
        right = pd.DataFrame(
            {"product_id": ["A", "A"], "image_index": [1, 2]}
        )

        with self.assertRaisesRegex(SchemaValidationError, "not unique"):
            DataAnalyzer.merge_many_to_one(
                left,
                right,
                on="product_id",
                amount_column="amount",
                lookup_name="test_lookup",
            )

    def test_missing_input_path_is_rejected(self) -> None:
        self.write_project(self.valid_frame())
        analyzer = DataAnalyzer(
            data_path="data/raw/does-not-exist.xlsx",
            project_root=self.root,
        )

        with self.assertRaisesRegex(FileNotFoundError, "Transaction data not found"):
            analyzer.load_data(validate_expected_shape=False)

    def test_group_mode_and_all_missing_group_fallback(self) -> None:
        frame = self.valid_frame()
        frame["Description"] = ["Item A", None, None]
        self.write_project(frame)
        analyzer = self.analyzer()
        analyzer.load_data()

        cleaned = analyzer.handle_missing_values(
            strategy="group_mode",
            group_col="product_id",
            target_col="product_name",
            fallback_strategy="constant",
            fallback_value="UNKNOWN PRODUCT",
        )

        self.assertEqual(
            cleaned["product_name"].tolist(),
            ["Item A", "UNKNOWN PRODUCT", "Item A"],
        )
        self.assertEqual(cleaned["product_name_was_missing"].tolist(), [False, True, True])
        self.assertEqual(analyzer.quality_history["cleaning"]["missing_after"], 0)

    def test_group_mean_and_all_missing_group_constant(self) -> None:
        self.write_project(self.valid_frame())
        analyzer = self.analyzer()
        analyzer.load_data()
        analyzer.raw_df["score"] = [1.0, np.nan, np.nan]

        cleaned = analyzer.handle_missing_values(
            strategy="group_mean",
            group_col="product_id",
            target_col="score",
            fallback_strategy="constant",
            fallback_value=99.0,
        )

        self.assertEqual(cleaned["score"].tolist(), [1.0, 99.0, 1.0])

    def test_cleaning_is_idempotent_and_preserves_raw(self) -> None:
        frame = pd.concat([self.valid_frame(), self.valid_frame().iloc[[0]]], ignore_index=True)
        self.write_project(frame)
        analyzer = self.analyzer()
        raw = analyzer.load_data()
        raw_rows = len(raw)

        first = analyzer.handle_missing_values()
        second = analyzer.handle_missing_values()

        self.assertEqual(raw_rows, 4)
        self.assertEqual(len(raw), 4)
        self.assertEqual(len(first), 3)
        self.assertEqual(len(second), 3)

    def test_iqr_boundaries_are_inclusive(self) -> None:
        self.write_project(self.valid_frame())
        analyzer = self.analyzer()
        values = pd.DataFrame({"value": [0.0, 1.0, 2.0, 3.0, 4.0]})

        outliers = analyzer.detect_outliers("value", threshold=0.5, data=values)
        report = analyzer.outlier_reports["value"]

        self.assertEqual(report["lower_bound"], 0.0)
        self.assertEqual(report["upper_bound"], 4.0)
        self.assertTrue(outliers.empty)

    def test_iqr_zero_flags_only_different_values_and_counts_nan(self) -> None:
        self.write_project(self.valid_frame())
        analyzer = self.analyzer()
        values = pd.DataFrame({"value": [5.0, 5.0, 5.0, 5.0, 6.0, np.nan]})

        outliers = analyzer.detect_outliers("value", data=values)
        report = analyzer.outlier_reports["value"]

        self.assertTrue(report["iqr_is_zero"])
        self.assertEqual(report["missing_rows_in_scope"], 1)
        self.assertEqual(outliers["value"].tolist(), [6.0])

    def test_iqr_rejects_empty_all_missing_and_invalid_threshold(self) -> None:
        self.write_project(self.valid_frame())
        analyzer = self.analyzer()

        with self.assertRaisesRegex(DataValidationError, "empty data"):
            analyzer.detect_outliers("value", data=pd.DataFrame({"value": []}))
        with self.assertRaisesRegex(DataValidationError, "no non-missing"):
            analyzer.detect_outliers(
                "value", data=pd.DataFrame({"value": [np.nan, np.nan]})
            )
        for threshold in (0, -1, np.nan, "bad", True):
            with self.subTest(threshold=threshold):
                with self.assertRaises(ValueError):
                    analyzer.detect_outliers(
                        "value",
                        threshold=threshold,
                        data=pd.DataFrame({"value": [1.0, 2.0]}),
                    )

    def test_eda_clip_does_not_change_clean_or_raw_amount(self) -> None:
        self.write_project(self.valid_frame())
        analyzer = self.analyzer()
        analyzer.load_data()
        manual = pd.DataFrame(
            {
                "amount": [1.0, 2.0, 3.0, 4.0, 100.0],
                "is_valid_purchase": [True] * 5,
            }
        )
        analyzer.raw_df = manual.copy(deep=True)
        analyzer.cleaned_df = manual.copy(deep=True)
        analyzer.quality_history = {}

        eda = analyzer.treat_outliers(column="amount", threshold=1.5)

        self.assertEqual(analyzer.raw_df["amount"].tolist(), [1.0, 2.0, 3.0, 4.0, 100.0])
        self.assertEqual(analyzer.cleaned_df["amount"].tolist(), [1.0, 2.0, 3.0, 4.0, 100.0])
        self.assertEqual(eda["amount_eda"].tolist(), [1.0, 2.0, 3.0, 4.0, 7.0])
        self.assertEqual(eda["amount_is_outlier"].tolist(), [False, False, False, False, True])

    def test_grayscale_image_mean_and_std_known_values(self) -> None:
        images = np.array(
            [
                [[0, 2], [4, 6]],
                [[10, 10], [10, 10]],
            ],
            dtype=np.uint8,
        )

        means, stds = DataAnalyzer.calculate_image_statistics(images, ddof=0)

        np.testing.assert_allclose(means, [3.0, 10.0])
        np.testing.assert_allclose(stds, [np.sqrt(5.0), 0.0])
        self.assertEqual(len(means), len(images))

    def test_rgb_image_statistics_use_all_spatial_and_channel_axes(self) -> None:
        images = np.array([[[[0, 1, 2], [3, 4, 5]]]], dtype=np.uint8)

        means, stds = DataAnalyzer.calculate_image_statistics(images)

        np.testing.assert_allclose(means, [2.5])
        np.testing.assert_allclose(stds, [np.std(np.arange(6), ddof=0)])

    def test_image_feature_table_respects_shuffled_product_keys(self) -> None:
        images = np.array(
            [
                [[1, 1], [1, 1]],
                [[2, 2], [2, 2]],
                [[9, 9], [9, 9]],
            ],
            dtype=np.uint8,
        )
        mapping = pd.DataFrame(
            {"product_id": ["B", "A"], "image_index": [0, 2]}
        )

        features = DataAnalyzer.build_image_feature_table(mapping, images)
        by_product = features.set_index("product_id")

        self.assertEqual(by_product.loc["A", "image_mean"], 9.0)
        self.assertEqual(by_product.loc["B", "image_mean"], 1.0)
        self.assertEqual(by_product.loc["A", "image_index"], 2)

    def test_text_features_preserve_missing_and_distinguish_empty(self) -> None:
        frame = pd.DataFrame(
            {
                "product_name": pd.Series([pd.NA, "   ", "Red Mug"], dtype="string"),
                "order_date": pd.to_datetime(["2011-01-03"] * 3),
            }
        )

        featured = DataAnalyzer.create_text_date_features(frame)

        self.assertTrue(pd.isna(featured.loc[0, "product_name_length"]))
        self.assertTrue(pd.isna(featured.loc[0, "product_name_word_count"]))
        self.assertEqual(featured.loc[1, "product_name_length"], 0)
        self.assertEqual(featured.loc[1, "product_name_word_count"], 0)
        self.assertEqual(featured.loc[2, "product_name_length"], 7)
        self.assertEqual(featured.loc[2, "product_name_word_count"], 2)
        self.assertEqual(featured.loc[2, "order_month"], 1)
        self.assertEqual(featured.loc[2, "order_weekday"], 0)
        self.assertEqual(featured.loc[2, "order_year_month"], "2011-01")

    def test_engineer_features_preserves_rows_amount_and_keys(self) -> None:
        self.write_project(self.valid_frame())
        analyzer = self.analyzer()
        analyzer.load_data()
        cleaned = analyzer.handle_missing_values()

        featured = analyzer.engineer_features(ddof=0)

        self.assertEqual(len(featured), len(cleaned))
        self.assertAlmostEqual(featured["amount"].sum(), cleaned["amount"].sum())
        self.assertEqual(featured["image_mean"].isna().sum(), 0)
        self.assertEqual(featured["image_std"].isna().sum(), 0)
        self.assertEqual(featured["product_name_length"].isna().sum(), 0)
        self.assertEqual(analyzer.feature_report["mapped_products"], 2)
        self.assertIs(featured, analyzer.df)

    def test_image_statistics_reject_invalid_shape_range_and_ddof(self) -> None:
        with self.assertRaisesRegex(DataValidationError, "shape"):
            DataAnalyzer.calculate_image_statistics(np.array([[1, 2]], dtype=np.uint8))
        with self.assertRaisesRegex(DataValidationError, "outside allowed range"):
            DataAnalyzer.calculate_image_statistics(
                np.array([[[-1.0, 0.0]]]), pixel_min=0, pixel_max=255
            )
        with self.assertRaises(ValueError):
            DataAnalyzer.calculate_image_statistics(
                np.ones((1, 2, 2), dtype=np.uint8), ddof=4
            )

    def test_rfm_matches_hand_calculation_and_unique_orders(self) -> None:
        self.write_project(self.valid_frame())
        analyzer = self.analyzer()
        analyzer.load_data()
        analyzer.cleaned_df = pd.DataFrame(
            {
                "customer_id": ["A", "A", "A", "B", pd.NA, "C"],
                "order_id": ["O1", "O1", "O2", "O3", "O4", "C5"],
                "order_date": pd.to_datetime(
                    ["2011-01-01", "2011-01-01", "2011-01-09", "2011-01-05", "2011-01-06", "2011-01-07"]
                ),
                "amount": [10.0, 5.0, 20.0, 7.0, 100.0, -4.0],
                "is_valid_purchase": [True, True, True, True, False, False],
            }
        )

        rfm = analyzer.calculate_rfm(
            reference_date="2011-01-10",
            start_date="2011-01-01",
            end_date="2011-01-09 23:59:59",
        ).set_index("customer_id")

        self.assertEqual(rfm.loc["A", "recency"], 1)
        self.assertEqual(rfm.loc["A", "frequency"], 2)
        self.assertEqual(rfm.loc["A", "monetary"], 35.0)
        self.assertEqual(rfm.loc["B", "recency"], 5)
        self.assertEqual(rfm.loc["B", "frequency"], 1)
        self.assertEqual(rfm.loc["B", "monetary"], 7.0)
        self.assertAlmostEqual(rfm["monetary"].sum(), 42.0)

    def test_rfm_excludes_period_and_reference_date_boundaries(self) -> None:
        self.write_project(self.valid_frame())
        analyzer = self.analyzer()
        analyzer.load_data()
        analyzer.cleaned_df = pd.DataFrame(
            {
                "customer_id": ["A", "A", "A", "A"],
                "order_id": ["BEFORE", "KEEP", "AT_REFERENCE", "AFTER"],
                "order_date": pd.to_datetime(
                    ["2010-12-31", "2011-01-05", "2011-01-10", "2011-01-12"]
                ),
                "amount": [1.0, 2.0, 4.0, 8.0],
                "is_valid_purchase": [True, True, True, True],
            }
        )

        rfm = analyzer.calculate_rfm(
            reference_date="2011-01-10",
            start_date="2011-01-01",
            end_date="2011-01-12",
        )

        self.assertEqual(rfm.loc[0, "monetary"], 2.0)
        self.assertEqual(analyzer.rfm_report["excluded_before_period"], 1)
        self.assertEqual(analyzer.rfm_report["excluded_at_or_after_reference"], 2)

    def test_quantile_scores_keep_ties_and_segment_every_customer(self) -> None:
        values = pd.Series([1, 1, 1, 2, 3, 4, 4])
        scores, report = DataAnalyzer._quantile_scores(values)

        self.assertEqual(scores.loc[0], scores.loc[1])
        self.assertEqual(scores.loc[1], scores.loc[2])
        self.assertGreater(scores.loc[5], scores.loc[3])
        self.assertGreaterEqual(report["effective_bins"], 2)

        frame = pd.DataFrame(
            {
                "r_score": [4, 3, 4, 1, 3, 1],
                "f_score": [4, 4, 1, 4, 2, 1],
                "m_score": [4, 2, 1, 3, 3, 1],
                "frequency": [8, 4, 1, 7, 2, 1],
                "first_purchase": pd.to_datetime(["2011-01-01"] * 6),
                "last_purchase": pd.to_datetime(
                    ["2011-01-02", "2011-01-02", "2011-01-01", "2011-01-02", "2011-01-02", "2011-01-02"]
                ),
            }
        )
        segments = DataAnalyzer._assign_rfm_segments(frame)

        self.assertEqual(
            segments.tolist(),
            ["VIP", "Loyal", "New", "At Risk", "Promising", "Others"],
        )
        self.assertFalse(segments.isna().any())

    def test_descriptive_statistics_and_correlations_known_values(self) -> None:
        frame = pd.DataFrame(
            {
                "x": [1.0, 2.0, 3.0, 4.0],
                "y": [2.0, 4.0, 6.0, 8.0],
                "constant": [5.0, 5.0, 5.0, 5.0],
            }
        )

        statistics = calculate_descriptive_statistics(
            frame, ["x"], dataset="test", units={"x": "units"}, ddof=1
        ).iloc[0]
        correlations = calculate_pairwise_correlations(
            frame, [("x", "y"), ("x", "constant")], dataset="test"
        ).set_index("variable_y")

        self.assertEqual(statistics["count"], 4)
        self.assertEqual(statistics["median"], 2.5)
        self.assertAlmostEqual(statistics["std"], np.std([1, 2, 3, 4], ddof=1))
        self.assertAlmostEqual(correlations.loc["y", "pearson"], 1.0)
        self.assertEqual(correlations.loc["constant", "status"], "constant_variable")
        self.assertTrue(pd.isna(correlations.loc["constant", "pearson"]))

    def test_monthly_sales_fills_gaps_and_reconciles(self) -> None:
        frame = pd.DataFrame(
            {
                "order_date": pd.to_datetime(["2011-01-15", "2011-03-01", "2011-03-20"]),
                "amount": [10.0, 20.0, 5.0],
                "order_id": ["A", "B", "B"],
                "customer_id": ["C1", "C2", "C2"],
            }
        )

        monthly = calculate_monthly_sales(frame)

        self.assertEqual(monthly["year_month"].tolist(), ["2011-01", "2011-02", "2011-03"])
        self.assertEqual(monthly["sales"].tolist(), [10.0, 0.0, 25.0])
        self.assertAlmostEqual(monthly["sales"].sum(), frame["amount"].sum())
        self.assertEqual(monthly["is_partial_month"].tolist(), [True, False, True])

    def test_required_figures_exist_and_close(self) -> None:
        import matplotlib.pyplot as plt

        rfm = pd.DataFrame(
            {
                "monetary": [10.0, 20.0, 40.0, 80.0, 160.0, 320.0],
                "frequency": [1, 2, 3, 4, 5, 6],
                "recency": [60, 50, 40, 30, 20, 10],
                "segment": ["Others", "New", "Promising", "At Risk", "Loyal", "VIP"],
            }
        )
        segment_summary = pd.DataFrame(
            {"segment": rfm["segment"], "customer_count": [1] * 6}
        )
        eda_valid = pd.DataFrame(
            {"amount": [1.0, 2.0, 3.0, 100.0], "amount_eda": [1.0, 2.0, 3.0, 6.0]}
        )
        monthly = pd.DataFrame(
            {
                "month_start": pd.to_datetime(["2011-01-01", "2011-02-01"]),
                "sales": [100.0, 200.0],
                "is_partial_month": [True, True],
            }
        )
        correlation = rfm[["recency", "frequency", "monetary"]].corr()
        output = self.root / "outputs" / "figures"

        figures = generate_required_figures(
            rfm,
            segment_summary,
            eda_valid,
            {"upper_bound": 6.0, "outlier_rows": 1},
            correlation,
            monthly,
            output,
        )

        self.assertEqual(len(figures), 6)
        self.assertTrue(all(Path(path).is_file() for path in figures.values()))
        self.assertEqual(plt.get_fignums(), [])


if __name__ == "__main__":
    unittest.main()
