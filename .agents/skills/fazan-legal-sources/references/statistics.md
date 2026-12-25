# Official Statistics & PDF Extraction
- **Local CLI (`fazan stats --help`):**
  - **Eurostat SDMX 3.0 CSV:** `fazan stats eurostat search "<terms>"` · `fazan stats eurostat data <code> --filter geo=ES --since 2020`
  - **UNHCR Refugee Data Finder:** `fazan stats unhcr applications|decisions|population --coa DEU [--coo SYR] --from 2018 --to 2025` *(automatically maps ISO3 `ESP` → UNHCR `SPA` and asserts `coa_iso` matches; never call UNHCR raw with `coa=ESP`)*
  - **INE Spain:** `fazan stats ine ops [--grep ...]` · `fazan stats ine tables <op>` · `fazan stats ine table <id> --last 20`
  - **World Bank (no wrapper needed):** `https://api.worldbank.org/v2/country/ESP/indicator/<CODE>?format=json&per_page=200`
  - **OpenAlex (legal/historical scholarship):** `https://api.openalex.org/works?search=<terms>` (calls without a key share a tight daily budget per IP address).
- **PDFs & Scanned Filings:**
  - `fazan pdf-extract <file.pdf> [--normalize-es] [--pages 1-10] [--out ./sources]` → produces page-numbered Markdown + CSV tables (never `.xlsx`).
  - For scanned/low-text pages flagged by `pdf-extract`, render with `pdftoppm -png` and OCR with system `tesseract -l spa+eng` (other languages: `tesseract --list-langs`).
