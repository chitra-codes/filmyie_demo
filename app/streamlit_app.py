import io
from pathlib import Path
import re
import pandas as pd
import streamlit as st
import plotly.express as px
import os
import sys
import subprocess
import shutil

# --- Authentication (simple PIN gate) -------------------------------------

CLIENT_PIN = "123456"   # replace with your client PIN (6 digits)
DEMO_PIN   = "123456"   # replace with your public-demo PIN (6 digits)

# Allow either pin (so same codebase can be used for both client/demo if you want)
ALLOWED_PINS = {CLIENT_PIN: "client", DEMO_PIN: "demo"}

# Render minimal login UI in the sidebar (so users must enter PIN to proceed)
with st.sidebar:
    st.markdown("## Secure access")
    entered_pin = st.text_input("Enter 6-digit PIN to access the app", type="password", max_chars=6, key="auth_pin")
    st.caption("This tool analyses Shopify Orders export CSV files. (See README)")

# Validate PIN
_user_mode = None
if entered_pin:
    if entered_pin in ALLOWED_PINS:
        _user_mode = ALLOWED_PINS[entered_pin]
        # flag in session state so upload/clean won't re-run unnecessarily
        st.session_state["_auth_ok"] = True
        st.session_state["_auth_mode"] = _user_mode
        st.success(f"Access granted ({_user_mode} mode).")
    else:
        st.session_state["_auth_ok"] = False
        st.session_state["_auth_mode"] = None
        st.warning("Invalid PIN. If you don't have a PIN, request it from the owner.")
        # prevent rest of app rendering
        st.stop()
else:
    # no pin entered yet: block the rest until user provides pin
    if "auth_checked_once" not in st.session_state:
        st.session_state["auth_checked_once"] = True
    st.info("Enter 6-digit PIN (in sidebar) to view this dashboard.")
    st.stop()

# If execution reaches here, PIN is valid and st.session_state['_auth_ok'] should be True.
# Optionally: you can show which mode (client / demo) is active:
if st.session_state.get("_auth_mode") == "client":
    st.write("**Mode:** Client (private workspace)")
elif st.session_state.get("_auth_mode") == "demo":
    st.write("**Mode:** Demo (sanitised dummy dataset)")

# -------------------------------------------------
# Page config
# -------------------------------------------------
st.set_page_config(page_title="Filmyie — Data Analysis", layout="wide")

# -------------------------------------------------
# Upload + auto-run cleaning block (with session guard)
# -------------------------------------------------
DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)
UPLOAD_TARGET = DATA_DIR / "Filmyie_orders_upload.csv"
RAW_TEMPLATE = DATA_DIR / "Filmyie_orders_export_dummy.csv"   # also used as RAW_SOURCE

# Session flags to avoid re-running cleaning again and again for same file
if "last_uploaded_key" not in st.session_state:
    st.session_state["last_uploaded_key"] = None
if "cleaning_done" not in st.session_state:
    st.session_state["cleaning_done"] = False

with st.sidebar:
    st.markdown("## Upload raw Filmyie export")
    st.caption("This tool expects a Shopify 'Orders' export CSV / Excel (Shopify admin → Orders → Export).")
    st.info("📌 Upload disabled for demo version.\n\nThis public demo uses anonymized sample data only.")

    uploaded = None

    #uploaded = st.file_uploader(
        #"Upload raw orders CSV / Excel (client export). Only .csv / .xlsx allowed.",
        #type=["csv", "xlsx"],
        #accept_multiple_files=False,
        #help="Upload the raw export. The app will validate and run the cleaning pipeline automatically.",
    #)

    if uploaded is not None:
        # Build a simple "key" from name + size to detect new file
        upload_key = f"{uploaded.name}|{uploaded.size}"

        # If same file already processed this session, don't re-run cleaning
        if (
            st.session_state.get("last_uploaded_key") == upload_key
            and st.session_state.get("cleaning_done", False)
        ):
            st.success(f"Using cleaned data from last upload: **{uploaded.name}**")
        else:
            # 1) Save uploaded file to UPLOAD_TARGET
            try:
                suffix = Path(uploaded.name).suffix.lower()
                if suffix not in (".csv", ".xlsx"):
                    st.error("Only .csv or .xlsx files are allowed.")
                    st.stop()

                with open(UPLOAD_TARGET, "wb") as f:
                    f.write(uploaded.getbuffer())
            except Exception as e:
                st.error(f"Could not save uploaded file: {e}")
                st.stop()

            # 2) Quick column inspection helper
            def _load_cols(path: Path):
                try:
                    if path.suffix.lower() == ".xlsx":
                        return pd.read_excel(path, nrows=3).columns.tolist()
                    return pd.read_csv(path, nrows=3).columns.tolist()
                except Exception:
                    return None

            uploaded_cols = _load_cols(UPLOAD_TARGET)
            if uploaded_cols is None:
                st.error("Cannot read the uploaded file (failed to detect columns).")
                st.stop()

            # 3) If template exists, check structure (strict column match)
            if RAW_TEMPLATE.exists():
                template_cols = _load_cols(RAW_TEMPLATE)
                if template_cols is None:
                    st.warning("Template file exists but could not be read for column comparison.")
                else:
                    def _norm(cols):
                        return {str(c).strip().lower() for c in (cols or [])}

                    template_norm = _norm(template_cols)
                    uploaded_norm = _norm(uploaded_cols)

                    if template_norm != uploaded_norm:
                        missing = sorted(list(template_norm - uploaded_norm))
                        extra = sorted(list(uploaded_norm - template_norm))
                        st.error("Your downloaded CSV file does not match the expected Filmyie export format.")
                        if missing:
                            st.info(f"Columns present in Filmyie template but missing in upload: {missing}")
                        if extra:
                            st.info(f"Extra columns in upload not in template: {extra}")
                        st.stop()

            # 4) Copy upload into RAW_TEMPLATE (so RAW_SOURCE always matches latest upload)
            try:
                shutil.copy(UPLOAD_TARGET, RAW_TEMPLATE)
            except Exception as e:
                st.error(f"Could not copy uploaded file to template location: {e}")
                st.stop()

            # 5) Locate cleaning_pipeline.py
            this_file = Path(__file__).resolve()
            candidates = [
                this_file.parent / "cleaning_pipeline.py",          # app/cleaning_pipeline.py
                this_file.parent.parent / "cleaning_pipeline.py",   # project_root/cleaning_pipeline.py
                Path.cwd() / "cleaning_pipeline.py",                # current working dir
            ]
            cleaning_script = None
            for c in candidates:
                if c.exists():
                    cleaning_script = c
                    break

            if cleaning_script is None:
                st.error(
                    "Could not find cleaning_pipeline.py.\n\n"
                    "Expected it in one of:\n"
                    f"- {candidates[0]}\n"
                    f"- {candidates[1]}\n"
                    f"- {candidates[2]}"
                )
                st.stop()

            # 6) Run cleaning pipeline, passing the uploaded file path as argument
            st.info("Saved upload — running cleaning pipeline (this may take a moment)...")
            try:
                proc = subprocess.run(
                    [sys.executable, str(cleaning_script), str(UPLOAD_TARGET)],
                    check=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=600,
                )

                st.success("Cleaning completed successfully.")
                try:
                    st.toast("Cleaning completed successfully. Dashboard refreshed with new data.", icon="✅")
                except Exception:
                    pass

                # Optional debug: show pipeline logs
                if proc.stdout:
                    st.code(proc.stdout[:2000])
                if proc.stderr:
                    st.code(proc.stderr[:2000])

                # Mark this file as cleaned for this session
                st.session_state["last_uploaded_key"] = upload_key
                st.session_state["cleaning_done"] = True

            except subprocess.CalledProcessError as e:
                st.error(f"Cleaning pipeline failed: returncode={e.returncode}")
                st.code(e.stderr or str(e))
                st.stop()
            except Exception as e:
                st.error(f"Cleaning pipeline failed: {e}")
                st.stop()

            # 7) Reload the app so SOURCE picks up new cleaned files
            st.rerun()
    else:
        print()
        #st.info("Upload a raw Filmyie export (.csv / .xlsx) to refresh data.")

# -------------------------------------------------
# Auto-detect cleaned source and raw source
# -------------------------------------------------
THIS_FILE = Path(__file__).resolve()
candidates = [THIS_FILE.parent, THIS_FILE.parent.parent, Path.cwd()]

OUTPUT_CSV_CANDIDATES = [
    Path("output") / "cleaned_orders.csv",
    Path("output") / "cleaned_lineitems.csv",
    Path("output") / "cleaned_orders_export.csv",
    Path("output") / "cleaned.csv",
    Path("output") / "Filmyie_CleanedOrders.csv",
]
OUTPUT_XLSX = Path("output") / "Filmyie_CleanedAnalysis_Dashboard.xlsx"
RAW_FALLBACK = Path("data") / "Filmyie_orders_export_dummy.csv"

def find_cleaned_source():
    for root in candidates:
        root = Path(root)
        # 1) Prefer standard cleaned outputs in fixed order
        for candidate in OUTPUT_CSV_CANDIDATES:
            p = (root / candidate).resolve()
            if p.exists():
                return {"type": "csv", "path": p}
        # 2) Excel cleaned output
        p_x = (root / OUTPUT_XLSX).resolve()
        if p_x.exists():
            return {"type": "xlsx", "path": p_x}
        # 3) Any *cleaned*.csv in output
        out_dir = (root / "output")
        if out_dir.exists():
            for pattern in ("*cleaned*.csv", "*clean*.csv", "*orders*.csv"):
                files = sorted(out_dir.glob(pattern))
                if files:
                    return {"type": "csv", "path": files[0].resolve()}
    # Last resort: any *cleaned*.csv in current folder
    for f in Path(".").glob("*cleaned*.csv"):
        return {"type": "csv", "path": f.resolve()}
    return {"type": None, "path": None}


SOURCE = find_cleaned_source()


def find_raw_source():
    # Raw source is always the latest template (we overwrite it from upload)
    p = RAW_FALLBACK.resolve()
    return p if p.exists() else None


RAW_SOURCE = find_raw_source()

# -------------------------------------------------
# Load helpers (NO CACHE to avoid stale data)
# -------------------------------------------------
def load_dataframe(path_info):
    """path_info: dict with {type:'csv'|'xlsx', path: Path} or just Path"""
    if path_info is None:
        return None
    try:
        if isinstance(path_info, dict):
            p = path_info["path"]
            t = path_info["type"]
        else:
            p = Path(path_info)
            t = "csv" if p.suffix.lower() == ".csv" else "xlsx"
        if t == "xlsx":
            try:
                return pd.read_excel(p, sheet_name="Cleaned Data", engine="openpyxl")
            except Exception:
                return pd.read_excel(p, engine="openpyxl")
        else:
            return pd.read_csv(p, low_memory=False)
    except Exception as e:
        st.error(f"Failed to load {p}: {e}")
        return None


def to_excel_bytes(df):
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="xlsxwriter", datetime_format="yyyy-mm-dd hh:mm:ss") as writer:
        df.to_excel(writer, sheet_name="Cleaned Data", index=False)
    return buf.getvalue()

# -------------------------------------------------
# Column detection & display helpers
# -------------------------------------------------
def detect_column(df, candidates, allow_fuzzy=True):
    """
    Try to find a column in df that matches any of the candidate names.
    """
    # 1) Exact match
    for c in candidates:
        if c in df.columns:
            return c

    if not allow_fuzzy:
        return None

    # 2) Case-insensitive match
    cols_lower = {str(col).strip().lower(): col for col in df.columns}
    for c in candidates:
        key = str(c).strip().lower()
        if key in cols_lower:
            return cols_lower[key]

    # 3) Heuristic: if candidates look like date, amount, qty etc.
    joined = " ".join(str(c) for c in candidates).lower()

    # Date-like
    if "date" in joined:
        for col in df.columns:
            if "date" in str(col).lower():
                return col

    # Amount / Total / Price-like
    if any(tok in joined for tok in ["amount", "total", "price", "amt"]):
        for col in df.columns:
            name = str(col).lower()
            if any(tok in name for tok in ["amount", "total", "price", "amt"]):
                return col

    # Quantity / QTY-like
    if any(tok in joined for tok in ["quantity", "qty"]):
        for col in df.columns:
            name = str(col).lower()
            if any(tok in name for tok in ["quantity", "qty"]):
                return col

    return None


def guess_order_id_col(df):
    return detect_column(
        df,
        ["Order ID", "OrderID", "order_id", "Order No", "Order Number", "order number", "OrderNumber"],
    )


def drop_index_like_columns_for_display(df):
    df2 = df.copy()
    n = len(df2)
    to_drop = []
    cols = list(df2.columns)
    idx_values = list(range(n))
    idx_values_1 = list(range(1, n + 1))

    for col in cols:
        name = str(col)
        low = name.lower()
        if low.startswith("unnamed"):
            to_drop.append(col)
            continue
        if low in ("index", "row index", "rowindex"):
            to_drop.append(col)
            continue
        if low in ("id", "rowid", "row_id", "row"):
            try:
                series = df2[col].dropna().astype(str).str.strip()
                nums = pd.to_numeric(series, errors="coerce")
                if nums.isna().sum() == 0:
                    arr = nums.astype(int).tolist()
                    if arr == idx_values or arr == idx_values_1:
                        to_drop.append(col)
                        continue
                str_index = list(map(str, list(df2.index)))
                if series.tolist() == str_index or series.tolist() == list(map(str, idx_values_1)):
                    to_drop.append(col)
                    continue
            except Exception:
                pass
    if to_drop:
        df2 = df2.drop(columns=to_drop)
    return df2


def disp(df_in):
    if df_in is None:
        return df_in
    try:
        if hasattr(df_in, "empty") and df_in.empty:
            return df_in
        return drop_index_like_columns_for_display(df_in.reset_index(drop=True))
    except Exception:
        return df_in

# -------------------------------------------------
# UI – load source
# -------------------------------------------------
st.title("Filmyie — Cleaned Data & Analysis")

if not SOURCE["path"]:
    st.error(
        "No cleaned source found automatically. Ensure cleaning_pipeline.py created a cleaned file in output/."
    )
    st.stop()

st.markdown(f"**Using cleaned source:** `{SOURCE['path'].as_posix()}`")

df = load_dataframe(SOURCE)
if df is None:
    st.error("Could not load the detected source. Check file format and permissions.")
    st.stop()

st.markdown(f"**Rows:** {len(df):,} | **Columns:** {df.shape[1]}")

# Column detection
col_amount = detect_column(df, ["Total Amount", "Total", "Amount", "order_total", "grand_total", "Total Price"])
col_order_id = guess_order_id_col(df)
col_date = detect_column(df, ["Order Date", "order_date", "created_at", "Created At", "Date"])
col_product = detect_column(df, ["Product Title", "Product", "Lineitem name", "Product Name", "Item Title"])
col_email = detect_column(df, ["Customer Email", "Email", "Billing Email", "buyer_email"])
col_qty = detect_column(df, ["Quantity", "Qty", "QTY", "quantity"])
col_payment = detect_column(df, ["Payment Method", "Payment Type", "payment_method", "Payment"])
col_status = detect_column(df, ["Fulfillment Status", "Order Status", "Status", "status", "order_status"])
col_state = detect_column(df, ["State", "Shipping State", "Shipping Province", "Billing State", "state"])
col_paystatus = detect_column(
    df,
    ["Payment Status", "payment_status", "Financial Status", "financial_status", "Financial status"]
)
col_cancelled_at = detect_column(df, ["Cancelled at", "Cancelled At", "cancelled_at", "cancelled_date"])
col_refunded_amt = detect_column(df, ["Refunded Amount", "Refund Amount", "refunded_amount", "refund_amount"])
col_outstanding = detect_column(df, ["Outstanding Balance", "outstanding_balance", "outstanding"])

# -------------------------
# Sidebar filters
# -------------------------
with st.sidebar:
    st.header("Filters")

    # ---- Date range filter (Start / End date) ----
    if col_date:
        try:
            df[col_date] = pd.to_datetime(df[col_date], errors="coerce")
            if hasattr(df[col_date].dt, "tz") and df[col_date].dt.tz is not None:
                df[col_date] = df[col_date].dt.tz_convert(None)

            min_date = df[col_date].min().date()
            max_date = df[col_date].max().date()

            start_date = st.date_input(
                "Start date",
                value=min_date,
                min_value=min_date,
                max_value=max_date,
                key="f_start",
            )
            end_date = st.date_input(
                "End date",
                value=max_date,
                min_value=min_date,
                max_value=max_date,
                key="f_end",
            )
        except Exception:
            start_date = None
            end_date = None
    else:
        start_date = None
        end_date = None

    # ---- Payment Status filter (logical Paid / Voided using Financial/Payment Status) ----
    payment_statuses = []          # canonical values: ["Paid"], ["Voided"], or both
    pay_col_for_filter = None

    # Pick best column for status: Payment Status / Financial Status / detected paystatus / payment method
    for candidate in [
        "Payment Status",
        "Financial Status",
        "financial_status",
        "Financial status",
        col_paystatus,
        col_payment,
    ]:
        if isinstance(candidate, str) and candidate in df.columns:
            pay_col_for_filter = candidate
            break

    if pay_col_for_filter:
        raw_series = df[pay_col_for_filter].dropna().astype(str)
        norm_series = raw_series.str.strip().str.lower()

        has_paid = norm_series.str.contains("paid").any()
        has_voided = norm_series.str.contains("void").any()

        canonical_options = []
        if has_paid:
            canonical_options.append("Paid")
        if has_voided:
            canonical_options.append("Voided")

        if canonical_options:
            payment_statuses = st.multiselect(
                "Payment Status / Order (Paid / Voided)",
                options=canonical_options,
                default=canonical_options,
                key="f_payment",
            )
        else:
            st.info("No 'Paid' or 'Voided' like values found in the payment / financial status column.")
            payment_statuses = []
    else:
        payment_statuses = []

    # ---- Fulfillment Status filter ----
    if "Fulfillment Status" in df.columns:
        unique_ful = (
            df["Fulfillment Status"]
            .dropna()
            .astype(str)
            .str.strip()
            .unique()
            .tolist()
        )
        fulfillment_statuses = st.multiselect(
            "Fulfillment Status",
            options=sorted(unique_ful),
            default=sorted(unique_ful),
            key="f_ful",
        )
    else:
        fulfillment_statuses = []

    # ---- Search box ----
    search_text = st.text_input("Search (Order Number / Email / Order ID)", key="f_search")

    # ---- Download full cleaned data ----
    st.markdown("---")
    st.markdown("Download full cleaned data:")
    try:
        if SOURCE["path"].suffix.lower() in (".xlsx", ".xls"):
            raw_bytes = open(SOURCE["path"], "rb").read()
            st.download_button(
                "Download full cleaned Excel",
                data=raw_bytes,
                file_name=SOURCE["path"].name,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        else:
            csv_bytes = df.to_csv(index=False).encode("utf-8")
            st.download_button(
                "Download full cleaned CSV",
                data=csv_bytes,
                file_name=SOURCE["path"].name,
                mime="text/csv",
            )
    except Exception as e:
        st.warning(f"Download not available: {e}")


# -------------------------
# Apply filters to working df
# -------------------------
def filter_df_generic(df, start_date, end_date, payment_statuses, fulfillment_statuses, search_text):
    df_filtered = df.copy()

    # --- Normalize date column (remove timezone if present) ---
    if col_date and col_date in df_filtered.columns:
        try:
            df_filtered[col_date] = pd.to_datetime(df_filtered[col_date], errors="coerce")
            if hasattr(df_filtered[col_date].dt, "tz") and df_filtered[col_date].dt.tz is not None:
                df_filtered[col_date] = df_filtered[col_date].dt.tz_convert(None)
        except Exception:
            pass

    # --- Apply date filters ---
    if start_date and col_date and col_date in df_filtered.columns:
        start_ts = pd.to_datetime(start_date)
        df_filtered = df_filtered[df_filtered[col_date] >= start_ts]

    if end_date and col_date and col_date in df_filtered.columns:
        end_ts = pd.to_datetime(end_date)
        df_filtered = df_filtered[df_filtered[col_date] <= end_ts]

    # --- Payment Status filter (Paid / Voided based on contains) ---
    if payment_statuses:
        pay_col = None
        for candidate in [
            "Payment Status",
            "Financial Status",
            "financial_status",
            "Financial status",
            col_paystatus,
            col_payment,
        ]:
            if isinstance(candidate, str) and candidate in df_filtered.columns:
                pay_col = candidate
                break

        if pay_col:
            norm = df_filtered[pay_col].astype(str).str.strip().str.lower()
            mask = pd.Series(False, index=df_filtered.index)

            if "Paid" in payment_statuses:
                mask |= norm.str.contains("paid")     # "paid", "PAID", "paid - online", etc.
            if "Voided" in payment_statuses:
                mask |= norm.str.contains("void")     # "voided", "void", "order voided", etc.

            df_filtered = df_filtered[mask]

    # --- Fulfillment Status filter ---
    if fulfillment_statuses and "Fulfillment Status" in df_filtered.columns:
        df_filtered["Fulfillment Status"] = df_filtered["Fulfillment Status"].astype(str).str.strip()
        df_filtered = df_filtered[df_filtered["Fulfillment Status"].isin(fulfillment_statuses)]

    # --- Search filter ---
    if search_text:
        s = search_text.strip().lower()
        mask = pd.Series(False, index=df_filtered.index)
        for c in ["Order Number", "Customer Email", "Order ID", "Email", "Order No"]:
            if c in df_filtered.columns:
                mask = mask | df_filtered[c].astype(str).str.lower().fillna("").str.contains(s)
        df_filtered = df_filtered[mask]

    return df_filtered


df_filtered = filter_df_generic(
    df,
    start_date,
    end_date,
    payment_statuses,
    fulfillment_statuses,
    search_text,
)

# -------------------------------------------------
# Derived helper columns (one-time, used by all tabs)
# -------------------------------------------------
# Numeric conversions
try:
    if col_amount and col_amount in df_filtered.columns:
        df_filtered[col_amount] = pd.to_numeric(
            df_filtered[col_amount].astype(str).str.replace(r"[^\d\.\-]", "", regex=True), errors="coerce"
        )
except Exception:
    pass

try:
    if col_qty and col_qty in df_filtered.columns:
        df_filtered[col_qty] = pd.to_numeric(df_filtered[col_qty], errors="coerce")
except Exception:
    pass

# Refunded amount fallback
if col_refunded_amt and col_refunded_amt in df_filtered.columns:
    try:
        df_filtered[col_refunded_amt] = pd.to_numeric(
            df_filtered[col_refunded_amt].astype(str).str.replace(r"[^\d\.\-]", "", regex=True),
            errors="coerce",
        ).fillna(0.0)
    except Exception:
        df_filtered[col_refunded_amt] = df_filtered[col_refunded_amt].fillna(0.0)
else:
    df_filtered["_refund_amt_fallback"] = 0.0
    col_refunded_amt = "_refund_amt_fallback"


def _classify_payment_method(val):
    try:
        s = str(val).strip().lower()
    except Exception:
        s = ""
    if s == "" or s in ("nan", "none"):
        return "Other / Unknown"
    cod_tokens = ("cod", "cash on delivery", "cash_on_delivery", "pay on delivery", "payondelivery")
    prepaid_tokens = (
        "card",
        "visa",
        "master",
        "rupay",
        "upi",
        "razorpay",
        "stripe",
        "netbanking",
        "wallet",
        "paytm",
        "gpay",
        "paypal",
        "online",
        "paid",
        "payment",
    )
    if any(tok in s for tok in cod_tokens):
        return "COD"
    if any(tok in s for tok in prepaid_tokens):
        return "Prepaid"
    if "cash" in s:
        return "COD"
    return "Other / Unknown"


try:
    if col_payment and col_payment in df_filtered.columns:
        df_filtered["_payment_group"] = df_filtered[col_payment].apply(_classify_payment_method)
    else:
        if "_payment_group" not in df_filtered.columns:
            df_filtered["_payment_group"] = "Other / Unknown"
except Exception:
    if "_payment_group" not in df_filtered.columns:
        df_filtered["_payment_group"] = "Other / Unknown"


if "_derived_status" not in df_filtered.columns:

    def _derive_order_status_row(row):
        paystat = str(row.get(col_paystatus, "")).strip().lower() if col_paystatus else ""
        ful_raw = str(row.get(col_status, "")).strip().lower() if col_status else ""
        ful = re.sub(r"\s+", " ", ful_raw).strip()
        cancelled = row.get(col_cancelled_at) if col_cancelled_at else None

        refunded = 0.0
        try:
            if col_refunded_amt and col_refunded_amt in row:
                refunded = float(str(row[col_refunded_amt]).replace(",", "").strip() or 0)
        except Exception:
            refunded = 0.0

        def has_word(text, word):
            return bool(re.search(rf"\b{re.escape(word)}\b", text))

        is_unfulfilled = ("unful" in ful) or has_word(ful, "unfulfilled")
        is_returned = any(has_word(ful, k) for k in ["returned", "return"]) or ("rto" in ful)
        is_delivered = any(has_word(ful, k) for k in ["fulfilled", "delivered", "shipped"]) and not is_unfulfilled
        is_paid = any(k in paystat for k in ["paid", "success", "succeeded"])
        cancelled_empty = (not pd.notna(cancelled)) or (str(cancelled).strip() == "")
        refunded_gt_0 = refunded and float(refunded) > 0

        if refunded_gt_0:
            return "Refunded"
        if pd.notna(cancelled) and str(cancelled).strip() != "":
            return "Cancelled"
        if is_returned:
            return "RTO/Returned"
        if is_paid and is_unfulfilled and cancelled_empty:
            return "Not Delivered"
        if is_delivered:
            return "Delivered"
        return "Other / Unknown"

    try:
        df_filtered["_derived_status"] = df_filtered.apply(_derive_order_status_row, axis=1)
    except Exception:
        df_filtered["_derived_status"] = "Other / Unknown"


# -------------------------------------------------
# Main tabs
# -------------------------------------------------
tab_dashboard, tab_analysis, tab_cleaned = st.tabs(
    ["Dashboard", "Analysis", "Cleaned Data"]
)

# -------------------------------------------------
# Dashboard tab (UNCHANGED as requested)
# -------------------------------------------------
with tab_dashboard:
    st.subheader("Key Metrics")

    # Key metrics (recompute from filtered df)
    try:
        total_orders_dash = int(df_filtered[col_order_id].nunique()) if (col_order_id and col_order_id in df_filtered.columns) else len(df_filtered)
    except Exception:
        total_orders_dash = len(df_filtered)

    try:
        delivered_revenue_dash = df_filtered.loc[df_filtered["_derived_status"] == "Delivered", col_amount].sum(min_count=1) if (col_amount and col_amount in df_filtered.columns) else 0.0
    except Exception:
        delivered_revenue_dash = 0.0

    try:
        total_refunds_dash = df_filtered[col_refunded_amt].sum(min_count=1) if (col_refunded_amt and col_refunded_amt in df_filtered.columns) else 0.0
    except Exception:
        total_refunds_dash = 0.0

    net_revenue_dash = (delivered_revenue_dash or 0.0) - (total_refunds_dash or 0.0)

    try:
        delivered_count_dash = int(df_filtered[df_filtered["_derived_status"] == "Delivered"].shape[0])
    except Exception:
        delivered_count_dash = 0

    aov_dash = (net_revenue_dash / delivered_count_dash) if delivered_count_dash else 0.0

    cancelled_count_dash = int(df_filtered[df_filtered["_derived_status"] == "Cancelled"].shape[0]) if "_derived_status" in df_filtered.columns else 0
    refunded_count_dash = int(df_filtered[df_filtered["_derived_status"] == "Refunded"].shape[0]) if "_derived_status" in df_filtered.columns else 0
    refunded_amount_dash = float(total_refunds_dash or 0.0)

    k1, k2, k3, k4, k5, k6 = st.columns([1.2, 1.6, 1.2, 1.0, 1.0, 1.2])
    k1.metric("Total Orders", f"{total_orders_dash:,}")
    k2.metric("Total Revenue (net)", f"₹ {net_revenue_dash:,.2f}")
    k3.metric("AOV (Delivered)", f"₹ {aov_dash:,.2f}")
    k4.metric("Delivered", f"{delivered_count_dash:,}")
    k5.metric("Cancelled Orders", f"{cancelled_count_dash:,}")
    k6.metric("Refunded Orders", f"{refunded_count_dash:,} / ₹ {refunded_amount_dash:,.2f}")

    st.markdown("---")  # line after key metrics

    # ---------- Row 1: Sales Trend (left) | Top Products (right) ----------
    row1_left, row1_right = st.columns([1.4, 1.2])

    # Sales Trend (left): LINE CHART ONLY (table removed)
    with row1_left:
        st.markdown("#### Sales Trend")
        if col_date and col_date in df_filtered.columns and col_amount and col_amount in df_filtered.columns:
            tmp = df_filtered[[col_date, col_amount]].dropna(subset=[col_date])
            tmp["year_month"] = tmp[col_date].dt.to_period("M").astype(str)
            monthly = tmp.groupby("year_month").agg(monthly_revenue=(col_amount, "sum")).reset_index().sort_values("year_month")
            if monthly.empty:
                st.info("No monthly data available for Sales Trend.")
            else:
                fig_trend = px.line(monthly, x="year_month", y="monthly_revenue", markers=True, title="Monthly Revenue Trend")
                fig_trend.update_xaxes(type="category", title="")
                fig_trend.update_yaxes(title="Revenue")
                fig_trend.update_traces(hovertemplate="%{x}  Revenue = ₹%{y:,.2f}<extra></extra>")
                st.plotly_chart(fig_trend, use_container_width=True, key="dashboard_trend")
        else:
            st.info("Order Date or Amount missing — Sales Trend unavailable.")

    # Top Products (right): aggregated by base product, table only (no bar)
    with row1_right:
        st.markdown("#### Top Products")
        if col_product and col_product in df_filtered.columns:
            if col_qty and col_qty in df_filtered.columns:
                df_filtered[col_qty] = pd.to_numeric(df_filtered[col_qty], errors="coerce").fillna(0)
                units_col = col_qty
            else:
                df_filtered["_unit_count_fallback"] = 1
                units_col = "_unit_count_fallback"

            def normalize_product_name(name):
                s = str(name).strip()
                s = re.sub(r"\s*-\s*\d+\s*$", "", s)
                s = re.sub(r"\s*/\s*[A-Za-z0-9\-\+]+$", "", s)
                s = re.sub(r"\s*-\s*[A-Za-z0-9]{1,4}\s*$", "", s)
                s = re.sub(r"\s{2,}", " ", s).strip()
                return s

            tmp_prod = df_filtered[[col_product, units_col]].copy()
            tmp_prod = tmp_prod.rename(columns={col_product: "product", units_col: "units"})
            tmp_prod["product"] = tmp_prod["product"].astype(str).fillna("").str.strip()
            tmp_prod["base_product"] = tmp_prod["product"].apply(normalize_product_name)

            if col_amount and col_amount in df_filtered.columns:
                tmp_amt = df_filtered[[col_product, col_amount]].copy()
                tmp_amt = tmp_amt.rename(columns={col_product: "product", col_amount: "amount"})
                tmp_amt["product"] = tmp_amt["product"].astype(str).fillna("").str.strip()
                tmp_amt["base_product"] = tmp_amt["product"].apply(normalize_product_name)
                prod_agg = tmp_amt.groupby("base_product", as_index=False)["amount"].sum().rename(columns={"amount": "Sales"})
            else:
                prod_agg = tmp_prod.groupby("base_product", as_index=False)["units"].sum().rename(columns={"units": "Sales"})

            prod_agg = prod_agg.sort_values("Sales", ascending=False).reset_index(drop=True)
            prod_agg = prod_agg.rename(columns={"Sales": "Sales (Rs.)"})
            prod_agg = prod_agg.rename(columns={"base_product": "Product Name"})
            if prod_agg.empty:
                st.info("No product data detected.")
            else:
                st.dataframe(drop_index_like_columns_for_display(prod_agg.head(50)), use_container_width=True, hide_index=True)
        else:
            st.info("Product column not detected in cleaned data.")

    # ---------- Row 2: Payment Methods (left) | Order Status Summary (right) ----------
    row2_left, row2_right = st.columns([1.2, 1.2])

    # Payment Methods (left): TABLE ONLY
    with row2_left:
        st.markdown("#### Payment Methods")
        if col_payment and col_payment in df_filtered.columns:
            pay_summary = (
                df_filtered.groupby(col_payment)
                .size()
                .reset_index(name="Orders")
                .sort_values("Orders", ascending=False)
                .reset_index(drop=True)
            )
            st.dataframe(drop_index_like_columns_for_display(pay_summary), use_container_width=True, hide_index=True)
        elif "_payment_group" in df_filtered.columns:
            pay_df = (df_filtered.groupby("_payment_group").size().reset_index(name="Orders").sort_values("Orders", ascending=False))
            st.dataframe(drop_index_like_columns_for_display(pay_df), use_container_width=True, hide_index=True)
        else:
            st.info("No payment method column detected.")

    # Order Status Summary (right): TABLE ONLY
    with row2_right:
        st.markdown("#### Order Status Summary")
        status_counts_dash = df_filtered.groupby("_derived_status").size().reset_index(name="orders")
        status_counts_dash["_derived_status"] = status_counts_dash["_derived_status"].replace({
            "RTO": "RTO/Returned",
            "Returned": "RTO/Returned",
            "Other": "Other / Unknown"
        })
        desired_order_dash = ["Delivered", "Cancelled", "Refunded", "RTO/Returned", "Not Delivered", "Other / Unknown"]
        for s in desired_order_dash:
            if s not in status_counts_dash["_derived_status"].values:
                status_counts_dash = pd.concat([status_counts_dash, pd.DataFrame([{"_derived_status": s, "orders": 0}])], ignore_index=True)
        status_counts_dash["_order"] = status_counts_dash["_derived_status"].apply(lambda x: desired_order_dash.index(x) if x in desired_order_dash else len(desired_order_dash))
        status_counts_dash = status_counts_dash.sort_values("_order").drop(columns="_order").reset_index(drop=True)
        st.dataframe(disp(status_counts_dash), use_container_width=True, hide_index=True)

    st.markdown("---")  # line after the two rows

    # ---------- Highlights / Quick Insights ----------
    st.markdown("### Highlights / Quick Insights")
    insights = []

    if col_state and col_state in df_filtered.columns and col_amount and col_amount in df_filtered.columns:
        try:
            state_df = df_filtered.groupby(col_state).agg(
                orders=(col_order_id if (col_order_id and col_order_id in df_filtered.columns) else col_state, "nunique"),
                revenue=(col_amount, "sum")
            ).reset_index().sort_values("revenue", ascending=False).reset_index(drop=True)
            if not state_df.empty:
                top_state = state_df.iloc[0][col_state]
                insights.append(f"Top revenue by state: **{top_state}** (₹ {state_df.iloc[0]['revenue']:,.0f}).")
        except Exception:
            pass

    if "_payment_group" in df_filtered.columns and col_state and col_state in df_filtered.columns:
        try:
            cod_df = df_filtered[df_filtered["_payment_group"] == "COD"]
            if not cod_df.empty:
                cod_by_state = cod_df.groupby(col_state).size().reset_index(name="cod_orders").sort_values("cod_orders", ascending=False)
                top_cod_state = cod_by_state.iloc[0][col_state]
                top_cod_count = int(cod_by_state.iloc[0]["cod_orders"])
                total_cod = int(cod_df.shape[0])
                percent_in_top = (top_cod_count / total_cod * 100) if total_cod else 0
                insights.append(f"COD concentration: **{top_cod_state}** accounts for {top_cod_count:,} COD orders ({percent_in_top:.1f}% of COD).")
        except Exception:
            pass
    elif col_payment and col_state and col_state in df_filtered.columns and col_payment in df_filtered.columns:
        try:
            cod_mask = df_filtered[col_payment].astype(str).str.lower().fillna("").str.contains("cod|cash on delivery|cash")
            cod_df = df_filtered[cod_mask]
            if not cod_df.empty:
                cod_by_state = cod_df.groupby(col_state).size().reset_index(name="cod_orders").sort_values("cod_orders", ascending=False)
                top_cod_state = cod_by_state.iloc[0][col_state]
                top_cod_count = int(cod_by_state.iloc[0]["cod_orders"])
                total_cod = int(cod_df.shape[0])
                percent_in_top = (top_cod_count / total_cod * 100) if total_cod else 0
                insights.append(f"COD concentration (text match): **{top_cod_state}** has {top_cod_count:,} COD orders ({percent_in_top:.1f}% of COD).")
        except Exception:
            pass

    if not insights:
        st.info("No region/payment insights available with current columns. Add `State` and `Payment Method` to get regionally segmented COD/Prepaid insights.")
    else:
        for i in insights:
            st.markdown(f"- {i}")

    # Footer date range (full cleaned data)
    try:
        if col_date and col_date in df.columns:
            df[col_date] = pd.to_datetime(df[col_date], errors="coerce")
            if hasattr(df[col_date].dt, "tz") and df[col_date].dt.tz is not None:
                df[col_date] = df[col_date].dt.tz_convert(None)
            min_date_full = df[col_date].min()
            max_date_full = df[col_date].max()
            if pd.notna(min_date_full) and pd.notna(max_date_full):
                st.markdown("---")
                st.caption(
                    f"**Order Date Range (full cleaned data):** {min_date_full.date().isoformat()} → {max_date_full.date().isoformat()}"
                )
    except Exception:
        pass

# -------------------------------------------------
# Analysis tab (ALL your hover & label requirements)
# -------------------------------------------------
with tab_analysis:
    st.subheader("Analysis")

    # Tabs inside Analysis
    tab_topcust, tab_topprod, tab_monthly, tab_paymethods, tab_orderstatus, tab_region = st.tabs(
        ["Top Customers", "Top Products", "Monthly Trend", "Payment Methods", "Order Status", "Regional"]
    )

    # Make sure numeric columns are clean for all sub-tabs
    if col_amount and col_amount in df_filtered.columns:
        df_filtered[col_amount] = pd.to_numeric(
            df_filtered[col_amount].astype(str).str.replace(r"[^\d\.\-]", "", regex=True),
            errors="coerce",
        )

    if col_qty and col_qty in df_filtered.columns:
        df_filtered[col_qty] = pd.to_numeric(df_filtered[col_qty], errors="coerce")

    # --------------- Top Customers ---------------
    with tab_topcust:
        st.markdown("### Top Customers (by total spend)")
        if (col_email and col_email in df_filtered.columns) and (col_amount and col_amount in df_filtered.columns):
            top_n = st.slider("Top N customers", min_value=5, max_value=100, value=10, key="topcust_n")
            cust_df = (
                df_filtered.groupby(col_email)[col_amount]
                .sum()
                .reset_index()
                .rename(columns={col_email: "Customer", col_amount: "Total Spend"})
                .sort_values("Total Spend", ascending=False)
                .reset_index(drop=True)
            )
            st.dataframe(disp(cust_df.head(top_n)), use_container_width=True, hide_index=True)

            fig = px.bar(
                cust_df.head(top_n),
                x="Customer",
                y="Total Spend",
                title=f"Top {top_n} customers by spend",
                hover_data=["Total Spend"],
            )
            fig.update_layout(xaxis_title="", yaxis_title="Total Spend (₹)")
            # Hover: "CustomerName\nTotal Spend = 1234.56"
            fig.update_traces(
                hovertemplate="%{x}<br>Total Spend = %{y:,.2f}<extra></extra>"
            )
            st.plotly_chart(fig, use_container_width=True, key="topcust_bar")

            st.download_button(
                "Download top customers CSV",
                data=cust_df.head(top_n).to_csv(index=False).encode("utf-8"),
                file_name="top_customers.csv",
                mime="text/csv",
            )
        else:
            st.warning("Customer email or amount column not available in the cleaned data.")

    # --------------- Top Products ---------------
    with tab_topprod:
        st.markdown("### Top Products (by revenue)")
        if col_product and col_product in df_filtered.columns and col_amount and col_amount in df_filtered.columns:
            # Normalize product names similar to Dashboard
            def normalize_product_name(name):
                s = str(name).strip()
                s = re.sub(r"\s*-\s*\d+\s*$", "", s)
                s = re.sub(r"\s*/\s*[A-Za-z0-9\-\+]+$", "", s)
                s = re.sub(r"\s*-\s*[A-Za-z0-9]{1,4}\s*$", "", s)
                s = re.sub(r"\s{2,}", " ", s).strip()
                return s

            tmp = df_filtered[[col_product, col_amount]].copy()
            tmp[col_product] = tmp[col_product].astype(str).fillna("").str.strip()
            tmp["Base Product"] = tmp[col_product].apply(normalize_product_name)

            prod_agg = (
                tmp.groupby("Base Product", as_index=False)[col_amount]
                .sum()
                .rename(columns={col_amount: "Sales (Rs.)"})
                .sort_values("Sales (Rs.)", ascending=False)
                .reset_index(drop=True)
            )

            top_n_prod = st.slider("Top N products", min_value=5, max_value=50, value=10, key="topprod_n")
            st.dataframe(disp(prod_agg.head(top_n_prod)), use_container_width=True, hide_index=True)

            fig_p = px.bar(
                prod_agg.head(top_n_prod),
                x="Base Product",
                y="Sales (Rs.)",
                title=f"Top {top_n_prod} products by revenue",
                hover_data=["Sales (Rs.)"],
            )
            fig_p.update_layout(xaxis_title="", yaxis_title="Sales (₹)")
            # ✅ Hover: "Queen - Silk Smitha Tee - Black\nSales (Rs.)=24.6887k" (no "Base Product=")
            fig_p.update_traces(
                hovertemplate="%{x}<br>Sales (Rs.)=%{y:,.2f}<extra></extra>"
            )
            st.plotly_chart(fig_p, use_container_width=True, key="topprod_bar")

            st.download_button(
                "Download top products CSV",
                data=prod_agg.head(top_n_prod).to_csv(index=False).encode("utf-8"),
                file_name="top_products.csv",
                mime="text/csv",
            )
        else:
            st.warning("Product or amount column not available in the cleaned data.")

    # --------------- Monthly Trend ---------------
    with tab_monthly:
        st.markdown("### Monthly Trend (Orders & Revenue)")
        if col_date and col_date in df_filtered.columns and col_amount and col_amount in df_filtered.columns:
            try:
                df_filtered[col_date] = pd.to_datetime(df_filtered[col_date], errors="coerce")
                if hasattr(df_filtered[col_date].dt, "tz") and df_filtered[col_date].dt.tz is not None:
                    df_filtered[col_date] = df_filtered[col_date].dt.tz_convert(None)

                tmp = df_filtered[[col_date, col_amount]].dropna(subset=[col_date]).copy()
                tmp["Year-Month"] = tmp[col_date].dt.to_period("M").astype(str)

                if col_order_id and col_order_id in df_filtered.columns:
                    tmp_orders = df_filtered[[col_date, col_order_id]].dropna(subset=[col_date]).copy()
                    tmp_orders["Year-Month"] = tmp_orders[col_date].dt.to_period("M").astype(str)
                    monthly = (
                        tmp.groupby("Year-Month")[col_amount]
                        .sum()
                        .to_frame("Revenue")
                        .join(
                            tmp_orders.groupby("Year-Month")[col_order_id]
                            .nunique()
                            .to_frame("Orders"),
                            how="outer",
                        )
                        .reset_index()
                        .sort_values("Year-Month")
                    )
                else:
                    monthly = (
                        tmp.groupby("Year-Month")[col_amount]
                        .sum()
                        .to_frame("Revenue")
                        .reset_index()
                        .sort_values("Year-Month")
                    )
                    monthly["Orders"] = df_filtered.groupby(
                        df_filtered[col_date].dt.to_period("M")
                    ).size().values

                st.dataframe(disp(monthly), use_container_width=True, hide_index=True)

                # Revenue line chart
                fig_m = px.line(
                    monthly,
                    x="Year-Month",
                    y="Revenue",
                    markers=True,
                    title="Monthly Revenue Trend",
                    hover_data=["Revenue", "Orders"],
                )
                fig_m.update_xaxes(type="category", title="")
                fig_m.update_yaxes(title="Revenue (₹)")
                # ✅ Hover: "2025-02\nRevenue=4"
                fig_m.update_traces(
                    hovertemplate="%{x}<br>Revenue=%{y:,.2f}<extra></extra>"
                )
                st.plotly_chart(fig_m, use_container_width=True, key="monthly_rev")

                # Orders bar chart
                fig_o = px.bar(
                    monthly,
                    x="Year-Month",
                    y="Orders",
                    title="Monthly Orders",
                    hover_data=["Orders"],
                )
                fig_o.update_xaxes(type="category", title="")
                fig_o.update_yaxes(title="Orders")
                # ✅ Hover: "2025-02\nOrders=4"
                fig_o.update_traces(
                    hovertemplate="%{x}<br>Orders=%{y}<extra></extra>"
                )
                st.plotly_chart(fig_o, use_container_width=True, key="monthly_orders")

                st.download_button(
                    "Download monthly trend CSV",
                    data=monthly.to_csv(index=False).encode("utf-8"),
                    file_name="monthly_trend.csv",
                    mime="text/csv",
                )
            except Exception as e:
                st.warning(f"Could not compute monthly trend: {e}")
        else:
            st.warning("Order Date or Amount column not available in the cleaned data.")

    # --------------- Payment Methods ---------------
    with tab_paymethods:
        st.markdown("### Payment Methods summary")

        # Prefer raw payment column, else use grouped _payment_group
        if col_payment and col_payment in df_filtered.columns:
            df_pay = (
                df_filtered.groupby(col_payment)
                .agg(
                    Orders=(
                        "Order Number" if "Order Number" in df_filtered.columns else col_payment,
                        "count",
                    ),
                    Revenue=(
                        (col_amount, "sum")
                        if (col_amount and col_amount in df_filtered.columns)
                        else (col_payment, "count")
                    ),
                )
                .reset_index()
                .sort_values("Orders", ascending=False)
                .reset_index(drop=True)
            )
            st.dataframe(disp(df_pay), use_container_width=True, hide_index=True)

            fig_pay = px.bar(
                df_pay,
                x=col_payment,
                y="Orders",
                title="Orders by Payment Method",
                hover_data=["Orders"],
            )
            fig_pay.update_xaxes(title="")
            fig_pay.update_yaxes(title="Orders")
            # ✅ Hover: "PhonePe PG = 85 Orders"
            fig_pay.update_traces(
                hovertemplate="%{x} = %{y} Orders<extra></extra>"
            )
            st.plotly_chart(fig_pay, use_container_width=True, key="paymethods_bar")

        elif "_payment_group" in df_filtered.columns:
            df_pay = (
                df_filtered.groupby("_payment_group")
                .agg(
                    Orders=("_payment_group", "count"),
                    Revenue=(
                        (col_amount, "sum")
                        if (col_amount and col_amount in df_filtered.columns)
                        else ("_payment_group", "count")
                    ),
                )
                .reset_index()
                .sort_values("Orders", ascending=False)
            )
            st.dataframe(disp(df_pay), use_container_width=True, hide_index=True)

            fig_pay = px.bar(
                df_pay,
                x="_payment_group",
                y="Orders",
                title="Orders by Payment Group (COD / Prepaid / Other)",
                hover_data=["Orders"],
            )
            fig_pay.update_xaxes(title="")
            fig_pay.update_yaxes(title="Orders")
            fig_pay.update_traces(
                hovertemplate="%{x} = %{y} Orders<extra></extra>"
            )
            st.plotly_chart(fig_pay, use_container_width=True, key="paygroup_bar")
        else:
            st.info("No payment method or payment group column available for analysis.")

    # --------------- Order Status ---------------
    with tab_orderstatus:
        st.markdown("### Order Status breakdown")

        if "_derived_status" in df_filtered.columns:
            df_status = (
                df_filtered.groupby("_derived_status")
                .agg(
                    Orders=("_derived_status", "count"),
                    Revenue=(
                        (col_amount, "sum")
                        if (col_amount and col_amount in df_filtered.columns)
                        else ("_derived_status", "count")
                    ),
                )
                .reset_index()
            )
            df_status["_derived_status"] = df_status["_derived_status"].replace(
                {
                    "RTO": "RTO/Returned",
                    "Returned": "RTO/Returned",
                    "Other": "Other / Unknown",
                }
            )
            st.dataframe(disp(df_status), use_container_width=True, hide_index=True)

            # Use custom_data to include Revenue in hover
            fig_status = px.bar(
                df_status,
                x="_derived_status",
                y="Orders",
                title="Orders by derived status",
                hover_data=["Orders", "Revenue"],
                custom_data=["Revenue"],
            )
            fig_status.update_xaxes(title="")
            fig_status.update_yaxes(title="Orders")
            # ✅ Hover: "Cancelled Orders=7\nRevenue=4927.1"
            fig_status.update_traces(
                hovertemplate="%{x} Orders=%{y}<br>Revenue=%{customdata[0]:,.2f}<extra></extra>"
            )
            st.plotly_chart(fig_status, use_container_width=True, key="status_bar")

            st.download_button(
                "Download order status summary CSV",
                data=df_status.to_csv(index=False).encode("utf-8"),
                file_name="order_status_summary.csv",
                mime="text/csv",
            )
        else:
            st.info("Derived order status column not found. It should be '_derived_status' in the cleaned data.")

    # --------------- Regional ---------------
    with tab_region:
        st.markdown("### Regional performance (by state)")

        if col_state and col_state in df_filtered.columns:
            # Map short codes (TN) to full names (Tamil Nadu) for display
            state_map = {
                "TN": "Tamil Nadu",
                "KA": "Karnataka",
                "MH": "Maharashtra",
                "DL": "Delhi",
                "GJ": "Gujarat",
                "WB": "West Bengal",
                "UP": "Uttar Pradesh",
                "RJ": "Rajasthan",
                "KL": "Kerala",
                "AP": "Andhra Pradesh",
                "TS": "Telangana",
                "PB": "Punjab",
                "HR": "Haryana",
                "MP": "Madhya Pradesh",
                "BR": "Bihar",
                # add any others you need here
            }

            agg_dict = {}
            if col_amount and col_amount in df_filtered.columns:
                agg_dict["Revenue"] = (col_amount, "sum")
            if col_order_id and col_order_id in df_filtered.columns:
                agg_dict["Orders"] = (col_order_id, "nunique")
            else:
                agg_dict["Orders"] = (col_state, "count")

            state_df = df_filtered.groupby(col_state).agg(**agg_dict).reset_index()

            # Create display name column (no TN, use Tamil Nadu)
            state_df["State Name"] = (
                state_df[col_state].astype(str).map(state_map).fillna(state_df[col_state].astype(str))
            )

            # For table: show full state name, keep revenue as-is
            display_cols = ["State Name"]
            if "Revenue" in state_df.columns:
                display_cols.append("Revenue")
            if "Orders" in state_df.columns:
                display_cols.append("Orders")

            st.dataframe(
                disp(state_df[display_cols].sort_values("Revenue" if "Revenue" in state_df.columns else "Orders",
                                                        ascending=False)),
                use_container_width=True,
                hide_index=True,
            )

            # For chart: use full name on x-axis
            if "Revenue" in state_df.columns:
                # Pre-compute k-value for hover only
                state_df["Revenue_k"] = state_df["Revenue"] / 1000.0

                fig_state = px.bar(
                    state_df.sort_values("Revenue", ascending=False),
                    x="State Name",
                    y="Revenue",
                    title="Revenue by State",
                    hover_data=["Revenue", "Orders"],
                    custom_data=["Revenue_k", "Orders"],
                )
                fig_state.update_xaxes(title="")
                fig_state.update_yaxes(title="Revenue (₹)")
                # ✅ Hover: "Tamil Nadu Revenue =58.92k Orders=82"
                fig_state.update_traces(
                    hovertemplate="%{x} Revenue =%{customdata[0]:,.2f}k Orders=%{customdata[1]}<extra></extra>"
                )
                st.plotly_chart(fig_state, use_container_width=True, key="state_rev")
            else:
                fig_state = px.bar(
                    state_df.sort_values("Orders", ascending=False),
                    x="State Name",
                    y="Orders",
                    title="Orders by State",
                    hover_data=["Orders"],
                )
                fig_state.update_xaxes(title="")
                fig_state.update_yaxes(title="Orders")
                fig_state.update_traces(
                    hovertemplate="%{x}<br>Orders=%{y}<extra></extra>"
                )
                st.plotly_chart(fig_state, use_container_width=True, key="state_orders")

            # Optional: COD vs Prepaid share by state (if payment group available)
            if "_payment_group" in df_filtered.columns:
                st.markdown("#### COD vs Prepaid share by state")
                cod_df = (
                    df_filtered[df_filtered["_payment_group"] == "COD"]
                    .groupby(col_state)
                    .size()
                    .to_frame("COD Orders")
                )
                prepaid_df = (
                    df_filtered[df_filtered["_payment_group"] == "Prepaid"]
                    .groupby(col_state)
                    .size()
                    .to_frame("Prepaid Orders")
                )
                mix = cod_df.join(prepaid_df, how="outer").fillna(0).reset_index()
                # Use full state names in this table as well
                mix["State Name"] = (
                    mix[col_state].astype(str).map(state_map).fillna(mix[col_state].astype(str))
                )
                if not mix.empty:
                    mix["Total"] = mix["COD Orders"] + mix["Prepaid Orders"]
                    mix["COD %"] = (mix["COD Orders"] / mix["Total"] * 100).round(1)
                    mix["Prepaid %"] = (mix["Prepaid Orders"] / mix["Total"] * 100).round(1)
                    cols_mix = ["State Name", "COD Orders", "Prepaid Orders", "Total", "COD %", "Prepaid %"]
                    st.dataframe(disp(mix[cols_mix]), use_container_width=True, hide_index=True)
                else:
                    st.info("No COD / Prepaid breakdown available by state.")
        else:
            st.info("No state / region column available for regional analysis.")

# -------------------------------------------------
# Cleaned Data tab
# -------------------------------------------------
with tab_cleaned:
    st.subheader("Cleaned Data")

    page_size = st.number_input(
        "Rows per page", min_value=10, max_value=500, value=25, step=5, key="cd_page_size"
    )
    total_rows = len(df_filtered)
    total_pages = (total_rows // page_size) + int(total_rows % page_size > 0)
    page = st.number_input(
        "Page", min_value=1, max_value=max(1, total_pages), value=1, step=1, key="cd_page"
    )
    start_idx = (page - 1) * page_size
    end_idx = start_idx + page_size
    df_page = df_filtered.iloc[start_idx:end_idx].reset_index(drop=True)

    st.write(f"Showing rows {start_idx + 1} — {min(end_idx, total_rows)} of {total_rows}")
    st.dataframe(df_page, use_container_width=True, hide_index=True)

    csv_bytes = df_filtered.to_csv(index=False).encode("utf-8")
    st.download_button(
        "Download filtered CSV",
        data=csv_bytes,
        file_name="Filmyie_Cleaned_filtered.csv",
        mime="text/csv",
    )

# -------------------------------------------------
# Footer
# -------------------------------------------------
st.markdown("---")
st.caption(
    "Cleaned data viewer + Analysis . If any analysis item is unavailable, confirm the corresponding column exists in the cleaned file."
)
