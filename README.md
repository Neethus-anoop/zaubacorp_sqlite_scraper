# ZaubaCorp SQLite Scraper

This Python project scrapes company list pages from ZaubaCorp and opens each company detail page to collect structured data into SQLite.

## Data saved

### Listing page fields
- CIN / LLPIN
- Name
- Status
- Paid Up Capital
- Address
- Detail URL
- List page number

### Detail page fields
- ROC
- CIN / LLPIN
- Company Name
- Company Status
- Principal Business Activity Code
- Principal Business Activity Description
- Number of Designated Partners
- Number of Partners
- Date of Incorporation
- Age of Company
- Total Obligation of Contribution
- Authorised Capital
- Paid Up Capital
- Previous Names
- Previous CINs
- Directors / Partners
- Email
- Website
- Address
- Source URL

## Files

```text
zaubacorp_sqlite_scraper/
├── main.py
├── requirements.txt
├── README.md
└── .gitignore
```

After running, these output files are created:

```text
zaubacorp_companies.db
zaubacorp_company_details.csv
```

## How to run in Windows VS Code

### 1. Open project folder in VS Code
Open VS Code, then select:

```text
File > Open Folder > zaubacorp_sqlite_scraper
```

### 2. Open terminal
In VS Code:

```text
Terminal > New Terminal
```

### 3. Create virtual environment

```bash
python -m venv venv
```

### 4. Activate virtual environment

```bash
venv\Scripts\activate
```

### 5. Install libraries

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

### 6. Run scraper

```bash
python main.py
```

Then enter page numbers:

```text
Enter start page number: 1
Enter end page number: 2
```

Start with only 1 or 2 pages first for testing.

## Important notes

ZaubaCorp may block automated scraping using captcha, rate limit, or Cloudflare. If that happens, the script may show warnings or return fewer records. Use small page ranges and delays. Always respect the website terms and robots policy.

If CSV is open in Excel, close it before running again. Otherwise Windows may show:

```text
PermissionError: [Errno 13] Permission denied
```

## SQLite check command

You can check the database using DB Browser for SQLite or Python.

Example query:

```sql
SELECT * FROM companies LIMIT 10;
SELECT * FROM company_details LIMIT 10;
```
