import pandas as pd
import os
import re
from datetime import datetime


def normalize_code(value, width):
    if pd.isna(value):
        return ""

    text = str(value).strip()
    if not text:
        return ""

    try:
        return str(int(float(text))).zfill(width)
    except Exception:
        digits = re.sub(r"\D", "", text)
        return digits.zfill(width) if digits else ""


def normalize_dpci_parts(dept_value, class_value, item_value):
    dept = normalize_code(dept_value, 3)
    cls = normalize_code(class_value, 2)
    item = normalize_code(item_value, 4)

    if not dept or not cls or not item:
        return ""

    return f"{dept}{cls}{item}"


def normalize_dpci_value(value):
    digits = re.sub(r"\D", "", "" if pd.isna(value) else str(value))
    return digits.zfill(9) if digits else ""


def normalize_sheet_name(name):
    text = "" if pd.isna(name) else str(name)
    text = text.strip().lower()
    # Remove punctuation and spaces so variants like "J. C&J" and "J C&J" match.
    return re.sub(r"[^a-z0-9]", "", text)


def normalize_columns(df):
    df.columns = (
        df.columns
          .astype(str)
          .str.strip()
          .str.replace(".", "", regex=False)
    )
    return df


def has_required_shape(df):
    cols = set(df.columns)
    if "PID" in cols and "DPCI" in cols:
        return True
    if {"Dept", "Class", "Item", "PID"}.issubset(cols):
        return True
    return False


def read_sheet_with_fallback(input_excel, sheet_name, preferred_header):
    header_candidates = [preferred_header, preferred_header + 1, preferred_header + 2, 0, 1, 2, 3, 4]
    tried = set()
    last_df = None

    for header_idx in header_candidates:
        if header_idx in tried:
            continue
        tried.add(header_idx)

        try:
            df = pd.read_excel(input_excel, sheet_name=sheet_name, header=header_idx)
            df = normalize_columns(df)
            last_df = df

            if has_required_shape(df):
                return df, header_idx
        except Exception:
            continue

    if last_df is not None:
        return last_df, preferred_header

    raise ValueError(f"Could not read sheet '{sheet_name}' with fallback headers")

def extract_step0_enhanced():
    print("--- 📂 Starting Step 0: Enhanced Extraction (DPCI + PID + Details) ---")

    script_dir = os.path.dirname(os.path.abspath(__file__))
    input_excel = os.path.join(script_dir, "C1-C2.xlsx")
    output_folder = os.path.join(os.path.dirname(script_dir), "Monthly_Input_Files")


    if not os.path.exists(output_folder):
        os.makedirs(output_folder)

    # ── Sheet Configuration (with aliases) ─────────────────────────────────────
    # "skip" = header row index (0-based).
    # "aliases" lets the script accept monthly naming variations.
    sheet_config = [
        {
            "sheet": "WF-Pants",
            "aliases": ["WF-Pants", "WF-Pants, Tops", "WF Pants", "WF_Pants"],
            "skip": 1,
            "abbr": "WF_Pants",
            "isabel": False,
        },
        {
            "sheet": "WF-Shorts",
            "aliases": ["WF-Shorts", "WF Shorts", "WF_Shorts"],
            "skip": 1,
            "abbr": "WF_Shorts",
            "isabel": False,
        },
        {
            "sheet": "UT-Pants",
            "aliases": ["UT-Pants", "UT Pants", "UT_Pants"],
            "skip": 1,
            "abbr": "UT_Pants",
            "isabel": False,
        },
        {
            "sheet": "A&C",
            "aliases": ["A&C", "A & C", "AandC", "A_C"],
            "skip": 2,
            "abbr": "A_and_C",
            "isabel": False,
        },
        {
            "sheet": "C&J",
            "aliases": ["C&J", "C & J", "CandJ", "C_and_J"],
            "skip": 2,
            "abbr": "C_and_J",
            "isabel": False,
        },
        {
            "sheet": "J. C&J",
            "aliases": ["J. C&J", "J.C&J", "J C&J", "J_C&J"],
            "skip": 2,
            "abbr": "J_C_and_J",
            "isabel": False,
        },
        {
            "sheet": "Isabel",
            "aliases": ["Isabel", "ISABEL"],
            "skip": 1,
            "abbr": "Isabel",
            "isabel": True,
        },
    ]

    try:
        excel_sheets = pd.ExcelFile(input_excel).sheet_names
    except Exception as e:
        print(f"❌ Could not read workbook sheets from '{input_excel}': {e}")
        return

    all_master_data = []

    for config in sheet_config:
        aliases = [str(a).strip() for a in config.get("aliases", [config["sheet"]])]
        alias_keys = {normalize_sheet_name(a) for a in aliases}
        sheet_name = next((s for s in excel_sheets if normalize_sheet_name(s) in alias_keys), None)

        if not sheet_name:
            print(f"\n⚠️  None of these sheet names found: {aliases}. Skipping.")
            continue

        category    = config["abbr"]
        is_isabel   = config["isabel"]
        print(f"\n📄 Processing: {sheet_name}...")

        try:
            df, used_header = read_sheet_with_fallback(input_excel, sheet_name, config["skip"])
            if used_header != config["skip"]:
                print(f"   ℹ️  Header fallback used: row index {used_header}")

            # ── Rename common column variants ──────────────────────────────────
            rename_map = {}

            # Cls → Class
            if "Cls" in df.columns:
                rename_map["Cls"] = "Class"

            # WASH / WASH (with spaces) → Wash
            for col in df.columns:
                if col.upper() == "WASH" or col.strip().upper() == "WASH":
                    rename_map[col] = "Wash"
                    break

            # CMS WASH (Isabel) → Wash
            if "CMS WASH" in df.columns:
                rename_map["CMS WASH"] = "Wash"

            # "Actual instore date" / "Actual In Store Dtae" / variants → In_Store_Date
            for col in df.columns:
                if "actual" in col.lower() and ("store" in col.lower() or "instore" in col.lower()):
                    rename_map[col] = "In_Store_Date"

            df.rename(columns=rename_map, inplace=True)

            clean_data_list = []

            # ── ISABEL: DPCI column already pre-built ─────────────────────────
            if is_isabel:
                required = {"DPCI", "PID"}
                if not required.issubset(df.columns):
                    print(f"   ⚠️  Expected columns {required} not found. Skipping.")
                    continue

                for _, row in df.iterrows():
                    try:
                        if pd.isna(row["DPCI"]) or pd.isna(row["PID"]):
                            continue

                        full_dpci = normalize_dpci_value(row["DPCI"])
                        pid_val   = str(row["PID"]).strip()

                        if full_dpci == "000000000" or len(pid_val) < 2:
                            continue

                        clean_data_list.append({
                            "Category":    category,
                            "DPCI":        full_dpci,
                            "PID":         pid_val,
                            "In_Store_Date": str(row.get("In_Store_Date", "N/A")),
                            "Wash":        str(row.get("Wash", "N/A")),
                            "Fabric":      str(row.get("Fabric", "N/A")),
                        })
                    except Exception:
                        continue

            # ── STANDARD: Build DPCI from Dept + Class + Item ─────────────────
            else:
                # "Item " (with trailing space) already stripped above, but check both
                if "Item " in df.columns:
                    df.rename(columns={"Item ": "Item"}, inplace=True)

                # Some monthly sheets provide pre-built DPCI instead of Item.
                use_prebuilt_dpci = {"DPCI", "PID"}.issubset(df.columns)
                required = {"Dept", "Class", "Item", "PID"}
                if not use_prebuilt_dpci and not required.issubset(df.columns):
                    print(
                        "   ⚠️  Expected either {'DPCI','PID'} or {'Dept','Class','Item','PID'} "
                        f"not found — found: {df.columns.tolist()}"
                    )
                    continue

                for _, row in df.iterrows():
                    try:
                        if pd.isna(row["PID"]):
                            continue

                        if use_prebuilt_dpci:
                            if pd.isna(row["DPCI"]):
                                continue
                            full_dpci = normalize_dpci_value(row["DPCI"])
                        else:
                            if pd.isna(row["Dept"]):
                                continue
                            full_dpci = normalize_dpci_parts(row["Dept"], row["Class"], row["Item"])

                        pid_val   = str(row["PID"]).strip()

                        if full_dpci == "000000000" or len(pid_val) < 2:
                            continue

                        clean_data_list.append({
                            "Category":    category,
                            "DPCI":        full_dpci,
                            "PID":         pid_val,
                            "In_Store_Date": str(row.get("In_Store_Date", "N/A")),
                            "Wash":        str(row.get("Wash", "N/A")),
                            "Fabric":      str(row.get("Fabric", "N/A")),
                        })
                    except Exception:
                        continue

            # ── Save individual CSV ────────────────────────────────────────────
            if clean_data_list:
                df_clean = pd.DataFrame(clean_data_list)
                df_clean.drop_duplicates(subset=["DPCI"], inplace=True)

                file_path = f"{output_folder}/{category}_List.csv"
                df_clean.to_csv(file_path, index=False)
                print(f"   ✅ Saved {len(df_clean)} items → {file_path}")

                all_master_data.extend(df_clean.to_dict("records"))
            else:
                print("   ⚠️  No valid data found (sheet may be empty or columns missing).")

        except Exception as e:
            print(f"   ❌ Error processing '{sheet_name}': {e}")

    # ── Save master combined CSV ───────────────────────────────────────────────
    if all_master_data:
        master_df = pd.DataFrame(all_master_data)
        master_df.drop_duplicates(subset=["DPCI"], keep="first", inplace=True)
        master_filename = "Master_Category_DPCI_PID_List.csv"
        write_candidates = [
            os.path.join(os.path.dirname(script_dir), master_filename),
            os.path.join(output_folder, master_filename),
            os.path.join(
                output_folder,
                f"Master_Category_DPCI_PID_List_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
            ),
        ]

        saved_path = None
        for candidate in write_candidates:
            try:
                master_df.to_csv(candidate, index=False)
                saved_path = candidate
                break
            except PermissionError:
                continue

        if not saved_path:
            print("❌ Could not save master CSV because target files are locked.")
            print("   Close any open CSV in Excel and run Step 0 again.")
            return

        master_filename = saved_path

        print("\n" + "=" * 55)
        print(f"🎉 SUCCESS!  Created '{master_filename}'")
        print(f"   Total unique items: {len(master_df)}")
        print(master_df.head(5).to_string(index=False))
        print("=" * 55)
    else:
        print("\n⚠️  No data collected across all sheets. Check your Excel file.")


if __name__ == "__main__":
    extract_step0_enhanced()