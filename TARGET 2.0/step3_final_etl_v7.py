import pandas as pd
import os
import re
import hashlib
import calendar
from datetime import datetime, timedelta

# ---------------------------------------------------------
# 🔧 SETTINGS
# ---------------------------------------------------------
INPUT_RAW_FILE   = "Target_Reviews_Filtered_V12.csv"
MASTER_DIM_FILE  = "DB_Dim_Products_V7.csv"
MASTER_FACT_FILE = "DB_Fact_Reviews_V7.csv"
# ---------------------------------------------------------


def normalize_dpci(value):
    try:
        s = str(value).strip()
        # Fix scientific notation
        if 'E' in s.upper() or ('.' in s and 'E' in s.upper()):
            s = str(int(float(s)))
        digits = re.sub(r"\D", "", s)
        return digits.zfill(9) if digits else ""
    except:
        return ""


def parse_instore_date(date_str):
    text = str(date_str).strip()
    if text in ["", "N/A", "nan", "None"]:
        return None
    patterns = [
        "%Y-%m-%d %H:%M:%S", "%Y-%m-%d",
        "%m/%d/%Y %H:%M",    "%m/%d/%Y",
        "%d-%m-%Y",          "%d %b, %Y",
        "%b %d, %Y",         "%B %d, %Y",
    ]
    for p in patterns:
        try:
            return datetime.strptime(text.split(" ")[0] if "%H" not in p else text, p)
        except:
            continue
    try:
        parsed = pd.to_datetime(text, errors="coerce")
        if not pd.isna(parsed):
            return parsed.to_pydatetime()
    except:
        pass
    return None


def parse_review_date(date_str):
    """
    Handles all date formats found in your CSV:
    '20 May, 2026', 'May 20, 2026', 'Unknown', '2 days ago', etc.
    """
    text = str(date_str).strip()
    if text.lower() in ["", "n/a", "unknown", "nan", "none", "no reviews"]:
        return None

    today = datetime.now()

    # Handle "X days ago"
    if "ago" in text.lower():
        m = re.search(r"(\d+)\s+day", text)
        if m:
            return today - timedelta(days=int(m.group(1)))
        if "hour" in text or "minute" in text:
            return today
        return today

    # All date format patterns
    patterns = [
        "%d %b, %Y",   # 20 May, 2026  ← your actual format
        "%b %d, %Y",   # May 20, 2026
        "%B %d, %Y",   # May 20, 2026 (full month)
        "%d %B, %Y",   # 20 May, 2026 (full month)
        "%Y-%m-%d",    # 2026-05-20
        "%m/%d/%Y",    # 05/20/2026
        "%d-%m-%Y",    # 20-05-2026
    ]
    for p in patterns:
        try:
            return datetime.strptime(text, p)
        except:
            continue

    # Last resort
    try:
        parsed = pd.to_datetime(text, errors="coerce")
        if not pd.isna(parsed):
            return parsed.to_pydatetime()
    except:
        pass

    return None


def get_3month_window(store_date_obj):
    start = store_date_obj + timedelta(days=1)
    month = store_date_obj.month - 1 + 3
    year  = store_date_obj.year + month // 12
    month = month % 12 + 1
    day   = min(store_date_obj.day, calendar.monthrange(year, month)[1])
    end   = datetime(year, month, day)
    return start, end


def build_review_hash(review_text, review_date, pid, dpci):
    token = f"{str(review_text).strip()}|{str(review_date).strip()}|{str(pid).strip()}|{dpci}"
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def parse_recommendation_text(rec_text):
    text = str(rec_text).lower().strip()
    if "would not recommend" in text or "thumbs down" in text:
        return "Not Recommended"
    if "would recommend" in text or "thumbs up" in text:
        return "Recommended"
    return "Not Answered"


def run_final_etl_v7():
    print("--- 🏭 Step 3 Final ETL (3-Month Window Applied) ---")

    if not os.path.exists(INPUT_RAW_FILE):
        print(f"❌ ERROR: '{INPUT_RAW_FILE}' not found.")
        return

    df_raw = pd.read_csv(INPUT_RAW_FILE, dtype=str)
    print(f"✅ Loaded {len(df_raw)} rows from {INPUT_RAW_FILE}")

    product_dim_list = []
    review_fact_list = []
    current_timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    seen_review_hashes = set()

    # Debug counters
    total_reviews       = 0
    skipped_no_reviews  = 0
    skipped_no_date     = 0
    skipped_window      = 0
    skipped_wrong_url   = 0
    kept_reviews        = 0

    for _, row in df_raw.iterrows():
        dpci          = normalize_dpci(row.get('DPCI', ''))
        pid           = str(row.get('PID', 'N/A')).strip()
        prod_name     = str(row.get('Product Name', 'N/A'))
        category_code = str(row.get('Category', 'Unknown'))
        product_url   = str(row.get('Product URL', 'N/A'))
        in_store_date = str(row.get('In_Store_Date', 'N/A'))

        store_date_obj = parse_instore_date(in_store_date)

        review_window_start_obj = None
        review_window_end_obj   = None
        if store_date_obj:
            review_window_start_obj, review_window_end_obj = get_3month_window(store_date_obj)

        review_window_start = review_window_start_obj.strftime("%Y-%m-%d") if review_window_start_obj else "N/A"
        review_window_end   = review_window_end_obj.strftime("%Y-%m-%d")   if review_window_end_obj   else "N/A"

        # ── PRODUCT DIM TABLE ─────────────────────────────────────────────
        product_dim_list.append({
            "DPCI":                dpci,
            "PID":                 pid,
            "Product_Name":        prod_name,
            "Category":            category_code,
            "Price":               str(row.get('Price', 'N/A')),
            "Material":            str(row.get('Material', 'N/A')),
            "In_Store_Date":       in_store_date,
            "Review_Window_Start": review_window_start,
            "Review_Window_End":   review_window_end,
            "Product_URL":         product_url,
            "Last_Updated":        current_timestamp
        })

        # ── SKIP WRONG URLs (supplement products) ─────────────────────────
        if "codeage" in product_url.lower() or "akkermansia" in product_url.lower():
            skipped_wrong_url += 1
            print(f"   ⚠️ Skipping wrong URL product: {dpci} | {prod_name[:40]}")
            continue

        # ── PARSE REVIEWS ─────────────────────────────────────────────────
        reviews_raw = str(row.get('Reviews', ''))
        ratings_raw = str(row.get('Review_Ratings', ''))
        recs_raw    = str(row.get('Review_Recommendations', ''))
        dates_raw   = str(row.get('Review_Dates', ''))

        if reviews_raw.strip().lower() in ["no reviews", "", "nan"]:
            skipped_no_reviews += 1
            continue

        reviews_list = reviews_raw.split(" || ")
        ratings_list = ratings_raw.split(" || ")
        recs_list    = recs_raw.split(" || ")
        dates_list   = dates_raw.split(" || ")

        for idx, text in enumerate(reviews_list):
            text = text.strip()
            if not text or text.lower() in ["no reviews", ""]:
                continue

            total_reviews += 1

            date_str       = dates_list[idx].strip() if idx < len(dates_list) else "Unknown"
            rating_str     = ratings_list[idx].strip() if idx < len(ratings_list) else "N/A"
            rec_str        = recs_list[idx].strip() if idx < len(recs_list) else "Not Answered"

            review_date_obj = parse_review_date(date_str)

            # ── If date is Unknown, still keep the review ─────────────────
            review_date_str = review_date_obj.strftime("%Y-%m-%d") if review_date_obj else "Unknown"

            # ── 3-Month window filter (only apply if date is known) ────────
            if review_date_obj and review_window_start_obj and review_window_end_obj:
                if not (review_window_start_obj <= review_date_obj <= review_window_end_obj):
                    skipped_window += 1
                    continue

            # ── Dedup ─────────────────────────────────────────────────────
            review_hash = build_review_hash(text, review_date_str, pid, dpci)
            if review_hash in seen_review_hashes:
                continue
            seen_review_hashes.add(review_hash)

            # ── Parse rating ──────────────────────────────────────────────
            rating_num = None
            m = re.search(r"(\d)", rating_str)
            if m:
                rating_num = int(m.group(1))

            kept_reviews += 1
            review_fact_list.append({
                "DPCI":                   dpci,
                "PID":                    pid,
                "Category":               category_code,
                "Product_Name":           prod_name,
                "In_Store_Date":          in_store_date,
                "Review_Window_Start":    review_window_start,
                "Review_Window_End":      review_window_end,
                "Review_Text":            text,
                "Review_Date":            review_date_str,
                "Review_Rating":          rating_str,
                "Review_Rating_Num":      rating_num,
                "Review_Recommendation":  parse_recommendation_text(rec_str),
                "Product_URL":            product_url,
            })

    # ── SAVE ──────────────────────────────────────────────────────────────
    df_dim  = pd.DataFrame(product_dim_list).drop_duplicates(subset=['DPCI', 'PID'])
    df_fact = pd.DataFrame(review_fact_list)

    df_dim.to_csv(MASTER_DIM_FILE,  index=False)
    df_fact.to_csv(MASTER_FACT_FILE, index=False)

    # ── DEBUG SUMMARY ─────────────────────────────────────────────────────
    print(f"\n📊 SUMMARY:")
    print(f"   Total products processed : {len(df_raw)}")
    print(f"   Skipped (wrong URL)      : {skipped_wrong_url}")
    print(f"   Skipped (no reviews)     : {skipped_no_reviews}")
    print(f"   Total reviews found      : {total_reviews}")
    print(f"   Skipped (outside window) : {skipped_window}")
    print(f"   Skipped (unknown date)   : {skipped_no_date}")
    print(f"   ✅ Reviews kept          : {kept_reviews}")
    print(f"\n   📁 {MASTER_DIM_FILE}  → {len(df_dim)} products")
    print(f"   📁 {MASTER_FACT_FILE} → {len(df_fact)} reviews")
    print("\n🎉 DONE!")


if __name__ == "__main__":
    run_final_etl_v7()