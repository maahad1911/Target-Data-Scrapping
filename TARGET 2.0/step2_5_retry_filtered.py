import time
import pandas as pd
import random
import os
import re
import hashlib
import gc
from datetime import datetime, timedelta
import calendar
import undetected_chromedriver as uc
from selenium.webdriver.common.by import By

# ---------------------------------------------------------
# 🔧 SETTINGS
# ---------------------------------------------------------
FILE_NAME = "Target_Reviews_Filtered_V12.csv"
# ---------------------------------------------------------


def parse_instore_date(date_str):
    text = str(date_str).strip()
    if text in ["", "N/A", "nan", "None"]:
        return None

    patterns = ["%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%m/%d/%Y", "%d-%m-%Y"]
    for pattern in patterns:
        try:
            return datetime.strptime(text, pattern)
        except Exception:
            continue

    try:
        return pd.to_datetime(text, errors="coerce").to_pydatetime()
    except Exception:
        return None


def get_review_window(store_date_obj):
    year  = store_date_obj.year
    month = store_date_obj.month

    if month == 12:
        next_year, next_month = year + 1, 1
    else:
        next_year, next_month = year, month + 1

    next_first = datetime(next_year, next_month, 1)
    next_last = calendar.monthrange(next_year, next_month)[1]
    window_start = next_first
    window_end   = datetime(next_year, next_month, next_last, 23, 59, 59)

    return window_start, window_end


def normalize_dpci(value):
    digits = re.sub(r"\D", "", "" if pd.isna(value) else str(value))
    return digits.zfill(9) if digits else ""


def build_review_hash(review_text, review_date, pid, dpci):
    token = f"{str(review_text).strip()}|{str(review_date).strip()}|{str(pid).strip()}|{normalize_dpci(dpci)}"
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def parse_target_date(date_str):
    try:
        date_str = str(date_str).strip()
        today = datetime.now()

        if "ago" in date_str.lower():
            if any(w in date_str for w in ("hour", "minute", "second")):
                return today
            match = re.search(r"(\d+)\s+day", date_str)
            if match:
                return today - timedelta(days=int(match.group(1)))
            return today

        return datetime.strptime(date_str, "%b %d, %Y")

    except Exception:
        return None


def extract_review_date(card_wrapper):
    try:
        for t in card_wrapper.find_elements(By.TAG_NAME, "time"):
            dt_attr = (t.get_attribute("datetime") or "").strip()
            txt = (t.text or "").strip()

            if dt_attr:
                parsed = pd.to_datetime(dt_attr.replace("Z", ""), errors="coerce")
                if pd.notna(parsed):
                    obj = parsed.to_pydatetime()
                    return obj.strftime("%Y-%m-%d"), obj

            if txt:
                parsed = parse_target_date(txt)
                if parsed:
                    return parsed.strftime("%Y-%m-%d"), parsed
    except Exception:
        pass

    candidates = []
    try:
        for el in card_wrapper.find_elements(By.CSS_SELECTOR, ".h-text-md, .h-text-sm, span, div"):
            txt = (el.text or "").strip()
            if txt and txt not in candidates:
                candidates.append(txt)
    except Exception:
        pass

    try:
        wrapper_text = card_wrapper.text.replace("\n", " ")
        patterns = [
            r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)\.?\s+\d{1,2},\s+\d{4}\b",
            r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}\b",
            r"\b\d+\s+(?:day|days|hour|hours|minute|minutes|second|seconds)\s+ago\b",
        ]
        for pattern in patterns:
            match = re.search(pattern, wrapper_text, flags=re.IGNORECASE)
            if match:
                candidates.append(match.group(0))
    except Exception:
        pass

    for txt in candidates:
        low = txt.lower()
        if "verified" in low or "purchaser" in low:
            continue
        parsed = parse_target_date(txt)
        if parsed:
            return parsed.strftime("%Y-%m-%d"), parsed

    return "N/A", None


def extract_review_rating(card_wrapper):
    patterns = [
        r"([1-5](?:\.\d)?)\s*out of\s*5\s*stars",
        r"Rated\s*([1-5](?:\.\d)?)\s*out of\s*5",
    ]

    try:
        candidates = []
        for el in card_wrapper.find_elements(By.CSS_SELECTOR, "[aria-label], [title]"):
            aria = (el.get_attribute("aria-label") or "").strip()
            title = (el.get_attribute("title") or "").strip()
            if aria:
                candidates.append(aria)
            if title:
                candidates.append(title)

        candidates.append(card_wrapper.text)

        for txt in candidates:
            for pattern in patterns:
                match = re.search(pattern, str(txt), flags=re.IGNORECASE)
                if match:
                    return str(int(round(float(match.group(1)))))
    except Exception:
        pass

    return "N/A"


def extract_recommendation(card_wrapper):
    try:
        txt = card_wrapper.text.lower()
        if "would not recommend" in txt:
            return "Would Not Recommend"
        if "would recommend" in txt:
            return "Would Recommend"
    except Exception:
        pass
    return "Not Answered"


def step2_5_retry_filtered():
    print("--- 🛠️ Step 2.5: Re-Check 'No Reviews' (With Date Window Filter) ---")

    if not os.path.exists(FILE_NAME):
        print(f"❌ ERROR: '{FILE_NAME}' not found. Run Step 2 first.")
        return

    df = pd.read_csv(FILE_NAME, dtype=str)

    required_cols = [
        "Reviews", "Review_Dates", "Review_Ratings", "Review_Recommendations",
        "Review_Window_Start", "Review_Window_End", "In_Store_Date", "Product URL",
        "Skip_Missing_Date", "Skip_Out_Of_Window", "Skip_Parsing_Error", "Skip_Duplicate_Review",
        "Total_Review_Cards", "Valid_Review_Count",
    ]
    for col in required_cols:
        if col not in df.columns:
            df[col] = ""

    missing_mask = (
        (df['Reviews'] == "No Reviews") |
        (df['Reviews'].isna()) |
        (df['Reviews'] == "") |
        (df['Review_Dates'].isna()) |
        (df['Review_Dates'].fillna("").str.contains("N/A|Unknown", case=False, regex=True))
    )

    recovered_count = 0

    def has_valid_review_payload(row):
        reviews = str(row.get("Reviews", "")).strip()
        return reviews not in ["", "No Reviews", "N/A", "nan", "None", "Sorry for the wait"]

    url_to_source_idx = {}
    for source_idx, source_row in df.iterrows():
        source_url = str(source_row.get("Product URL", "")).strip()
        if source_url.startswith("http") and has_valid_review_payload(source_row):
            url_to_source_idx.setdefault(source_url, source_idx)

    duplicate_fill_cols = [
        "Product Name",
        "Price",
        "Material",
        "Reviews",
        "Review_Ratings",
        "Review_Recommendations",
        "Review_Dates",
        "Review_Window_Start",
        "Review_Window_End",
        "Skip_Missing_Date",
        "Skip_Out_Of_Window",
        "Skip_Parsing_Error",
        "Skip_Duplicate_Review",
        "Total_Review_Cards",
        "Valid_Review_Count",
    ]

    for idx, row in df[missing_mask].iterrows():
        source_idx = url_to_source_idx.get(str(row.get("Product URL", "")).strip())
        if source_idx is None:
            continue

        source_row = df.loc[source_idx]
        for col in duplicate_fill_cols:
            df.at[idx, col] = source_row.get(col, df.at[idx, col])
        recovered_count += 1

    if recovered_count:
        try:
            df.to_csv(FILE_NAME, index=False)
        except PermissionError:
            print("⚠️ File is open. Duplicate-row recovery will be saved on exit.")

    missing_mask = (
        (df['Reviews'] == "No Reviews") |
        (df['Reviews'].isna()) |
        (df['Reviews'] == "") |
        (df['Review_Dates'].isna()) |
        (df['Review_Dates'].fillna("").str.contains("N/A|Unknown", case=False, regex=True))
    )
    retry_indices = df[missing_mask].index.tolist()

    if len(retry_indices) == 0:
        print("🎉 Great news! Zero rows marked as 'No Reviews'.")
        return

    print(f"🔄 Found {len(retry_indices)} products with No Reviews. Retrying them...")

    # DRIVER BLOCK (UNCHANGED)
    try:
        options = uc.ChromeOptions()
        options.add_argument("--start-maximized")
        options.add_argument("--disable-blink-features=AutomationControlled")

        driver = uc.Chrome(
            options=options,
            version_main=146,
            use_subprocess=True
        )

    except Exception as e:
        print("❌ Driver failed to start:", e)
        print("👉 DELETE this folder and retry:")
        print("C:\\Users\\M Mahad\\AppData\\Roaming\\undetected_chromedriver")
        return

    retry_indices = df[missing_mask].index.tolist()

    for i, idx in enumerate(retry_indices):
        row  = df.loc[idx]
        url  = row['Product URL']
        dpci = row['DPCI']
        pid  = row['PID']

        store_date_str = str(row.get('In_Store_Date', 'N/A'))
        store_date_obj = None
        window_start   = None
        window_end     = None

        try:
            if store_date_str not in ["N/A", "nan", ""]:
                store_date_obj = parse_instore_date(store_date_str)
                window_start, window_end = get_review_window(store_date_obj)
        except Exception:
            pass

        print(f"\n[{i + 1}/{len(retry_indices)}] Re-checking: {dpci} (PID: {pid})")
        if window_start and window_end:
            print(f"   📅 Review window: {window_start.date()} → {window_end.date()}")

        if "http" not in str(url):
            print("   ⚠️ Invalid URL, skipping.")
            continue

        try:
            driver.get(url)
            time.sleep(random.uniform(5, 7))

            # -------- MATERIAL --------
            material_val = str(row.get('Material', 'N/A'))
            if material_val in ["N/A", "nan", ""]:
                try:
                    driver.execute_script("window.scrollBy(0, 400);")
                    specs_container = driver.find_element(
                        By.CSS_SELECTOR,
                        "[data-test='@web/site-top-of-funnel/ProductDetailCollapsible-Specifications']"
                    )
                    specs_btn = specs_container.find_element(By.TAG_NAME, "button")
                    driver.execute_script("arguments[0].click();", specs_btn)
                    time.sleep(1.5)

                    page_text = specs_container.text
                    match = re.search(r"(Material|Fabric)\s*:?\s*([^\n]+)", page_text, re.IGNORECASE)
                    if match:
                        material_val = match.group(2).strip()
                except Exception:
                    pass

            # -------- REVIEWS LOAD --------
            print("   👀 Expanding reviews...")
            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(2)
            driver.execute_script("window.scrollBy(0, -600);")

            while True:
                try:
                    load_more_divs = driver.find_elements(By.CSS_SELECTOR, "[data-test='load-more-btn']")
                    if load_more_divs:
                        target_el = load_more_divs[0]
                        try:
                            btn = target_el.find_element(By.TAG_NAME, "button")
                            driver.execute_script("arguments[0].click();", btn)
                        except Exception:
                            driver.execute_script("arguments[0].click();", target_el)
                        time.sleep(3)
                    else:
                        break
                except Exception:
                    break

            # -------- EXTRACTION --------
            temp_reviews = []
            skipped_no_date = 0
            skipped_out_of_window = 0
            skipped_parsing_error = 0
            skipped_duplicate_review = 0

            review_text_elements = driver.find_elements(
                By.CSS_SELECTOR, "[data-test='review-card--text']"
            )

            existing_reviews = []
            existing_raw_reviews = str(row.get('Reviews', ''))
            existing_raw_dates = str(row.get('Review_Dates', ''))
            existing_raw_ratings = str(row.get('Review_Ratings', ''))
            existing_raw_recs = str(row.get('Review_Recommendations', ''))

            if existing_raw_reviews not in ["", "No Reviews", "N/A", "nan", "None"]:
                reviews_list = [x.strip() for x in existing_raw_reviews.split(" || ")]
                dates_list = [x.strip() for x in existing_raw_dates.split(" || ")]
                ratings_list = [x.strip() for x in existing_raw_ratings.split(" || ")]
                recs_list = [x.strip() for x in existing_raw_recs.split(" || ")]

                for j, review_text in enumerate(reviews_list):
                    if not review_text:
                        continue
                    date_text = dates_list[j] if j < len(dates_list) else ""
                    parsed_dt = parse_target_date(date_text)
                    if not parsed_dt:
                        continue
                    if window_start and window_end and not (window_start <= parsed_dt <= window_end):
                        continue
                    existing_reviews.append({
                        "text": review_text,
                        "date": parsed_dt.strftime("%Y-%m-%d"),
                        "rating": ratings_list[j] if j < len(ratings_list) and ratings_list[j] else "N/A",
                        "recommendation": recs_list[j] if j < len(recs_list) and recs_list[j] else "Not Answered",
                    })

            seen_hashes = {
                build_review_hash(r["text"], r["date"], pid, dpci)
                for r in existing_reviews
            }

            for el in review_text_elements:
                try:
                    text_val = el.text.strip().replace('"', "'").replace("\n", " ")
                    if len(text_val) < 2:
                        skipped_parsing_error += 1
                        continue

                    # ✅ FIXED WRAPPER
                    try:
                        card_wrapper = el.find_element(
                            By.XPATH,
                            "./ancestor::div[descendant::*[contains(@data-test,'review-card--ratings')]][1]"
                        )
                    except:
                        try:
                            card_wrapper = el.find_element(By.XPATH, "./ancestor::div[3]")
                        except:
                            continue

                    date_val = None
                    date_obj = None

                    date_val, date_obj = extract_review_date(card_wrapper)

                    if date_obj is None:
                        skipped_no_date += 1
                        continue

                    if not window_start or not window_end:
                        skipped_parsing_error += 1
                        continue

                    if not (window_start <= date_obj <= window_end):
                        skipped_out_of_window += 1
                        continue

                    review_hash = build_review_hash(text_val, date_val, pid, dpci)
                    if review_hash in seen_hashes:
                        skipped_duplicate_review += 1
                        continue
                    seen_hashes.add(review_hash)

                    rating_val = extract_review_rating(card_wrapper)
                    recommendation_val = extract_recommendation(card_wrapper)

                    temp_reviews.append({
                        "text": text_val,
                        "date": date_val,
                        "rating": rating_val,
                        "recommendation": recommendation_val,
                    })

                except:
                    skipped_parsing_error += 1

            # ✅ DEBUG PRINT
            print(
                f"      Found: {len(review_text_elements)} | No date: {skipped_no_date} | "
                f"Out: {skipped_out_of_window} | Parse: {skipped_parsing_error} | Dup: {skipped_duplicate_review}"
            )

            # -------- SAVE --------
            final_reviews = existing_reviews + temp_reviews
            if final_reviews:
                print(f"   ✅ SUCCESS! Found {len(temp_reviews)} new reviews, final kept {len(final_reviews)}")
                recovered_count += 1

                df.at[idx, 'Reviews'] = " || ".join([r['text'] for r in final_reviews])
                df.at[idx, 'Review_Dates'] = " || ".join([r['date'] for r in final_reviews])
                df.at[idx, 'Review_Ratings'] = " || ".join([r['rating'] for r in final_reviews])
                df.at[idx, 'Review_Recommendations'] = " || ".join([r['recommendation'] for r in final_reviews])

                if window_start and window_end:
                    df.at[idx, 'Review_Window_Start'] = window_start.strftime("%Y-%m-%d")
                    df.at[idx, 'Review_Window_End'] = window_end.strftime("%Y-%m-%d")

                df.at[idx, 'Total_Review_Cards'] = str(len(review_text_elements))
                df.at[idx, 'Valid_Review_Count'] = str(len(final_reviews))
                df.at[idx, 'Skip_Missing_Date'] = str(skipped_no_date)
                df.at[idx, 'Skip_Out_Of_Window'] = str(skipped_out_of_window)
                df.at[idx, 'Skip_Parsing_Error'] = str(skipped_parsing_error)
                df.at[idx, 'Skip_Duplicate_Review'] = str(skipped_duplicate_review)
            else:
                print("   ⚠️ Still no valid reviews")

            if i % 5 == 0:
                try:
                    df.to_csv(FILE_NAME, index=False)
                except PermissionError:
                    print("⚠️ File is open. Close CSV to allow saving.")

        except Exception as e:
            print(f"   ❌ Error: {e}")

    # FINAL SAVE
    try:
        df.to_csv(FILE_NAME, index=False)
    except PermissionError:
        print("⚠️ File is open. Final save skipped.")

    print("\n🎉 STEP 2.5 COMPLETE!")
    print(f"Recovered: {recovered_count}")

    try:
        driver.quit()
    except:
        pass
    try:
        driver.quit = lambda *args, **kwargs: None
        del driver
        gc.collect()
    except:
        pass


if __name__ == "__main__":
    step2_5_retry_filtered()