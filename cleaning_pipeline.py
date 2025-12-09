"""
Simple cleaning pipeline for Filmyie exports.

Usage (manual):
    python cleaning_pipeline.py
    python cleaning_pipeline.py data\Filmyie_Nov.csv

When called from Streamlit, it will be:
    python cleaning_pipeline.py data\Filmyie_orders_upload.csv
"""

import sys
from pathlib import Path
import pandas as pd


# -----------------------------
# 1. Decide which input file to use
# -----------------------------
def get_input_file() -> Path:
    """
    If a file path is passed as CLI argument, use that.
    Otherwise fall back to data/Filmyie_orders_export_dummy.csv.
    """
    if len(sys.argv) > 1:
        input_path = Path(sys.argv[1])
        print(f"[INFO] Using input file from argument: {input_path}")
    else:
        input_path = Path("data") / "Filmyie_orders_export_dummy.csv"
        print(f"[INFO] No argument passed. Using default: {input_path}")

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    return input_path


# -----------------------------
# 2. Basic helpers
# -----------------------------
def clean_numeric(series: pd.Series) -> pd.Series:
    """
    Remove non-numeric characters and convert to float.
    Works for currency columns like Total Amount, Refunded Amount, etc.
    """
    return (
        series.astype(str)
        .str.replace(r"[^\d\.\-]", "", regex=True)
        .replace({"": None})
        .astype(float)
    )


def strip_strings(df: pd.DataFrame) -> pd.DataFrame:
    """
    Strip leading/trailing spaces from string columns.
    """
    for col in df.columns:
        if df[col].dtype == "object":
            df[col] = df[col].astype(str).str.strip()
    return df


# -----------------------------
# 3. Main cleaning logic
# -----------------------------
def run_cleaning(input_file: Path):
    print("[INFO] Reading raw file:", input_file)
    df_raw = pd.read_csv(input_file, low_memory=False)

    # Ensure output folder exists
    output_dir = Path("output")
    output_dir.mkdir(exist_ok=True)

    # Basic strip
    df = df_raw.copy()
    df = strip_strings(df)

    # Detect common columns for cleaning
    col_date = None
    for c in ["Order Date", "order_date", "created_at", "Created At", "Date"]:
        if c in df.columns:
            col_date = c
            break

    col_amount = None
    for c in ["Total Amount", "Total", "Amount", "order_total", "grand_total", "Total Price"]:
        if c in df.columns:
            col_amount = c
            break

    col_refunded = None
    for c in ["Refunded Amount", "Refund Amount", "refunded_amount", "refund_amount"]:
        if c in df.columns:
            col_refunded = c
            break

    col_order_id = None
    for c in ["Order ID", "OrderID", "order_id", "Order Number", "Order No", "OrderNumber", "order number"]:
        if c in df.columns:
            col_order_id = c
            break

    # Parse dates if possible
    if col_date:
        print(f"[INFO] Parsing date column: {col_date}")
        df[col_date] = pd.to_datetime(df[col_date], errors="coerce")

    # Clean numeric columns
    if col_amount:
        print(f"[INFO] Cleaning numeric column: {col_amount}")
        df[col_amount] = clean_numeric(df[col_amount])

    if col_refunded:
        print(f"[INFO] Cleaning numeric column: {col_refunded}")
        df[col_refunded] = clean_numeric(df[col_refunded])
    else:
        # create a zero column for refunded amount to keep things simple
        df["Refunded Amount (cleaned)"] = 0.0

    # -----------------------------
    # 3a. Decide what rows to remove
    # -----------------------------
    # We will mark rows as "bad" (to removed_rows.csv) if:
    # - They have no Order ID at all, OR
    # - They have a completely empty row (all NaN)
    # (You can add more conditions later if needed.)
    print("[INFO] Determining removed rows...")
    if col_order_id:
        missing_order_id = df[col_order_id].isna() | (df[col_order_id].astype(str).str.strip() == "")
    else:
        missing_order_id = pd.Series(False, index=df.index)

    all_nan = df.isna().all(axis=1)

    remove_mask = missing_order_id | all_nan

    removed_rows = df[remove_mask].copy()
    cleaned_df = df[~remove_mask].copy()

    print(f"[INFO] Total rows in raw file:   {len(df_raw)}")
    print(f"[INFO] Rows moved to removed:   {len(removed_rows)}")
    print(f"[INFO] Rows kept as 'cleaned':  {len(cleaned_df)}")

    # -----------------------------
    # 4. Save outputs
    # -----------------------------
    cleaned_orders_path = output_dir / "cleaned_orders.csv"
    cleaned_lineitems_path = output_dir / "cleaned_lineitems.csv"
    removed_rows_path = output_dir / "removed_rows.csv"

    print("[INFO] Writing cleaned orders to:", cleaned_orders_path)
    cleaned_df.to_csv(cleaned_orders_path, index=False)

    # For now, we also write the same cleaned data to cleaned_lineitems.csv
    # (Your Streamlit app mainly uses cleaned_orders.csv; this keeps compatibility.)
    print("[INFO] Writing cleaned lineitems to:", cleaned_lineitems_path)
    cleaned_df.to_csv(cleaned_lineitems_path, index=False)

    print("[INFO] Writing removed rows to:", removed_rows_path)
    removed_rows.to_csv(removed_rows_path, index=False)

    print("[INFO] Cleaning pipeline completed successfully.")


# -----------------------------
# 5. Script entry point
# -----------------------------
def main():
    try:
        input_file = get_input_file()
        run_cleaning(input_file)
    except Exception as e:
        print("[ERROR] Cleaning pipeline failed:", str(e))
        # Make sure process exits with non-zero code so Streamlit can show failure
        sys.exit(1)


if __name__ == "__main__":
    main()
