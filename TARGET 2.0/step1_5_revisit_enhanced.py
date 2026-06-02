import time
import pandas as pd
import random
import os
import re
import gc
import undetected_chromedriver as uc
from selenium.webdriver.common.by import By

# ---------------------------------------------------------
# 🔧 SETTINGS
# ---------------------------------------------------------
FILE_NAME = "Target_Product_Links.csv"
CHROME_VERSION = 148


# ---------------------------------------------------------

def make_driver():
    options = uc.ChromeOptions()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-blink-features=AutomationControlled")
    try:
        return uc.Chrome(options=options, version_main=CHROME_VERSION, use_subprocess=True)
    except Exception:
        return uc.Chrome(options=options, version_main=CHROME_VERSION)


def normalize_dpci(value):
    digits = re.sub(r"\D", "", "" if pd.isna(value) else str(value))
    return digits.zfill(9) if digits else ""


def build_search_terms(dpci):
    raw = str(dpci).strip()
    digits = normalize_dpci(raw)
    terms = []
    for term in [
        raw,
        digits,
        digits.lstrip("0"),
        f"{digits[:3]}-{digits[3:5]}-{digits[5:]}" if len(digits) == 9 else "",
        f"{digits[:3]} {digits[3:5]} {digits[5:]}" if len(digits) == 9 else "",
    ]:
        if term and term not in terms:
            terms.append(term)
    return terms


def extract_link_from_search_page(driver):
    links = driver.find_elements(By.XPATH, "//a[contains(@href, '/p/') and not(contains(@href, '#'))]")
    if links:
        href = links[0].get_attribute("href")
        if href:
            return href.split('?')[0]

    links = driver.find_elements(By.CSS_SELECTOR, "a[data-test='product-title']")
    if links:
        href = links[0].get_attribute("href")
        if href:
            return href.split('?')[0]

    matches = re.findall(r'href="(/p/[^"]+)"', driver.page_source)
    if matches:
        return ("https://www.target.com" + matches[0]).split('?')[0]

    return None


def safe_quit_driver(driver):
    if driver is None:
        return
    try:
        driver.quit()
    except OSError:
        pass
    except Exception:
        pass
    finally:
        try:
            del driver
        except Exception:
            pass
        gc.collect()


def step1_5_revisit_enhanced():
    print(f"--- 🛠️ Step 1.5: Revisit Missing Links (Chrome v{CHROME_VERSION}) ---")

    # 1. Load Existing File
    if not os.path.exists(FILE_NAME):
        print(f"❌ Error: '{FILE_NAME}' nahi mili. Pehle Step 1 chalayen.")
        return

    # Read file (maintain DPCI/PID/Date/etc as strings)
    df = pd.read_csv(FILE_NAME, dtype=str)

    # 2. Identify Rows to Fix
    # Logic: Status is not 'Direct'/'Extracted' OR URL is missing 'http'
    mask_missing = (
            (~df['Status'].isin(['Direct', 'Extracted'])) |
            (~df['URL'].str.contains('http', case=False, na=False))
    )

    retry_indices = df[mask_missing].index.tolist()

    if len(retry_indices) == 0:
        print("🎉 Sab set hai! Koi missing link nahi bacha.")
        print("➡️  Ab aap seedha Step 2 par ja sakte hain.")
        return

    print(f"🔄 Found {len(retry_indices)} missing links. Starting repair job...")

    # 3. Setup Browser
    driver = None
    try:
        driver = make_driver()
    except Exception as e:
        print(f"⚠️ First attempt failed: {e}. Retrying...")
        driver = make_driver()

    # 4. Repair Loop
    success_count = 0

    for i, idx in enumerate(retry_indices):
        # Get data from the specific row
        row = df.loc[idx]
        dpci = normalize_dpci(row['DPCI'])
        pid = str(row.get('PID', 'N/A'))

        # New columns - Just logging them to be sure they are there
        date_val = str(row.get('In_Store_Date', 'N/A'))

        print(f"\n[{i + 1}/{len(retry_indices)}] Retrying: {dpci} (PID: {pid}) | Date: {date_val}")

        try:
            final_url = row['URL']  # Default to old value if fail
            status = row['Status']  # Default to old value

            for attempt_idx, term in enumerate(build_search_terms(dpci)):
                search_url = f"https://www.target.com/s?searchTerm={term}"
                print(f"   🔎 Trying search term: {term}")
                driver.get(search_url)

                # Shorter wait for retries, but initial long wait
                if i == 0 and attempt_idx == 0:
                    time.sleep(10)
                else:
                    time.sleep(random.uniform(2.5, 4.5))

                current_url = driver.current_url

                if "/p/" in current_url:
                    print("   ✅ Direct Success!")
                    final_url = current_url.split('?')[0]
                    status = "Direct"
                    success_count += 1
                    break

                if "searchTerm" in current_url:
                    found_link = extract_link_from_search_page(driver)
                    if found_link:
                        print("   ✅ Extracted from Search!")
                        final_url = found_link
                        status = "Extracted"
                        success_count += 1
                        break

                    status = "Not Found"

            if status == "Not Found":
                print("   ❌ Still Not Found after all search formats.")

            # 5. Update DataFrame IMMEDIATELY (In Memory)
            # Only update URL and Status. Leave Date, Wash, Fabric untouched.
            df.at[idx, 'URL'] = final_url
            df.at[idx, 'Status'] = status

            # 6. Save every 5 items
            if i % 5 == 0:
                df.to_csv(FILE_NAME, index=False)

        except Exception as e:
            print(f"   ⚠️ Error: {e}")

    # Final Save
    df.to_csv(FILE_NAME, index=False)

    print("\n" + "=" * 50)
    print("🎉 REPAIR COMPLETE!")
    print(f"Items Retried: {len(retry_indices)}")
    print(f"Recovered: {success_count}")
    print(f"Still Missing: {len(retry_indices) - success_count}")
    print(f"File Updated: {FILE_NAME}")
    print("=" * 50)

    safe_quit_driver(driver)


if __name__ == "__main__":
    step1_5_revisit_enhanced()