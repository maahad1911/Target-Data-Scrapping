# Target Data Scraping & ETL Pipeline

ETL pipeline for processing Target product and review data with DPCI normalization, data validation, and quality assurance.

## 🚀 Quick Start

```bash
# 1. Clone repository
git clone https://github.com/yourusername/target-data-scraping.git
cd target-data-scraping

# 2. Create virtual environment
python -m venv .venv
.venv\Scripts\activate  # Windows
source .venv/bin/activate  # macOS/Linux

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run pipeline
cd "TARGET 2.0"
python step0_extract_enhanced.py
python step1_get_links_enhanced.py
python step1_5_revisit_enhanced.py
python step2_reviews_date_filtered.py
python step2_5_retry_filtered.py
python step3_final_etl_v7.py
```

## 📋 What This Project Does

The pipeline performs 6 sequential steps:

1. **Step 0**: Extracts & normalizes product data (DPCI codes, column names, validation)
2. **Step 1**: Extracts product links and category mappings
3. **Step 1.5**: Re-processes incomplete records and enriches data
4. **Step 2**: Filters reviews by date, handles multiple formats
5. **Step 2.5**: Retries failed records with fallback logic
6. **Step 3**: Final validation, deduplication, generates clean output

**Input**: Monthly CSV files + Master product/review data  
**Output**: Validated, normalized dataset with quality metrics

## 📁 Project Structure

```
├── README.md                    - Project overview & setup
├── LICENSE                      - MIT License
├── requirements.txt             - Python dependencies
├── .gitignore                   - Git exclusion rules
├── CONTRIBUTING.md              - Contribution guidelines
│
├── TARGET 2.0/                  - Pipeline scripts
│   ├── step0_extract_enhanced.py
│   ├── step1_get_links_enhanced.py
│   ├── step1_5_revisit_enhanced.py
│   ├── step2_reviews_date_filtered.py
│   ├── step2_5_retry_filtered.py
│   └── step3_final_etl_v7.py
│
├── Monthly_Input_Files/         - Monthly data inputs
│   ├── A_and_C_List.csv
│   ├── WF_Pants_List.csv
│   └── ... (other monthly files)
│
└── Database Files/              - Master dimension & fact tables
    ├── DB_Dim_Products_V7.csv
    ├── DB_Fact_Reviews_V7.csv
    └── ... (other reference files)
```

## 📦 Essential Files Explained

| File | Purpose | Why Important |
|------|---------|---------------|
| **README.md** | Project overview and usage instructions | Explains what the project does to new users |
| **requirements.txt** | List of Python packages needed (pandas, numpy, etc.) | Ensures reproducible environment across machines |
| **.gitignore** | Tells Git which files to exclude from version control | Prevents large data files, credentials, cache from being uploaded |
| **LICENSE** | MIT license - allows free commercial use | Clarifies legal rights for contributors and users |
| **CONTRIBUTING.md** | Guidelines for contributing code changes | Sets standards for code quality and contribution process |
| **.github/workflows/python-app.yml** | Automated testing on every push | Catches bugs early with CI/CD pipeline |

## ⚙️ Configuration

Create a `.env` file:
```bash
INPUT_DIR=./Monthly_Input_Files
OUTPUT_DIR=./output
BATCH_SIZE=1000
MIN_DPCI_LENGTH=9
```

## 🔑 Key Features

- **DPCI Normalization**: Converts codes to standard 9-digit format (DDD-CC-IIII)
- **Smart Date Parsing**: Handles multiple date formats (MM/DD/YYYY, YYYY-MM-DD, etc.)
- **Data Validation**: Checks required fields, formats, and business rules
- **Duplicate Detection**: Identifies and removes duplicate records
- **Error Recovery**: Step 2.5 retries failed records with fallback logic
- **Quality Metrics**: Tracks completeness, accuracy, consistency scores

## 🧪 Testing

```bash
pytest tests/
pytest --cov=. tests/  # With coverage report
```

## 📊 Key Data Fields

- **DPCI**: 9-digit product identifier (Department-Class-Item)
- **PID**: Product ID
- **Category**: Product category classification
- **Review_Date**: Date review posted
- **In_Store_Date**: Date product available in-store
- **Review_Count**: Total reviews for product

## 🤝 Contributing

1. Fork the repository
2. Create feature branch: `git checkout -b feature/your-feature`
3. Follow code style in CONTRIBUTING.md
4. Test your changes: `pytest tests/`
5. Submit pull request

## 📄 License

MIT License - see [LICENSE](LICENSE) file

## ❓ Questions

- Check [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines
- Open an issue on GitHub
- Review pipeline step comments for implementation details

---

**Version**: 2.0 | **Last Updated**: June 2, 2026
