import time
import pandas as pd
import random
import os
import re
import importlib
import sys
import types
import gc

class LooseVersion:
    def __init__(self, version):
        self.version = str(version)
        self.vstring = self.version
        self._key = self._parse(self.version)

    def _parse(self, value):
        parts = []
        for chunk in re.split(r"[._-]", value):
            if chunk.isdigit():
                parts.append(int(chunk))
            elif chunk:
                parts.append(chunk)
        return tuple(parts)

    def __repr__(self):
        return f"LooseVersion('{self.version}')"

    def __str__(self):
        return self.version

    def __eq__(self, other):
        return self._key == self._coerce(other)

    def __lt__(self, other):
        return self._key < self._coerce(other)

    def __le__(self, other):
        return self._key <= self._coerce(other)

    def __gt__(self, other):
        return self._key > self._coerce(other)

    def __ge__(self, other):
        return self._key >= self._coerce(other)

    def _coerce(self, other):
        if isinstance(other, LooseVersion):
            return other._key
        return self._parse(str(other))


distutils_module = types.ModuleType("distutils")
distutils_module.__path__ = []

version_module = types.ModuleType("distutils.version")
version_module.LooseVersion = LooseVersion

distutils_module.version = version_module
sys.modules.setdefault("distutils", distutils_module)
sys.modules.setdefault("distutils.version", version_module)

import undetected_chromedriver as uc
from selenium.webdriver.common.by import By

# ---------------------------------------------------------
# 🔧 SETTINGS
# ---------------------------------------------------------
INPUT_FILE   = "Master_Category_DPCI_PID_List.csv"
OUTPUT_FILE  = "Target_Product_Links.csv"
CHROME_VERSION = 148   # ← update this if Chrome auto-updates again
# ---------------------------------------------------------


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
    links = driver.find_elements(By.XPATH, "//a[contains(@href, '/p/')]")
    for link in links:
        href = link.get_attribute("href")
        if href and '/p/' in href and '#' not in href:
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


def make_driver():
    options = uc.ChromeOptions()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-blink-features=AutomationControlled")
    return uc.Chrome(options=options, version_main=CHROME_VERSION)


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


def step1_get_links_enhanced():
    print(f"--- 🔗 Step 1: Link Harvester (Chrome v{CHROME_VERSION}) ---")

    if not os.path.exists(INPUT_FILE):
        print(f"❌ ERROR: '{INPUT_FILE}' not found. Run Step 0 first.")
        return

    df_input = pd.read_csv(INPUT_FILE, dtype=str)
    print(f"✅ Loaded {len(df_input)} items from Master List.")

    processed_dpcis = []
    if os.path.exists(OUTPUT_FILE):
        try:
            df_done         = pd.read_csv(OUTPUT_FILE, dtype=str)
            processed_dpcis = df_done["DPCI"].tolist()
            print(f"🔄 Resuming... Already found links for {len(processed_dpcis)} items.")
        except Exception:
            pass

    rows_to_do = df_input[~df_input['DPCI'].isin(processed_dpcis)].to_dict('records')
    print(f"🚀 Remaining to scrape: {len(rows_to_do)}")

    if not rows_to_do:
        print("🎉 All links already scraped!")
        return

    driver = None
    driver = make_driver()

    for i, row in enumerate(rows_to_do):
        dpci       = normalize_dpci(row['DPCI'])
        pid        = row.get('PID', 'N/A')
        category   = row.get('Category', 'Unknown')
        date_val   = row.get('In_Store_Date', 'N/A')
        wash_val   = row.get('Wash', 'N/A')
        fabric_val = row.get('Fabric', 'N/A')

        print(f"\n[{i + 1}/{len(rows_to_do)}] Processing: {dpci} (PID: {pid})")

        try:
            final_url   = "Not Found"
            status      = "Not Found"

            for attempt_idx, term in enumerate(build_search_terms(dpci)):
                search_url = f"https://www.target.com/s?searchTerm={term}"
                print(f"   🔎 Trying search term: {term}")
                driver.get(search_url)

                if i == 0 and attempt_idx == 0:
                    print("🛑 WAITING 15s (Solve puzzle if any)...")
                    time.sleep(15)
                else:
                    time.sleep(random.uniform(2.5, 4.5))

                current_url = driver.current_url

                if "/p/" in current_url:
                    final_url = current_url.split('?')[0]
                    status = "Direct"
                    print("   ✅ Direct Redirect!")
                    break

                if "searchTerm" in current_url:
                    found_link = extract_link_from_search_page(driver)
                    if found_link:
                        final_url = found_link
                        status = "Extracted"
                        print(f"   ✅ Link Found: {found_link[:60]}...")
                        break

            if status == "Not Found":
                print("   ❌ No product found after all search formats.")

            new_data = {
                "Category":      category,
                "DPCI":          dpci,
                "PID":           pid,
                "In_Store_Date": date_val,
                "Wash":          wash_val,
                "Fabric":        fabric_val,
                "URL":           final_url,
                "Status":        status
            }

            df_row = pd.DataFrame([new_data])
            if not os.path.exists(OUTPUT_FILE):
                df_row.to_csv(OUTPUT_FILE, index=False)
            else:
                df_row.to_csv(OUTPUT_FILE, mode='a', header=False, index=False)

        except Exception as e:
            print(f"   Error: {e}")

    print("\n🎉 DONE! Links saved to:", OUTPUT_FILE)
    safe_quit_driver(driver)


if __name__ == "__main__":
    step1_get_links_enhanced()