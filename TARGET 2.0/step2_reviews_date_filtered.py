import time
import pandas as pd
import os
import re
from datetime import datetime, timedelta
import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# ---------------------------------------------------------
# 🔧 SETTINGS
# ---------------------------------------------------------
INPUT_FILE  = "Target_Product_Links.csv"
OUTPUT_FILE = "Target_Reviews_Filtered_V12.csv"
# ---------------------------------------------------------


def parse_target_date(date_str):
    try:
        date_str = str(date_str).strip()
        today = datetime.now()
        if "ago" in date_str.lower():
            if "hour" in date_str or "minute" in date_str or "second" in date_str:
                return today
            match = re.search(r"(\d+)\s+day", date_str)
            if match:
                return today - timedelta(days=int(match.group(1)))
            return today
        for fmt in ["%b %d, %Y", "%d %b, %Y", "%B %d, %Y", "%m/%d/%Y"]:
            try:
                return datetime.strptime(date_str, fmt)
            except:
                continue
        return None
    except:
        return None


def slow_scroll(driver):
    driver.execute_script("window.scrollTo(0, 0);")
    time.sleep(0.5)
    total = driver.execute_script("return document.body.scrollHeight")
    pos = 0
    while pos < total:
        pos += 300
        driver.execute_script(f"window.scrollTo(0, {pos});")
        time.sleep(0.2)
        total = driver.execute_script("return document.body.scrollHeight")
    time.sleep(1)


def wait_for_page(driver, i):
    if i == 0:
        print("🛑 INITIAL WAIT: 20s (solve any puzzle if shown)...")
        time.sleep(20)
    else:
        try:
            WebDriverWait(driver, 20).until(
                EC.presence_of_element_located((By.TAG_NAME, "h1"))
            )
            print("   ✅ Page loaded.")
        except:
            print("   ⚠️ Slow page, waiting 10s...")
            time.sleep(10)


def find_review_container(driver):
    """
    Target opens reviews in a MODAL (dialog/drawer).
    We need to find the modal container first, then find reviews inside it.
    Returns (container_element, review_elements)
    """

    # ── 1. Look for an open modal/dialog/drawer ──────────────────────────
    modal_selectors = [
        "[data-test='modal-overlay']",
        "[data-test='modalContainer']",
        "[role='dialog']",
        "[aria-modal='true']",
        "[class*='Drawer']",
        "[class*='drawer']",
        "[class*='Modal']",
        "[class*='modal']",
        "[class*='Sheet']",
        "[class*='sheet']",
        "[class*='Panel']",
        "[class*='panel']",
        "[class*='Overlay']",
    ]

    search_roots = [driver]  # start with full page

    for sel in modal_selectors:
        try:
            modals = driver.find_elements(By.CSS_SELECTOR, sel)
            for m in modals:
                if m.is_displayed():
                    search_roots.insert(0, m)  # search modal first
                    print(f"   🗂️  Modal found: {sel}")
                    break
        except:
            pass

    # ── 2. In each root, look for review elements ─────────────────────────
    review_selectors = [
        "[data-test='review-card--text']",
        "[data-test='review-card']",
        "[class*='ReviewCard']",
        "[class*='review-card']",
        "article[class*='review']",
        "[class*='ReviewBody']",
        "[class*='review-body']",
    ]

    for root in search_roots:
        for sel in review_selectors:
            try:
                els = root.find_elements(By.CSS_SELECTOR, sel)
                if len(els) > 0:
                    print(f"   ✅ Reviews found with: {sel} ({len(els)} items) in {'modal' if root != driver else 'page'}")
                    return root, els, sel
            except:
                pass

    return driver, [], None


def click_load_more(driver, root):
    """Click load more inside modal or page"""
    click_count = 0
    max_clicks = 50

    while click_count < max_clicks:
        found = False

        # Search in root (modal) first, then full page
        for search_in in [root, driver]:
            for sel in [
                "[data-test='load-more-btn'] button",
                "[data-test='load-more-btn']",
                "button[data-test='load-more']",
            ]:
                try:
                    btns = search_in.find_elements(By.CSS_SELECTOR, sel)
                    if btns:
                        btn = btns[0]
                        if btn.is_displayed():
                            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
                            time.sleep(0.5)
                            driver.execute_script("arguments[0].click();", btn)
                            time.sleep(2.5)
                            click_count += 1
                            found = True
                            break
                except:
                    pass
            if found:
                break

        # Also try XPATH for button text
        if not found:
            try:
                btns = driver.find_elements(By.XPATH,
                    "//button[contains(translate(text(),'LOADMRESHW','loadmreshw'),'load more') or contains(translate(text(),'LOADMRESHW','loadmreshw'),'show more')]")
                for b in btns:
                    if b.is_displayed():
                        driver.execute_script("arguments[0].click();", b)
                        time.sleep(2.5)
                        click_count += 1
                        found = True
                        break
            except:
                pass

        if not found:
            break

    if click_count > 0:
        print(f"   📄 Clicked 'Load More' {click_count} times")


def extract_reviews(root, driver, store_date_obj):
    """Extract reviews from root container"""
    temp_reviews = []
    skipped_count = 0

    # Get all review text elements from root
    review_els = root.find_elements(By.CSS_SELECTOR, "[data-test='review-card--text']")

    # Fallback selectors if nothing found
    if not review_els:
        for sel in ["[data-test='review-card']", "[class*='ReviewCard']", "[class*='review-card']"]:
            try:
                review_els = root.find_elements(By.CSS_SELECTOR, sel)
                if review_els:
                    break
            except:
                pass

    print(f"   🔍 Found {len(review_els)} review elements")

    for el in review_els:
        try:
            text_val = el.text.strip().replace('"', "'").replace("\n", " ")
            if len(text_val) < 5:
                continue

            # Get card wrapper — try multiple XPaths
            card_wrapper = None
            for xpath in [
                "./ancestor::div[descendant::*[contains(@data-test,'review-card--ratings')]][1]",
                "./ancestor::div[descendant::*[contains(@data-test,'review-card')]][1]",
                "./ancestor::article[1]",
                "./ancestor::div[contains(@class,'sc-')][3]",
                "./../../..",
            ]:
                try:
                    cw = el.find_element(By.XPATH, xpath)
                    if cw:
                        card_wrapper = cw
                        break
                except:
                    continue

            if not card_wrapper:
                card_wrapper = el

            # ── Date ──────────────────────────────────────────────────────
            date_val = "Unknown"
            date_obj = None
            date_selectors = [
                "[data-test='review-card--reviewTime']",
                "[class*='reviewTime']",
                "[class*='review-time']",
                "[class*='ReviewTime']",
                ".h-text-md.h-margin-t-tiny",
                "time",
                "[class*='timestamp']",
                "[class*='date']",
            ]
            for ds in date_selectors:
                try:
                    cands = card_wrapper.find_elements(By.CSS_SELECTOR, ds)
                    for cand in cands:
                        t = cand.text.strip()
                        if t and "Verified" not in t and "Purchaser" not in t and len(t) > 3:
                            parsed = parse_target_date(t)
                            if parsed:
                                date_val = t
                                date_obj = parsed
                                break
                    if date_obj:
                        break
                except:
                    continue

            # Date filter
            if store_date_obj and date_obj:
                if date_obj <= store_date_obj:
                    skipped_count += 1
                    continue

            # ── Rating ────────────────────────────────────────────────────
            rating_val = "N/A"
            for rs in [
                "[data-test='review-card--ratings']",
                "[class*='rating']",
                "[aria-label*='out of']",
                "[aria-label*='star']",
            ]:
                try:
                    rc = card_wrapper.find_element(By.CSS_SELECTOR, rs)
                    raw = rc.get_attribute("aria-label") or rc.text
                    m = re.search(r"(\d)", str(raw))
                    if m:
                        rating_val = m.group(1)
                        break
                except:
                    continue

            # ── Recommendation ────────────────────────────────────────────
            rec_val = "Not Answered"
            try:
                rec_els = card_wrapper.find_elements(By.XPATH,
                    ".//*[contains(translate(text(),'R','r'),'recommend')]")
                for cand in rec_els:
                    t = cand.text.strip().lower()
                    if "would" in t and len(t) < 50:
                        rec_val = cand.text.strip()
                        break
            except:
                pass

            item = {"text": text_val, "rating": rating_val, "rec": rec_val, "date": date_val}
            if not any(r['text'] == text_val for r in temp_reviews):
                temp_reviews.append(item)

        except:
            continue

    return temp_reviews, skipped_count


def step2_filtered_by_date():
    print("--- 🏥 Step 2 V12: Date Filtered Scraper (Post-Launch Reviews Only) ---")

    if not os.path.exists(INPUT_FILE):
        print(f"❌ ERROR: '{INPUT_FILE}' not found.")
        return

    df_links = pd.read_csv(INPUT_FILE, dtype=str)
    valid_rows = df_links[df_links['URL'].str.contains("http", na=False)].to_dict('records')
    print(f"✅ Loaded {len(valid_rows)} valid links.")

    processed_urls = []
    if os.path.exists(OUTPUT_FILE):
        try:
            df_done = pd.read_csv(OUTPUT_FILE, dtype=str)
            processed_urls = df_done["Product URL"].tolist()
            print(f"🔄 Resuming... Already scraped {len(processed_urls)} products.")
        except:
            pass

    rows_to_do = [r for r in valid_rows if r['URL'] not in processed_urls]
    print(f"🚀 Remaining products: {len(rows_to_do)}")

    if not rows_to_do:
        print("🎉 All already scraped!")
        return

    options = uc.ChromeOptions()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-blink-features=AutomationControlled")

    try:
        driver = uc.Chrome(options=options, version_main=148)
    except:
        driver = uc.Chrome(options=options)

    for i, row in enumerate(rows_to_do):
        url      = row['URL']
        dpci     = str(row['DPCI'])
        pid      = str(row.get('PID', 'N/A'))
        category = row.get('Category', 'Unknown')

        store_date_str = str(row.get('In_Store_Date', 'N/A'))
        store_date_obj = None
        try:
            if store_date_str not in ["N/A", "nan", ""]:
                try:
                    store_date_obj = datetime.strptime(store_date_str.split(" ")[0], "%m/%d/%Y")
                except:
                    store_date_obj = datetime.strptime(store_date_str.split(" ")[0], "%Y-%m-%d")
        except:
            print(f"   ⚠️ Could not parse date: {store_date_str}")

        print(f"\n[{i+1}/{len(rows_to_do)}] DPCI: {dpci} | PID: {pid}")
        if store_date_obj:
            print(f"   📅 Keeping reviews after: {store_date_obj.strftime('%Y-%m-%d')}")

        try:
            driver.get(url)
            wait_for_page(driver, i)

            if "Sorry for the wait" in driver.page_source:
                print("   ⚠️ Bot block, retrying...")
                time.sleep(10)
                driver.refresh()
                wait_for_page(driver, i)
                if "Sorry for the wait" in driver.page_source:
                    print("   ❌ Still blocked, skipping.")
                    continue

            # ── A. MATERIAL ──────────────────────────────────────────────
            material_val = "N/A"
            try:
                driver.execute_script("window.scrollBy(0, 400);")
                specs = driver.find_element(By.CSS_SELECTOR,
                    "[data-test='@web/site-top-of-funnel/ProductDetailCollapsible-Specifications']")
                btn = specs.find_element(By.TAG_NAME, "button")
                driver.execute_script("arguments[0].click();", btn)
                time.sleep(1.5)
                page_text = specs.text
                m = re.search(r"(Material|Fabric)\s*:?\s*([^\n]+)", page_text, re.IGNORECASE)
                if m:
                    material_val = m.group(2).strip()
                else:
                    mat_el = specs.find_element(By.XPATH,
                        ".//div[contains(text(),'Material')] | .//b[contains(text(),'Material')]/..")
                    material_val = mat_el.text.replace("Material", "").replace(":", "").strip()
            except:
                pass

            if material_val != "N/A":
                print(f"      🧵 Material: {material_val[:40]}")

            # ── B. SCROLL FULL PAGE ──────────────────────────────────────
            slow_scroll(driver)

            # ── C. CLICK RATINGS LINK (opens modal) ─────────────────────
            try:
                link = driver.find_element(By.CSS_SELECTOR, "[data-test='ratingCountLink']")
                driver.execute_script("arguments[0].scrollIntoView({block:'center'});", link)
                time.sleep(0.5)
                driver.execute_script("arguments[0].click();", link)
                print("   📌 Clicked ratingCountLink — waiting for modal...")
                # Wait specifically for modal to appear with reviews
                try:
                    WebDriverWait(driver, 25).until(
                        EC.presence_of_element_located((By.CSS_SELECTOR,
                            "[data-test='review-card--text'], [role='dialog'] [data-test='review-card'], [aria-modal='true']"))
                    )
                    print("   ✅ Modal/reviews appeared!")
                except:
                    print("   ⚠️ Modal wait timed out, continuing...")
                    time.sleep(5)
            except:
                print("   ⚠️ No ratingCountLink found")

            # ── D. FIND REVIEW CONTAINER (modal or page) ─────────────────
            root, review_els, working_sel = find_review_container(driver)

            # ── E. CLICK LOAD MORE ───────────────────────────────────────
            if review_els:
                click_load_more(driver, root)
                # Re-find after load more
                root, review_els, _ = find_review_container(driver)

            # ── F. EXTRACT ───────────────────────────────────────────────
            print("   🧠 Extracting & filtering by date...")
            temp_reviews, skipped_count = extract_reviews(root, driver, store_date_obj)

            # ── G. SAVE ──────────────────────────────────────────────────
            if temp_reviews:
                print(f"   ✅ Kept {len(temp_reviews)} reviews (Skipped {skipped_count} old)")
                full_text    = " || ".join([r['text'] for r in temp_reviews])
                full_ratings = " || ".join([r['rating'] for r in temp_reviews])
                full_recs    = " || ".join([r['rec'] for r in temp_reviews])
                full_dates   = " || ".join([r['date'] for r in temp_reviews])
            else:
                if skipped_count > 0:
                    print(f"   ⚠️ All {skipped_count} reviews too old.")
                else:
                    print("   ⚠️ No reviews found.")
                full_text = full_ratings = full_recs = full_dates = "No Reviews"

            try:
                name = driver.find_element(By.TAG_NAME, "h1").text
            except:
                name = "N/A"
            try:
                price = driver.find_element(By.CSS_SELECTOR, "[data-test='product-price']").text
            except:
                price = "N/A"

            new_row = {
                "Category":               category,
                "DPCI":                   dpci,
                "PID":                    pid,
                "Product Name":           name,
                "Price":                  price,
                "Material":               material_val,
                "In_Store_Date":          store_date_str,
                "Reviews":                full_text,
                "Review_Ratings":         full_ratings,
                "Review_Recommendations": full_recs,
                "Review_Dates":           full_dates,
                "Product URL":            url
            }

            df_row = pd.DataFrame([new_row]).replace(["N/A", "nan", ""], "Missing")
            if not os.path.exists(OUTPUT_FILE):
                df_row.to_csv(OUTPUT_FILE, index=False)
            else:
                df_row.to_csv(OUTPUT_FILE, mode='a', header=False, index=False)

        except Exception as e:
            print(f"   ⚠️ Error: {e}")

    print("\n🎉 DONE! Reviews saved to:", OUTPUT_FILE)
    driver.quit()


if __name__ == "__main__":
    step2_filtered_by_date()