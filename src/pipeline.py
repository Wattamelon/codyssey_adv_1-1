"""Configuration-driven loader and analysis state for Online Retail II.

The pipeline preserves raw, cleaned, EDA, featured, and customer-level states.
It includes deterministic auxiliary image features and tie-safe RFM scoring.
"""

from __future__ import annotations

import gzip
import json
import numbers
import struct
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

import numpy as np
import pandas as pd


PathLike = Union[str, Path]


class SchemaValidationError(ValueError):
    """Raised when input columns or join keys violate the data contract."""


class DataValidationError(ValueError):
    """Raised when input values cannot be converted without silent loss."""


class DataAnalyzer:
    """Load and hold the project data without mutating the raw source files.

    Parameters
    ----------
    data_path:
        Optional workbook/CSV override. Relative paths are resolved from
        ``project_root``.
    config_path:
        JSON analysis configuration path. Relative paths are resolved from
        ``project_root``.
    project_root:
        Explicit project root. If omitted, the directory above ``src`` is used,
        so calls are independent of the current working directory.

    State model
    -----------
    ``raw_df`` contains the standardized, validated loader output and is not
    modified by later processing. ``cleaned_df`` and ``eda_df`` remain ``None``
    until their respective phases create separate copies. The ``df`` property
    exposes cleaned data when present, otherwise the standardized raw snapshot.
    """

    REQUIRED_STANDARD_COLUMNS: Tuple[str, ...] = (
        "order_id",
        "product_id",
        "product_name",
        "quantity",
        "order_date",
        "unit_price",
        "customer_id",
        "country",
    )
    ID_COLUMNS: Tuple[str, ...] = ("order_id", "product_id", "customer_id")
    NUMERIC_COLUMNS: Tuple[str, ...] = ("quantity", "unit_price")

    def __init__(
        self,
        data_path: Optional[PathLike] = None,
        config_path: PathLike = "config/analysis.json",
        project_root: Optional[PathLike] = None,
    ) -> None:
        default_root = Path(__file__).resolve().parents[1]
        self.project_root = Path(project_root or default_root).expanduser().resolve()
        self.config_path = self._resolve_path(config_path)
        self.config = self._read_config(self.config_path)

        configured_data = self.config["sources"]["transactions"]["workbook_path"]
        self.data_path = self._resolve_path(data_path or configured_data)
        self._uses_configured_data_path = data_path is None

        self.raw_df: Optional[pd.DataFrame] = None
        self.cleaned_df: Optional[pd.DataFrame] = None
        self.eda_df: Optional[pd.DataFrame] = None
        self.featured_df: Optional[pd.DataFrame] = None
        self.image_map_df: Optional[pd.DataFrame] = None
        self.image_features_df: Optional[pd.DataFrame] = None
        self.rfm_df: Optional[pd.DataFrame] = None
        self.segment_summary_df: Optional[pd.DataFrame] = None
        self.quality_report: Dict[str, Any] = {}
        self.quality_history: Dict[str, Any] = {}
        self.outlier_reports: Dict[str, Dict[str, Any]] = {}
        self.outlier_masks: Dict[str, pd.Series] = {}
        self.feature_report: Dict[str, Any] = {}
        self.rfm_report: Dict[str, Any] = {}

    @property
    def df(self) -> Optional[pd.DataFrame]:
        """Return cleaned state when available, otherwise the raw snapshot."""

        if self.featured_df is not None:
            return self.featured_df
        if self.cleaned_df is not None:
            return self.cleaned_df
        return self.raw_df

    def _resolve_path(self, path: PathLike) -> Path:
        candidate = Path(path).expanduser()
        if not candidate.is_absolute():
            candidate = self.project_root / candidate
        return candidate.resolve()

    @staticmethod
    def _read_config(path: Path) -> Dict[str, Any]:
        if not path.is_file():
            raise FileNotFoundError(f"Analysis config not found: {path}")
        try:
            with path.open("r", encoding="utf-8") as stream:
                config = json.load(stream)
        except json.JSONDecodeError as exc:
            raise DataValidationError(f"Invalid JSON config {path}: {exc}") from exc

        required_sections = {"sources", "paths", "column_mapping", "data_contract"}
        missing = required_sections.difference(config)
        if missing:
            raise SchemaValidationError(
                "Config is missing required sections: " + ", ".join(sorted(missing))
            )
        return config

    def load_data(self, validate_expected_shape: bool = True) -> pd.DataFrame:
        """Load, normalize, validate, and image-key the configured transactions.

        No rows are silently discarded. Conversion failures, missing columns,
        empty inputs, unexpected configured-data shape, or unsafe joins raise a
        descriptive exception.
        """

        frames, source_shapes = self._read_transaction_source(self.data_path)
        if not frames:
            raise DataValidationError(f"No readable tables found in {self.data_path}")

        source_row_count = sum(len(frame) for frame in frames)
        if source_row_count == 0:
            raise DataValidationError(f"Transaction input is empty: {self.data_path}")

        source_column_count = len(self.config["column_mapping"])
        if validate_expected_shape and self._uses_configured_data_path:
            contract = self.config["data_contract"]
            expected_rows = int(contract["expected_raw_rows"])
            expected_columns = int(contract["expected_raw_columns"])
            if source_row_count != expected_rows or source_column_count != expected_columns:
                raise DataValidationError(
                    "Configured source shape mismatch: "
                    f"expected {expected_rows:,} rows x {expected_columns} columns, "
                    f"found {source_row_count:,} rows x {source_column_count} columns"
                )

        combined = pd.concat(frames, ignore_index=True, copy=False)
        combined = combined.rename(columns=self.config["column_mapping"])
        self._require_columns(combined, self.REQUIRED_STANDARD_COLUMNS, "transactions")

        combined = combined.loc[
            :,
            list(self.REQUIRED_STANDARD_COLUMNS)
            + ["source_sheet", "source_row_number"],
        ].copy()
        self._normalize_identifiers(combined)
        self._convert_datetime(combined, "order_date")
        for column in self.NUMERIC_COLUMNS:
            self._convert_numeric(combined, column)

        combined["product_name"] = combined["product_name"].astype("string")
        combined["country"] = combined["country"].astype("string")
        combined["amount"] = combined["quantity"] * combined["unit_price"]
        combined["is_cancellation"] = (
            combined["order_id"].str.upper().str.startswith(
                self.config["quality_policy"]["cancellation_order_prefix"], na=False
            )
        )
        combined["is_return"] = combined["quantity"] < 0
        combined["is_valid_purchase"] = (
            combined["customer_id"].notna()
            & combined["order_date"].notna()
            & ~combined["is_cancellation"]
            & (combined["quantity"] > 0)
            & (combined["unit_price"] > 0)
        )

        image_map = self.build_product_image_map(combined["product_id"])
        joined = self.merge_many_to_one(
            combined,
            image_map.loc[:, ["product_id", "image_index"]],
            on="product_id",
            amount_column="amount",
            lookup_name="product_image_map",
        )
        if joined["image_index"].isna().any():
            missing_count = int(joined["image_index"].isna().sum())
            raise DataValidationError(
                f"Image mapping is missing for {missing_count:,} transaction rows"
            )
        joined["image_index"] = joined["image_index"].astype(np.int64)

        self.raw_df = joined
        self.cleaned_df = None
        self.eda_df = None
        self.featured_df = None
        self.image_map_df = image_map
        self.image_features_df = None
        self.rfm_df = None
        self.segment_summary_df = None
        self.quality_report = self._build_quality_report(joined, source_shapes)
        self.quality_history = {}
        self.outlier_reports = {}
        self.outlier_masks = {}
        self.feature_report = {}
        self.rfm_report = {}
        return self.raw_df

    def _read_transaction_source(
        self, path: Path
    ) -> Tuple[List[pd.DataFrame], Dict[str, List[int]]]:
        if not path.is_file():
            raise FileNotFoundError(f"Transaction data not found: {path}")

        suffix = path.suffix.lower()
        if suffix in {".xlsx", ".xls"}:
            configured_sheets = self.config["sources"]["transactions"].get("sheets")
            raw_id_columns = {
                source
                for source, target in self.config["column_mapping"].items()
                if target in self.ID_COLUMNS
            }
            try:
                workbook_context = pd.ExcelFile(path)
            except Exception as exc:
                raise DataValidationError(f"Cannot open Excel workbook {path}: {exc}") from exc
            with workbook_context as workbook:
                sheet_names = configured_sheets or workbook.sheet_names
                missing_sheets = set(sheet_names).difference(workbook.sheet_names)
                if missing_sheets:
                    raise SchemaValidationError(
                        "Workbook is missing configured sheets: "
                        + ", ".join(sorted(missing_sheets))
                    )

                frames = []
                shapes: Dict[str, List[int]] = {}
                for sheet_name in sheet_names:
                    try:
                        header = workbook.parse(sheet_name=sheet_name, nrows=0)
                        identifier_dtypes = {
                            column: "string"
                            for column in raw_id_columns.intersection(header.columns)
                        }
                        frame = workbook.parse(
                            sheet_name=sheet_name, dtype=identifier_dtypes
                        )
                    except Exception as exc:
                        raise DataValidationError(
                            f"Cannot read sheet {sheet_name!r} from {path}: {exc}"
                        ) from exc
                    self._require_columns(
                        frame,
                        tuple(self.config["column_mapping"]),
                        f"sheet {sheet_name!r}",
                    )
                    shapes[str(sheet_name)] = [int(frame.shape[0]), int(frame.shape[1])]
                    frame["source_sheet"] = str(sheet_name)
                    frame["source_row_number"] = np.arange(
                        2, len(frame) + 2, dtype=np.int64
                    )
                    frames.append(frame)
            return frames, shapes

        if suffix in {".csv", ".gz"}:
            try:
                header = pd.read_csv(path, nrows=0)
                raw_id_columns = {
                    source
                    for source, target in self.config["column_mapping"].items()
                    if target in self.ID_COLUMNS and source in header.columns
                }
                frame = pd.read_csv(
                    path, dtype={column: "string" for column in raw_id_columns}
                )
            except Exception as exc:
                raise DataValidationError(f"Cannot read CSV input {path}: {exc}") from exc
            self._require_columns(frame, tuple(self.config["column_mapping"]), "CSV input")
            frame["source_sheet"] = path.name
            frame["source_row_number"] = np.arange(2, len(frame) + 2, dtype=np.int64)
            return [frame], {path.name: [int(frame.shape[0]), int(frame.shape[1] - 2)]}

        raise DataValidationError(
            f"Unsupported transaction format {suffix!r}; expected .xlsx, .xls, .csv, or .gz"
        )

    @staticmethod
    def _require_columns(
        frame: pd.DataFrame, required: Sequence[str], source_name: str
    ) -> None:
        missing = set(required).difference(frame.columns)
        if missing:
            raise SchemaValidationError(
                f"{source_name} is missing required columns: "
                + ", ".join(sorted(missing))
            )

    def _normalize_identifiers(self, frame: pd.DataFrame) -> None:
        for column in self.ID_COLUMNS:
            values = frame[column].astype("string").str.strip()
            values = values.str.replace(r"\.0$", "", regex=True)
            frame[column] = values.mask(values.eq(""), pd.NA)

    @staticmethod
    def _convert_datetime(frame: pd.DataFrame, column: str) -> None:
        original = frame[column]
        converted = pd.to_datetime(original, errors="coerce")
        failures = original.notna() & converted.isna()
        if failures.any():
            examples = original.loc[failures].astype(str).head(5).tolist()
            raise DataValidationError(
                f"Column {column!r} has {int(failures.sum()):,} invalid datetimes; "
                f"examples: {examples}"
            )
        frame[column] = converted

    @staticmethod
    def _convert_numeric(frame: pd.DataFrame, column: str) -> None:
        original = frame[column]
        converted = pd.to_numeric(original, errors="coerce")
        failures = original.notna() & converted.isna()
        if failures.any():
            examples = original.loc[failures].astype(str).head(5).tolist()
            raise DataValidationError(
                f"Column {column!r} has {int(failures.sum()):,} invalid numbers; "
                f"examples: {examples}"
            )
        finite = converted.dropna().to_numpy(dtype=float)
        if not np.isfinite(finite).all():
            raise DataValidationError(f"Column {column!r} contains infinite values")
        frame[column] = converted

    def build_product_image_map(self, product_ids: pd.Series) -> pd.DataFrame:
        """Create or validate the persisted deterministic auxiliary image map."""

        products = sorted(product_ids.dropna().astype(str).unique().tolist())
        if not products:
            raise DataValidationError("No product IDs are available for image mapping")

        image_count = self._read_idx_image_count(
            self._resolve_path(self.config["sources"]["fashion_mnist"]["images_path"])
        )
        labels = self._read_idx_labels(
            self._resolve_path(self.config["sources"]["fashion_mnist"]["labels_path"])
        )
        if image_count != len(labels):
            raise DataValidationError(
                f"Fashion-MNIST image/label count mismatch: {image_count} != {len(labels)}"
            )
        if len(products) > image_count:
            raise DataValidationError(
                f"Cannot map {len(products):,} products to {image_count:,} images without replacement"
            )

        map_path = self._resolve_path(self.config["paths"]["product_image_map"])
        seed = int(self.config["image_policy"]["random_seed"])
        if map_path.exists():
            existing = pd.read_csv(map_path, dtype={"product_id": "string"})
            self._validate_existing_image_map(existing, products, image_count, seed)
            return existing

        rng = np.random.default_rng(seed)
        indices = rng.permutation(image_count)[: len(products)].astype(np.int64)
        mapping = pd.DataFrame(
            {
                "product_id": pd.Series(products, dtype="string"),
                "image_index": indices,
                "fashion_label": labels[indices].astype(np.uint8),
                "mapping_seed": seed,
            }
        )
        map_path.parent.mkdir(parents=True, exist_ok=True)
        mapping.to_csv(map_path, index=False)
        return mapping

    @staticmethod
    def _read_idx_image_count(path: Path) -> int:
        if not path.is_file():
            raise FileNotFoundError(f"Fashion-MNIST image file not found: {path}")
        try:
            with gzip.open(path, "rb") as stream:
                header = stream.read(16)
        except OSError as exc:
            raise DataValidationError(f"Cannot read Fashion-MNIST images {path}: {exc}") from exc
        if len(header) != 16:
            raise DataValidationError(f"Truncated Fashion-MNIST image header: {path}")
        magic, count, height, width = struct.unpack(">IIII", header)
        if magic != 2051 or height <= 0 or width <= 0:
            raise DataValidationError(
                f"Invalid Fashion-MNIST image header: magic={magic}, shape=({height}, {width})"
            )
        return int(count)

    @staticmethod
    def _read_idx_labels(path: Path) -> np.ndarray:
        if not path.is_file():
            raise FileNotFoundError(f"Fashion-MNIST label file not found: {path}")
        try:
            with gzip.open(path, "rb") as stream:
                header = stream.read(8)
                if len(header) != 8:
                    raise DataValidationError(
                        f"Truncated Fashion-MNIST label header: {path}"
                    )
                magic, count = struct.unpack(">II", header)
                labels = np.frombuffer(stream.read(), dtype=np.uint8)
        except OSError as exc:
            raise DataValidationError(f"Cannot read Fashion-MNIST labels {path}: {exc}") from exc
        if magic != 2049 or len(labels) != count:
            raise DataValidationError(
                f"Invalid Fashion-MNIST labels: magic={magic}, expected={count}, found={len(labels)}"
            )
        return labels

    @staticmethod
    def _validate_existing_image_map(
        mapping: pd.DataFrame,
        products: List[str],
        image_count: int,
        seed: int,
    ) -> None:
        required = {"product_id", "image_index", "fashion_label", "mapping_seed"}
        missing = required.difference(mapping.columns)
        if missing:
            raise SchemaValidationError(
                "Existing image map is missing columns: " + ", ".join(sorted(missing))
            )
        if mapping["product_id"].isna().any() or mapping["product_id"].duplicated().any():
            raise SchemaValidationError("Existing image map product_id must be non-null and unique")
        if mapping["image_index"].isna().any() or mapping["image_index"].duplicated().any():
            raise SchemaValidationError("Existing image map image_index must be non-null and unique")
        if set(mapping["product_id"].astype(str)) != set(products):
            raise SchemaValidationError(
                "Existing image map product IDs do not match the transaction products"
            )
        indices = pd.to_numeric(mapping["image_index"], errors="coerce")
        if indices.isna().any() or (indices < 0).any() or (indices >= image_count).any():
            raise DataValidationError("Existing image map contains invalid image indices")
        seeds = pd.to_numeric(mapping["mapping_seed"], errors="coerce")
        if seeds.isna().any() or not seeds.eq(seed).all():
            raise DataValidationError(
                f"Existing image map was not created with configured seed {seed}"
            )

    @staticmethod
    def merge_many_to_one(
        left: pd.DataFrame,
        right: pd.DataFrame,
        on: str,
        amount_column: Optional[str] = None,
        lookup_name: str = "lookup",
    ) -> pd.DataFrame:
        """Merge a unique lookup while proving rows and optional amount are stable."""

        if on not in left.columns or on not in right.columns:
            raise SchemaValidationError(f"Join key {on!r} must exist in both tables")
        if right[on].isna().any():
            raise SchemaValidationError(f"{lookup_name}.{on} contains null keys")
        duplicates = right.loc[right[on].duplicated(keep=False), on].astype(str).unique()
        if len(duplicates):
            examples = duplicates[:5].tolist()
            raise SchemaValidationError(
                f"{lookup_name}.{on} is not unique; duplicate examples: {examples}"
            )

        before_rows = len(left)
        before_amount: Optional[float] = None
        if amount_column is not None:
            if amount_column not in left.columns:
                raise SchemaValidationError(f"Amount column {amount_column!r} not found")
            before_amount = float(left[amount_column].sum(skipna=True))

        try:
            merged = left.merge(right, on=on, how="left", validate="many_to_one")
        except pd.errors.MergeError as exc:
            raise SchemaValidationError(f"Unsafe many-to-one join: {exc}") from exc

        if len(merged) != before_rows:
            raise DataValidationError(
                f"Join changed row count from {before_rows:,} to {len(merged):,}"
            )
        if before_amount is not None:
            after_amount = float(merged[amount_column].sum(skipna=True))
            if not np.isclose(before_amount, after_amount, rtol=1e-12, atol=1e-9):
                raise DataValidationError(
                    f"Join changed {amount_column} sum from {before_amount} to {after_amount}"
                )
        return merged

    @staticmethod
    def _build_quality_report(
        frame: pd.DataFrame, source_shapes: Mapping[str, List[int]]
    ) -> Dict[str, Any]:
        valid = frame["is_valid_purchase"]
        return {
            "rows": int(len(frame)),
            "columns": int(frame.shape[1]),
            "source_shapes": dict(source_shapes),
            "date_min": frame["order_date"].min().isoformat(),
            "date_max": frame["order_date"].max().isoformat(),
            "unique_orders": int(frame["order_id"].nunique(dropna=True)),
            "unique_products": int(frame["product_id"].nunique(dropna=True)),
            "unique_customers": int(frame["customer_id"].nunique(dropna=True)),
            "missing_by_column": {
                column: int(count) for column, count in frame.isna().sum().items()
            },
            "duplicate_business_rows": int(
                frame.duplicated(
                    subset=list(DataAnalyzer.REQUIRED_STANDARD_COLUMNS)
                ).sum()
            ),
            "cancellation_rows": int(frame["is_cancellation"].sum()),
            "return_rows": int(frame["is_return"].sum()),
            "valid_purchase_rows": int(valid.sum()),
            "valid_purchase_orders": int(
                frame.loc[valid, "order_id"].nunique(dropna=True)
            ),
            "valid_purchase_customers": int(
                frame.loc[valid, "customer_id"].nunique(dropna=True)
            ),
            "amount_sum_before_cleaning": float(frame["amount"].sum(skipna=True)),
            "image_map_rows": int(frame["product_id"].nunique(dropna=True)),
            "image_mapping_semantic": False,
        }

    def handle_missing_values(
        self,
        strategy: str = "group_mode",
        group_col: str = "product_id",
        target_col: str = "product_name",
        fallback_strategy: str = "constant",
        fallback_value: Optional[Any] = "UNKNOWN PRODUCT",
        drop_duplicates: bool = True,
    ) -> pd.DataFrame:
        """Impute a target from group statistics and rebuild ``cleaned_df``.

        Every call starts from ``raw_df`` so repeated calls never accumulate
        row deletion or imputation. Supported group strategies are mode, mean,
        and median. A group with no observed target uses the explicit fallback
        policy rather than being silently treated as complete.
        """

        if self.raw_df is None:
            raise DataValidationError("load_data() must be called before cleaning")
        if group_col not in self.raw_df.columns or target_col not in self.raw_df.columns:
            raise SchemaValidationError(
                f"Missing imputation columns: group={group_col!r}, target={target_col!r}"
            )

        supported_strategies = {"group_mode", "group_mean", "group_median"}
        if strategy not in supported_strategies:
            raise ValueError(
                f"Unsupported missing-value strategy {strategy!r}; "
                f"choose from {sorted(supported_strategies)}"
            )
        supported_fallbacks = {"constant", "global", "leave", "error"}
        if fallback_strategy not in supported_fallbacks:
            raise ValueError(
                f"Unsupported fallback strategy {fallback_strategy!r}; "
                f"choose from {sorted(supported_fallbacks)}"
            )
        if fallback_strategy == "constant" and fallback_value is None:
            raise ValueError("fallback_value is required for constant fallback")

        working = self.raw_df.copy(deep=True)
        missing_before = working[target_col].isna()
        flag_column = f"{target_col}_was_missing"
        working[flag_column] = missing_before.astype(bool)

        if strategy == "group_mode":
            observed = working.loc[
                working[group_col].notna() & working[target_col].notna(),
                [group_col, target_col],
            ]

            def first_mode(series: pd.Series) -> Any:
                modes = series.mode(dropna=True)
                return modes.iloc[0] if not modes.empty else pd.NA

            group_values = observed.groupby(group_col, sort=False)[target_col].agg(
                first_mode
            )
            candidates = working[group_col].map(group_values)
            working[target_col] = working[target_col].fillna(candidates)
        else:
            numeric = pd.to_numeric(working[target_col], errors="coerce")
            conversion_failures = working[target_col].notna() & numeric.isna()
            if conversion_failures.any():
                examples = (
                    working.loc[conversion_failures, target_col]
                    .astype(str)
                    .head(5)
                    .tolist()
                )
                raise DataValidationError(
                    f"{strategy} requires numeric {target_col!r}; examples: {examples}"
                )
            working[target_col] = numeric
            statistic = "mean" if strategy == "group_mean" else "median"
            candidates = working.groupby(group_col, dropna=False)[target_col].transform(
                statistic
            )
            working[target_col] = working[target_col].fillna(candidates)

        unresolved_after_group = working[target_col].isna()
        if unresolved_after_group.any():
            if fallback_strategy == "constant":
                working.loc[unresolved_after_group, target_col] = fallback_value
            elif fallback_strategy == "global":
                observed_global = working[target_col].dropna()
                if observed_global.empty:
                    raise DataValidationError(
                        f"Cannot compute global fallback: {target_col!r} is entirely missing"
                    )
                if strategy == "group_mode":
                    global_value = first_mode(observed_global)
                elif strategy == "group_mean":
                    global_value = observed_global.mean()
                else:
                    global_value = observed_global.median()
                working.loc[unresolved_after_group, target_col] = global_value
            elif fallback_strategy == "error":
                raise DataValidationError(
                    f"{int(unresolved_after_group.sum()):,} values remain missing in "
                    f"{target_col!r} after group imputation"
                )

        missing_after = int(working[target_col].isna().sum())
        duplicate_subset = list(
            self.config["quality_policy"].get(
                "duplicate_subset", self.REQUIRED_STANDARD_COLUMNS
            )
        )
        self._require_columns(working, duplicate_subset, "duplicate policy")
        duplicate_mask = working.duplicated(subset=duplicate_subset, keep="first")
        duplicate_rows = int(duplicate_mask.sum())
        duplicate_amount = float(working.loc[duplicate_mask, "amount"].sum())
        rows_before = len(working)
        if drop_duplicates:
            working = working.loc[~duplicate_mask].copy().reset_index(drop=True)

        customer_missing_purchase = (
            working["customer_id"].isna()
            & ~working["is_cancellation"]
            & (working["quantity"] > 0)
            & (working["unit_price"] > 0)
        )
        valid = working["is_valid_purchase"]
        self.cleaned_df = working
        self.eda_df = None
        self.featured_df = None
        self.image_features_df = None
        self.feature_report = {}
        self.rfm_df = None
        self.segment_summary_df = None
        self.rfm_report = {}
        self.outlier_reports = {}
        self.outlier_masks = {}
        self.quality_history = {
            "cleaning": {
                "rows_before": int(rows_before),
                "rows_after": int(len(working)),
                "duplicate_rows_detected": duplicate_rows,
                "duplicate_rows_removed": duplicate_rows if drop_duplicates else 0,
                "duplicate_amount_removed": duplicate_amount if drop_duplicates else 0.0,
                "target_column": target_col,
                "group_column": group_col,
                "strategy": strategy,
                "fallback_strategy": fallback_strategy,
                "missing_before": int(missing_before.sum()),
                "missing_after_group": int(unresolved_after_group.sum()),
                "missing_after": missing_after,
                "customer_id_missing_rows_after_duplicates": int(
                    working["customer_id"].isna().sum()
                ),
                "customer_missing_positive_purchase_rows": int(
                    customer_missing_purchase.sum()
                ),
                "customer_missing_positive_purchase_amount": float(
                    working.loc[customer_missing_purchase, "amount"].sum()
                ),
                "valid_purchase_rows_after_duplicates": int(valid.sum()),
                "valid_purchase_amount_after_duplicates": float(
                    working.loc[valid, "amount"].sum()
                ),
                "cancellation_rows_after_duplicates": int(
                    working["is_cancellation"].sum()
                ),
                "return_rows_after_duplicates": int(working["is_return"].sum()),
                "nonpositive_price_rows_after_duplicates": int(
                    (working["unit_price"] <= 0).sum()
                ),
            }
        }
        return self.cleaned_df

    def detect_outliers(
        self,
        column: str,
        threshold: float = 1.5,
        data: Optional[pd.DataFrame] = None,
        subset_mask: Optional[pd.Series] = None,
    ) -> pd.DataFrame:
        """Return rows outside directly calculated inclusive IQR boundaries.

        Missing values are excluded from quartiles and counted in the report;
        they are never classified as normal observations. If IQR is zero,
        values different from the common quartile are outliers. Values exactly
        equal to either boundary are not outliers.
        """

        if isinstance(threshold, bool) or not isinstance(threshold, numbers.Real):
            raise ValueError("IQR threshold must be a finite positive number")
        threshold_float = float(threshold)
        if not np.isfinite(threshold_float) or threshold_float <= 0:
            raise ValueError("IQR threshold must be a finite positive number")

        frame = data if data is not None else self.df
        if frame is None:
            raise DataValidationError("No data is available; call load_data() first")
        if frame.empty:
            raise DataValidationError("Cannot detect outliers in empty data")
        if column not in frame.columns:
            raise SchemaValidationError(f"Outlier column not found: {column!r}")
        if not pd.api.types.is_numeric_dtype(frame[column]):
            raise DataValidationError(f"Outlier column must be numeric: {column!r}")

        if subset_mask is None:
            scope = pd.Series(True, index=frame.index, dtype=bool)
        else:
            if not isinstance(subset_mask, pd.Series):
                subset_mask = pd.Series(subset_mask, index=frame.index)
            scope = subset_mask.reindex(frame.index, fill_value=False)
            if scope.isna().any():
                raise DataValidationError("Outlier subset mask contains missing values")
            scope = scope.astype(bool)

        scoped_values = frame.loc[scope, column]
        finite_values = scoped_values.dropna()
        if finite_values.empty:
            raise DataValidationError(
                f"Cannot detect outliers: {column!r} has no non-missing values in scope"
            )
        array = finite_values.to_numpy(dtype=float)
        if not np.isfinite(array).all():
            raise DataValidationError(f"Outlier column contains infinite values: {column!r}")

        q1 = float(finite_values.quantile(0.25))
        q3 = float(finite_values.quantile(0.75))
        iqr = q3 - q1
        lower = q1 - threshold_float * iqr
        upper = q3 + threshold_float * iqr

        mask = pd.Series(False, index=frame.index, dtype=bool)
        mask.loc[finite_values.index] = (finite_values < lower) | (
            finite_values > upper
        )
        selected_count = int(scope.sum())
        non_null_count = int(finite_values.size)
        outlier_count = int(mask.sum())
        report = {
            "column": column,
            "threshold": threshold_float,
            "selected_rows": selected_count,
            "non_null_rows": non_null_count,
            "missing_rows_in_scope": selected_count - non_null_count,
            "q1": q1,
            "q3": q3,
            "iqr": iqr,
            "lower_bound": lower,
            "upper_bound": upper,
            "iqr_is_zero": bool(iqr == 0),
            "outlier_rows": outlier_count,
            "outlier_rate": outlier_count / non_null_count,
        }
        self.outlier_reports[column] = report
        self.outlier_masks[column] = mask
        return frame.loc[mask].copy()

    def treat_outliers(
        self,
        column: str = "amount",
        threshold: float = 1.5,
        method: str = "clip",
        output_col: str = "amount_eda",
        valid_only: bool = True,
    ) -> pd.DataFrame:
        """Build an EDA-only state without changing the original RFM amount."""

        if self.cleaned_df is None:
            raise DataValidationError(
                "handle_missing_values() must be called before outlier treatment"
            )
        if method not in {"clip", "remove"}:
            raise ValueError("Outlier treatment method must be 'clip' or 'remove'")

        scope = (
            self.cleaned_df["is_valid_purchase"].astype(bool)
            if valid_only
            else pd.Series(True, index=self.cleaned_df.index, dtype=bool)
        )
        self.detect_outliers(
            column=column,
            threshold=threshold,
            data=self.cleaned_df,
            subset_mask=scope,
        )
        report = dict(self.outlier_reports[column])
        outlier_mask = self.outlier_masks[column]

        eda = self.cleaned_df.copy(deep=False)
        eda[output_col] = np.nan
        eda.loc[scope, output_col] = self.cleaned_df.loc[scope, column].astype(float)
        before_values = eda.loc[scope, output_col].copy()
        if method == "clip":
            eda.loc[scope, output_col] = eda.loc[scope, output_col].clip(
                lower=report["lower_bound"], upper=report["upper_bound"]
            )
        else:
            eda = eda.loc[~outlier_mask].copy()
        eda["amount_is_outlier"] = outlier_mask.reindex(eda.index, fill_value=False)

        after_scope = scope.reindex(eda.index, fill_value=False)
        after_values = eda.loc[after_scope, output_col]
        report.update(
            {
                "method": method,
                "output_column": output_col,
                "valid_only": valid_only,
                "rows_before_treatment": int(len(self.cleaned_df)),
                "rows_after_treatment": int(len(eda)),
                "before_sum": float(before_values.sum()),
                "after_sum": float(after_values.sum()),
                "before_mean": float(before_values.mean()),
                "after_mean": float(after_values.mean()),
                "before_median": float(before_values.median()),
                "after_median": float(after_values.median()),
            }
        )
        self.outlier_reports[column] = report
        self.quality_history["outlier_treatment"] = report
        self.eda_df = eda
        return self.eda_df

    def load_fashion_images(self) -> np.ndarray:
        """Load and validate the configured Fashion-MNIST image tensor."""

        path = self._resolve_path(
            self.config["sources"]["fashion_mnist"]["images_path"]
        )
        if not path.is_file():
            raise FileNotFoundError(f"Fashion-MNIST image file not found: {path}")
        try:
            with gzip.open(path, "rb") as stream:
                header = stream.read(16)
                if len(header) != 16:
                    raise DataValidationError(
                        f"Truncated Fashion-MNIST image header: {path}"
                    )
                magic, count, height, width = struct.unpack(">IIII", header)
                pixels = np.frombuffer(stream.read(), dtype=np.uint8)
        except OSError as exc:
            raise DataValidationError(
                f"Cannot read Fashion-MNIST images {path}: {exc}"
            ) from exc

        if magic != 2051:
            raise DataValidationError(
                f"Invalid Fashion-MNIST image magic number: {magic}"
            )
        expected_elements = int(count) * int(height) * int(width)
        if pixels.size != expected_elements:
            raise DataValidationError(
                "Fashion-MNIST image body size mismatch: "
                f"expected {expected_elements:,} pixels, found {pixels.size:,}"
            )
        images = pixels.reshape(int(count), int(height), int(width))

        policy = self.config["image_policy"]
        expected_shape = (int(policy["height"]), int(policy["width"]))
        if images.shape[1:] != expected_shape:
            raise DataValidationError(
                f"Unexpected image shape {images.shape[1:]}; expected {expected_shape}"
            )
        if str(images.dtype) != policy["dtype"]:
            raise DataValidationError(
                f"Unexpected image dtype {images.dtype}; expected {policy['dtype']}"
            )
        pixel_min = int(images.min())
        pixel_max = int(images.max())
        if pixel_min < int(policy["pixel_min"]) or pixel_max > int(policy["pixel_max"]):
            raise DataValidationError(
                f"Image pixels outside configured range: {pixel_min}..{pixel_max}"
            )
        return images

    @staticmethod
    def calculate_image_statistics(
        images: np.ndarray,
        ddof: int = 0,
        pixel_min: float = 0.0,
        pixel_max: float = 255.0,
    ) -> Tuple[np.ndarray, np.ndarray]:
        """Calculate per-image Mean/Std using one NumPy axis operation.

        Grayscale input must be ``(N,H,W)`` and multichannel input must be
        ``(N,H,W,C)``. The calculation contains no per-image Python loop.
        """

        if not isinstance(images, np.ndarray):
            raise TypeError("images must be a NumPy array")
        if images.ndim not in {3, 4}:
            raise DataValidationError(
                f"Images must have shape (N,H,W) or (N,H,W,C), found {images.shape}"
            )
        if images.shape[0] == 0 or any(size == 0 for size in images.shape[1:]):
            raise DataValidationError(f"Image tensor cannot be empty: {images.shape}")
        if not np.issubdtype(images.dtype, np.number):
            raise DataValidationError(f"Image dtype must be numeric: {images.dtype}")
        if isinstance(ddof, bool) or not isinstance(ddof, numbers.Integral):
            raise ValueError("ddof must be a non-negative integer")
        ddof_int = int(ddof)
        pixels_per_image = int(np.prod(images.shape[1:]))
        if ddof_int < 0 or ddof_int >= pixels_per_image:
            raise ValueError(
                f"ddof must satisfy 0 <= ddof < {pixels_per_image}, found {ddof_int}"
            )

        numeric = images.astype(np.float64, copy=False)
        if not np.isfinite(numeric).all():
            raise DataValidationError("Image tensor contains NaN or infinite pixels")
        observed_min = float(numeric.min())
        observed_max = float(numeric.max())
        if observed_min < pixel_min or observed_max > pixel_max:
            raise DataValidationError(
                f"Image pixels outside allowed range {pixel_min}..{pixel_max}: "
                f"found {observed_min}..{observed_max}"
            )

        axes = (1, 2) if images.ndim == 3 else (1, 2, 3)
        means = numeric.mean(axis=axes, dtype=np.float64)
        stds = numeric.std(axis=axes, dtype=np.float64, ddof=ddof_int)
        if means.shape != (images.shape[0],) or stds.shape != (images.shape[0],):
            raise DataValidationError("Image statistics length does not match image count")
        return means, stds

    @classmethod
    def build_image_feature_table(
        cls,
        mapping: pd.DataFrame,
        images: np.ndarray,
        ddof: int = 0,
        pixel_min: float = 0.0,
        pixel_max: float = 255.0,
    ) -> pd.DataFrame:
        """Select mapped images and return one feature row per product key."""

        required = {"product_id", "image_index"}
        missing = required.difference(mapping.columns)
        if missing:
            raise SchemaValidationError(
                "Image mapping is missing columns: " + ", ".join(sorted(missing))
            )
        if mapping.empty:
            raise DataValidationError("Image mapping cannot be empty")
        if mapping["product_id"].isna().any() or mapping["product_id"].duplicated().any():
            raise SchemaValidationError("Image mapping product_id must be non-null and unique")
        indices_numeric = pd.to_numeric(mapping["image_index"], errors="coerce")
        if indices_numeric.isna().any():
            raise DataValidationError("Image mapping contains non-numeric image_index")
        indices = indices_numeric.to_numpy(dtype=np.int64)
        if not np.array_equal(indices_numeric.to_numpy(dtype=float), indices.astype(float)):
            raise DataValidationError("Image mapping image_index must contain integers")
        if (indices < 0).any() or (indices >= images.shape[0]).any():
            raise DataValidationError("Image mapping contains out-of-range image_index")

        selected = images[indices]
        means, stds = cls.calculate_image_statistics(
            selected,
            ddof=ddof,
            pixel_min=pixel_min,
            pixel_max=pixel_max,
        )
        return pd.DataFrame(
            {
                "product_id": mapping["product_id"].astype("string").to_numpy(),
                "image_index": indices,
                "image_mean": means,
                "image_std": stds,
            }
        )

    @staticmethod
    def create_text_date_features(
        frame: pd.DataFrame,
        text_col: str = "product_name",
        date_col: str = "order_date",
    ) -> pd.DataFrame:
        """Add minimal text/date features without stringifying missing values."""

        if text_col not in frame.columns or date_col not in frame.columns:
            raise SchemaValidationError(
                f"Missing feature columns: text={text_col!r}, date={date_col!r}"
            )
        result = frame.copy(deep=False)
        text = result[text_col].astype("string")
        stripped = text.str.strip()
        result["product_name_length"] = stripped.str.len().astype("Int64")
        result["product_name_word_count"] = stripped.str.split().str.len().astype("Int64")

        original_dates = result[date_col]
        dates = pd.to_datetime(original_dates, errors="coerce")
        invalid = original_dates.notna() & dates.isna()
        if invalid.any():
            raise DataValidationError(
                f"Cannot generate date features: {int(invalid.sum()):,} invalid dates"
            )
        result["order_month"] = dates.dt.month.astype("Int8")
        result["order_weekday"] = dates.dt.weekday.astype("Int8")
        result["order_year_month"] = dates.dt.to_period("M").astype("string")
        return result

    def engineer_features(
        self,
        text_col: str = "product_name",
        date_col: str = "order_date",
        ddof: int = 0,
    ) -> pd.DataFrame:
        """Build and safely join image, text, and date features."""

        if self.cleaned_df is None:
            raise DataValidationError(
                "handle_missing_values() must be called before feature engineering"
            )
        if self.image_map_df is None:
            raise DataValidationError("Product image mapping is not available")

        images = self.load_fashion_images()
        policy = self.config["image_policy"]
        image_features = self.build_image_feature_table(
            self.image_map_df,
            images,
            ddof=ddof,
            pixel_min=float(policy["pixel_min"]),
            pixel_max=float(policy["pixel_max"]),
        )

        transaction_keys = self.cleaned_df.loc[
            :, ["product_id", "image_index"]
        ].drop_duplicates()
        if transaction_keys["product_id"].duplicated().any():
            raise SchemaValidationError(
                "A product_id is connected to multiple image indices in transactions"
            )
        key_check = transaction_keys.merge(
            image_features.loc[:, ["product_id", "image_index"]],
            on="product_id",
            how="left",
            suffixes=("_transaction", "_feature"),
            validate="one_to_one",
        )
        mismatched = (
            key_check["image_index_feature"].isna()
            | key_check["image_index_transaction"].ne(
                key_check["image_index_feature"]
            )
        )
        if mismatched.any():
            raise DataValidationError(
                f"Image key mismatch for {int(mismatched.sum()):,} products"
            )

        with_text_dates = self.create_text_date_features(
            self.cleaned_df, text_col=text_col, date_col=date_col
        )
        featured = self.merge_many_to_one(
            with_text_dates,
            image_features.loc[:, ["product_id", "image_mean", "image_std"]],
            on="product_id",
            amount_column="amount",
            lookup_name="image_features",
        )
        feature_columns = [
            "product_name_length",
            "product_name_word_count",
            "order_month",
            "order_weekday",
            "order_year_month",
            "image_mean",
            "image_std",
        ]
        missing_by_feature = {
            column: int(featured[column].isna().sum()) for column in feature_columns
        }
        if missing_by_feature["image_mean"] or missing_by_feature["image_std"]:
            raise DataValidationError(
                f"Image features contain missing values: {missing_by_feature}"
            )

        selected_count = len(image_features)
        height = int(policy["height"])
        width = int(policy["width"])
        channels = int(policy["channels"])
        selected_bytes = selected_count * height * width * channels
        self.image_features_df = image_features
        self.featured_df = featured
        self.feature_report = {
            "transaction_rows_before": int(len(self.cleaned_df)),
            "transaction_rows_after": int(len(featured)),
            "amount_sum_before": float(self.cleaned_df["amount"].sum()),
            "amount_sum_after": float(featured["amount"].sum()),
            "mapped_products": int(selected_count),
            "transaction_products": int(featured["product_id"].nunique()),
            "missing_image_products": 0,
            "image_coverage_rate": 1.0,
            "source_image_shape": [int(value) for value in images.shape],
            "selected_image_shape": [selected_count, height, width],
            "source_image_bytes": int(images.nbytes),
            "selected_image_bytes": int(selected_bytes),
            "image_dtype": str(images.dtype),
            "pixel_min": int(images.min()),
            "pixel_max": int(images.max()),
            "ddof": int(ddof),
            "calculation_axes": [1, 2],
            "missing_by_feature": missing_by_feature,
            "image_mean_min": float(image_features["image_mean"].min()),
            "image_mean_max": float(image_features["image_mean"].max()),
            "image_std_min": float(image_features["image_std"].min()),
            "image_std_max": float(image_features["image_std"].max()),
        }
        return self.featured_df

    def calculate_rfm(
        self,
        customer_col: str = "customer_id",
        date_col: str = "order_date",
        amount_col: str = "amount",
        order_col: str = "order_id",
        reference_date: Optional[Union[str, pd.Timestamp]] = None,
        start_date: Optional[Union[str, pd.Timestamp]] = None,
        end_date: Optional[Union[str, pd.Timestamp]] = None,
        quantiles: int = 4,
    ) -> pd.DataFrame:
        """Calculate tie-safe RFM scores and one segment per valid customer.

        Only rows already marked as valid purchases are considered. The
        analysis period is inclusive, while the as-of reference date is
        exclusive so transactions at or after it cannot create negative
        recency. Monetary always uses the original amount column.
        """

        if self.cleaned_df is None:
            raise DataValidationError(
                "handle_missing_values() must be called before RFM calculation"
            )
        if isinstance(quantiles, bool) or not isinstance(quantiles, numbers.Integral):
            raise ValueError("quantiles must be an integer from 2 through 4")
        quantiles = int(quantiles)
        if quantiles < 2 or quantiles > 4:
            raise ValueError("quantiles must be an integer from 2 through 4")

        frame = self.cleaned_df
        required = [
            customer_col,
            date_col,
            amount_col,
            order_col,
            "is_valid_purchase",
        ]
        self._require_columns(frame, required, "RFM input")
        if frame.empty:
            raise DataValidationError("Cannot calculate RFM from empty data")

        dates = pd.to_datetime(frame[date_col], errors="coerce")
        invalid_dates = frame[date_col].notna() & dates.isna()
        if invalid_dates.any():
            raise DataValidationError(
                f"RFM date column contains {int(invalid_dates.sum()):,} invalid values"
            )
        amounts = pd.to_numeric(frame[amount_col], errors="coerce")
        invalid_amounts = frame[amount_col].notna() & amounts.isna()
        if invalid_amounts.any() or not np.isfinite(amounts.dropna()).all():
            raise DataValidationError("RFM amount column contains invalid values")

        contract = self.config.get("data_contract", {})
        reference = self._normalize_timestamp(
            reference_date
            if reference_date is not None
            else contract.get("reference_date"),
            "reference_date",
        )
        start = self._normalize_timestamp(
            start_date if start_date is not None else contract.get("analysis_start"),
            "start_date",
        )
        end = self._normalize_timestamp(
            end_date if end_date is not None else contract.get("analysis_end"),
            "end_date",
        )
        if reference is None:
            valid_dates = dates.loc[frame["is_valid_purchase"].astype(bool)].dropna()
            if valid_dates.empty:
                raise DataValidationError("No valid purchase date is available")
            reference = valid_dates.max().normalize() + pd.Timedelta(days=1)
        if start is not None and end is not None and start > end:
            raise ValueError("start_date must not be after end_date")

        valid_flag = frame["is_valid_purchase"].fillna(False).astype(bool)
        missing_customer = frame[customer_col].isna()
        missing_order = frame[order_col].isna()
        base = valid_flag & ~missing_customer & ~missing_order & dates.notna() & amounts.notna()
        before_period = base & dates.lt(start) if start is not None else pd.Series(False, index=frame.index)
        after_period = base & dates.gt(end) if end is not None else pd.Series(False, index=frame.index)
        at_or_after_reference = base & dates.ge(reference)
        eligible = base & ~before_period & ~after_period & ~at_or_after_reference
        if not eligible.any():
            raise DataValidationError("No eligible valid purchases remain for RFM")

        purchases = frame.loc[eligible, [customer_col, order_col]].copy()
        purchases[date_col] = dates.loc[eligible]
        purchases[amount_col] = amounts.loc[eligible].astype(float)
        grouped = purchases.groupby(customer_col, sort=True, observed=True)
        rfm = grouped.agg(
            first_purchase=(date_col, "min"),
            last_purchase=(date_col, "max"),
            frequency=(order_col, "nunique"),
            monetary=(amount_col, "sum"),
        ).reset_index()
        rfm["recency"] = (
            reference.normalize() - rfm["last_purchase"].dt.normalize()
        ).dt.days.astype(np.int64)
        rfm["frequency"] = rfm["frequency"].astype(np.int64)
        if (rfm["recency"] < 0).any() or (rfm["frequency"] < 1).any():
            raise DataValidationError("RFM aggregation produced invalid values")

        rfm["r_score"], r_report = self._quantile_scores(
            rfm["recency"], quantiles=quantiles, higher_is_better=False
        )
        rfm["f_score"], f_report = self._quantile_scores(
            rfm["frequency"], quantiles=quantiles, higher_is_better=True
        )
        rfm["m_score"], m_report = self._quantile_scores(
            rfm["monetary"], quantiles=quantiles, higher_is_better=True
        )
        rfm["rfm_score"] = (
            rfm["r_score"].astype(str)
            + rfm["f_score"].astype(str)
            + rfm["m_score"].astype(str)
        )
        rfm["segment"] = self._assign_rfm_segments(rfm)

        customer_count = len(rfm)
        monetary_total = float(purchases[amount_col].sum())
        if not np.isclose(float(rfm["monetary"].sum()), monetary_total):
            raise DataValidationError("Customer Monetary does not reconcile to purchases")
        summary = (
            rfm.groupby("segment", sort=False, observed=True)
            .agg(
                customer_count=(customer_col, "size"),
                recency_mean=("recency", "mean"),
                recency_median=("recency", "median"),
                frequency_mean=("frequency", "mean"),
                frequency_median=("frequency", "median"),
                monetary_mean=("monetary", "mean"),
                monetary_median=("monetary", "median"),
                total_revenue=("monetary", "sum"),
            )
            .reset_index()
        )
        summary["customer_rate"] = summary["customer_count"] / customer_count
        summary["revenue_share"] = summary["total_revenue"] / monetary_total
        segment_order = ["VIP", "Loyal", "New", "At Risk", "Promising", "Others"]
        summary["segment"] = pd.Categorical(
            summary["segment"], categories=segment_order, ordered=True
        )
        summary = summary.sort_values("segment").reset_index(drop=True)
        summary["segment"] = summary["segment"].astype("string")
        summary = summary.loc[
            :,
            [
                "segment",
                "customer_count",
                "customer_rate",
                "recency_mean",
                "recency_median",
                "frequency_mean",
                "frequency_median",
                "monetary_mean",
                "monetary_median",
                "total_revenue",
                "revenue_share",
            ],
        ]
        if int(summary["customer_count"].sum()) != customer_count:
            raise DataValidationError("Segment counts do not reconcile to customers")

        period_start = purchases[date_col].min()
        period_end = purchases[date_col].max()
        known_customers = frame[customer_col].dropna().nunique()
        if {"is_cancellation", "quantity", "unit_price"}.issubset(frame.columns):
            customerless_candidate = (
                missing_customer
                & dates.notna()
                & ~frame["is_cancellation"].fillna(False).astype(bool)
                & (pd.to_numeric(frame["quantity"], errors="coerce") > 0)
                & (pd.to_numeric(frame["unit_price"], errors="coerce") > 0)
            )
        else:
            customerless_candidate = missing_customer & dates.notna() & amounts.gt(0)
        if start is not None:
            customerless_candidate &= dates.ge(start)
        if end is not None:
            customerless_candidate &= dates.le(end)
        customerless_candidate &= dates.lt(reference)
        self.rfm_df = rfm
        self.segment_summary_df = summary
        self.rfm_report = {
            "reference_date": reference.isoformat(),
            "configured_start_date": start.isoformat() if start is not None else None,
            "configured_end_date": end.isoformat() if end is not None else None,
            "actual_purchase_start": period_start.isoformat(),
            "actual_purchase_end": period_end.isoformat(),
            "input_rows": int(len(frame)),
            "valid_purchase_rows": int(valid_flag.sum()),
            "eligible_purchase_rows": int(eligible.sum()),
            "excluded_missing_customer_or_order": int(
                (valid_flag & (missing_customer | missing_order)).sum()
            ),
            "missing_customer_otherwise_positive_purchase_rows": int(
                customerless_candidate.sum()
            ),
            "missing_customer_otherwise_positive_purchase_amount": float(
                amounts.loc[customerless_candidate].sum()
            ),
            "excluded_before_period": int(before_period.sum()),
            "excluded_after_period": int(after_period.sum()),
            "excluded_at_or_after_reference": int(at_or_after_reference.sum()),
            "customer_count": int(customer_count),
            "known_customer_count_in_input": int(known_customers),
            "known_customers_without_eligible_purchase": int(
                known_customers - customer_count
            ),
            "unique_order_count": int(purchases[order_col].nunique()),
            "monetary_total": monetary_total,
            "rfm_monetary_total": float(rfm["monetary"].sum()),
            "nonempty_segment_count": int(rfm["segment"].nunique()),
            "segment_counts": {
                str(key): int(value)
                for key, value in rfm["segment"].value_counts().items()
            },
            "score_policy": {
                "requested_quantiles": quantiles,
                "tie_policy": "qcut_duplicate_boundaries_dropped_no_id_ranking",
                "effective_bins_rescaled_to_1_through_4": True,
                "recency_direction": "lower_is_better",
                "frequency_direction": "higher_is_better",
                "monetary_direction": "higher_is_better",
                "recency": r_report,
                "frequency": f_report,
                "monetary": m_report,
            },
            "segment_priority": [
                "VIP",
                "Loyal",
                "New",
                "At Risk",
                "Promising",
                "Others",
            ],
            "segment_rules": {
                "VIP": "R=4 and F=4 and M=4",
                "Loyal": "R>=3 and F=4",
                "New": "Frequency=1, R>=3, and first purchase equals last purchase",
                "At Risk": "R<=2 and (F=4 or M>=3)",
                "Promising": "R>=3 and (F>=2 or M>=3)",
                "Others": "default",
            },
        }
        return self.rfm_df

    @staticmethod
    def _normalize_timestamp(
        value: Optional[Union[str, pd.Timestamp]], name: str
    ) -> Optional[pd.Timestamp]:
        if value is None:
            return None
        try:
            timestamp = pd.Timestamp(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name} is not a valid timestamp: {value!r}") from exc
        if pd.isna(timestamp):
            raise ValueError(f"{name} is not a valid timestamp: {value!r}")
        if timestamp.tzinfo is not None:
            timestamp = timestamp.tz_localize(None)
        return timestamp

    @staticmethod
    def _quantile_scores(
        values: pd.Series,
        quantiles: int = 4,
        higher_is_better: bool = True,
    ) -> Tuple[pd.Series, Dict[str, Any]]:
        """Score without splitting equal values by arbitrary row or ID order."""

        numeric = pd.to_numeric(values, errors="coerce")
        if numeric.isna().any() or not np.isfinite(numeric.to_numpy(dtype=float)).all():
            raise DataValidationError("RFM score input must contain finite numbers")
        unique_values = int(numeric.nunique())
        if unique_values == 0:
            raise DataValidationError("RFM score input is empty")
        if unique_values == 1:
            scores = pd.Series(2, index=values.index, dtype=np.int64)
            return scores, {
                "unique_values": 1,
                "effective_bins": 1,
                "bin_edges": [float(numeric.iloc[0]), float(numeric.iloc[0])],
                "assigned_score_levels": [2],
            }

        requested = min(int(quantiles), unique_values)
        codes, edges = pd.qcut(
            numeric,
            q=requested,
            labels=False,
            retbins=True,
            duplicates="drop",
        )
        effective_bins = int(len(edges) - 1)
        if effective_bins < 1 or codes.isna().any():
            raise DataValidationError("Unable to construct RFM quantile scores")
        levels = np.rint(np.linspace(1, 4, effective_bins)).astype(np.int64)
        scores = pd.Series(levels[codes.astype(np.int64)], index=values.index)
        if not higher_is_better:
            scores = 5 - scores
        return scores.astype(np.int64), {
            "unique_values": unique_values,
            "effective_bins": effective_bins,
            "bin_edges": [float(edge) for edge in edges],
            "assigned_score_levels": sorted(int(value) for value in scores.unique()),
        }

    @staticmethod
    def _assign_rfm_segments(rfm: pd.DataFrame) -> pd.Series:
        """Apply mutually exclusive segment rules in documented priority order."""

        segment = pd.Series("Others", index=rfm.index, dtype="string")
        unassigned = pd.Series(True, index=rfm.index, dtype=bool)
        rules = [
            ("VIP", (rfm["r_score"] == 4) & (rfm["f_score"] == 4) & (rfm["m_score"] == 4)),
            ("Loyal", (rfm["r_score"] >= 3) & (rfm["f_score"] == 4)),
            (
                "New",
                (rfm["frequency"] == 1)
                & (rfm["r_score"] >= 3)
                & (rfm["first_purchase"] == rfm["last_purchase"]),
            ),
            (
                "At Risk",
                (rfm["r_score"] <= 2)
                & ((rfm["f_score"] == 4) | (rfm["m_score"] >= 3)),
            ),
            (
                "Promising",
                (rfm["r_score"] >= 3)
                & ((rfm["f_score"] >= 2) | (rfm["m_score"] >= 3)),
            ),
        ]
        for name, condition in rules:
            selected = unassigned & condition
            segment.loc[selected] = name
            unassigned.loc[selected] = False
        return segment
