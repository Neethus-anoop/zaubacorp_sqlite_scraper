import argparse
import csv
import os
import re
import sqlite3
import time
from datetime import datetime
from typing import Dict, List, Optional
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

BASE_URL = "https://www.zaubacorp.com"
LIST_URL = "https://www.zaubacorp.com/companies-list/p-{page}-company.html"
DB_NAME = "zaubacorp_companies.db"
CSV_NAME = "zaubacorp_company_details.csv"

SESSION = requests.Session()
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Referer": "https://www.zaubacorp.com/",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
}

DETAIL_FIELDS = [
    "roc",
    "cin",
    "company_name",
    "company_status",
    "principal_business_activity_code",
    "principal_business_activity_description",
    "number_of_designated_partners",
    "number_of_partners",
    "date_of_incorporation",
    "age_of_company",
    "total_obligation_of_contribution",
    "authorised_capital",
    "paid_up_capital",
    "previous_names",
    "previous_cins",
    "directors",
    "email",
    "website",
    "address",
    "source_url",
]


def clean_text(value: Optional[str]) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value).strip()


def normalize_key(key: str) -> str:
    key = clean_text(key).lower()
    key = key.replace("/", " ").replace("&", " and ")
    key = re.sub(r"[^a-z0-9]+", "_", key).strip("_")
    mapping = {
        "cin": "cin",
        "llpin": "cin",
        "llp_identification_number": "cin",
        "company_name": "company_name",
        "llp_name": "company_name",
        "company_status": "company_status",
        "llp_status": "company_status",
        "roc": "roc",
        "roc_code": "roc",
        "registration_number": "registration_number",
        "principal_business_activity_code": "principal_business_activity_code",
        "principal_business_activity_description": "principal_business_activity_description",
        "principal_business_acitivity_code": "principal_business_activity_code",
        "principal_business_acitivity_description": "principal_business_activity_description",
        "number_of_designated_partners": "number_of_designated_partners",
        "number_of_partners": "number_of_partners",
        "date_of_incorporation": "date_of_incorporation",
        "age_of_company": "age_of_company",
        "total_obligation_of_contribution": "total_obligation_of_contribution",
        "authorised_capital": "authorised_capital",
        "authorized_capital": "authorised_capital",
        "paid_up_capital": "paid_up_capital",
        "previous_names": "previous_names",
        "previous_company_names": "previous_names",
        "previous_cins": "previous_cins",
        "previous_cin": "previous_cins",
        "email_id": "email",
        "email": "email",
        "website": "website",
        "registered_address": "address",
        "address": "address",
    }
    return mapping.get(key, key)


def create_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_NAME)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def create_tables(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS companies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cin TEXT UNIQUE,
            name TEXT,
            status TEXT,
            paid_up_capital TEXT,
            address TEXT,
            list_page INTEGER,
            detail_url TEXT,
            created_at TEXT,
            updated_at TEXT
        )
        """
    )
    columns = ",\n".join([f"{field} TEXT" for field in DETAIL_FIELDS])
    conn.execute(
        f"""
        CREATE TABLE IF NOT EXISTS company_details (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            {columns},
            scraped_at TEXT,
            UNIQUE(cin, source_url)
        )
        """
    )
    conn.commit()


def get_soup(url: str, retries: int = 3, delay: float = 2.0) -> Optional[BeautifulSoup]:
    for attempt in range(1, retries + 1):
        try:
            response = SESSION.get(url, headers=HEADERS, timeout=30)
            if response.status_code == 200 and response.text.strip():
                text = response.text.replace("\xa0", " ")
                lower_text = text.lower()
                if "just a moment" in lower_text or "attention required" in lower_text:
                    print("  Warning: captcha/cloudflare page may be blocking this request")
                return BeautifulSoup(text, "html.parser")
            print(f"  HTTP {response.status_code} for {url}")
        except requests.RequestException as exc:
            print(f"  Request error attempt {attempt}: {exc}")
        time.sleep(delay * attempt)
    return None


def extract_listing_rows(soup: BeautifulSoup, page: int) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    table = soup.find("table")
    if not table:
        return rows

    for tr in table.find_all("tr"):
        cells = [clean_text(td.get_text(" ")) for td in tr.find_all(["td", "th"])]
        if len(cells) < 2 or cells[0].lower() in {"cin", "llpin"}:
            continue

        link_tag = tr.find("a", href=True)
        detail_url = urljoin(BASE_URL, link_tag["href"]) if link_tag else ""

        # Common Zauba list columns: CIN, Name, Status, Paid Up Capital, Address
        rows.append(
            {
                "cin": cells[0] if len(cells) > 0 else "",
                "name": cells[1] if len(cells) > 1 else "",
                "status": cells[2] if len(cells) > 2 else "",
                "paid_up_capital": cells[3] if len(cells) > 3 else "",
                "address": cells[4] if len(cells) > 4 else "",
                "list_page": page,
                "detail_url": detail_url,
            }
        )
    return rows


def save_listing_row(conn: sqlite3.Connection, row: Dict[str, str]) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        """
        INSERT INTO companies
        (cin, name, status, paid_up_capital, address, list_page, detail_url, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(cin) DO UPDATE SET
            name=excluded.name,
            status=excluded.status,
            paid_up_capital=excluded.paid_up_capital,
            address=excluded.address,
            list_page=excluded.list_page,
            detail_url=excluded.detail_url,
            updated_at=excluded.updated_at
        """,
        (
            row.get("cin", ""),
            row.get("name", ""),
            row.get("status", ""),
            row.get("paid_up_capital", ""),
            row.get("address", ""),
            row.get("list_page", 0),
            row.get("detail_url", ""),
            now,
            now,
        ),
    )


def extract_key_value_tables(soup: BeautifulSoup) -> Dict[str, str]:
    data: Dict[str, str] = {}
    for tr in soup.find_all("tr"):
        cells = tr.find_all(["td", "th"])
        if len(cells) >= 2:
            key = normalize_key(cells[0].get_text(" "))
            value = clean_text(cells[1].get_text(" "))
            if not key or not value or len(key) >= 80:
                continue
            normalized_value = normalize_key(value)
            if key in {
                "cin",
                "llpin",
                "llp_identification_number",
                "company_name",
                "llp_name",
                "company_status",
                "llp_status",
                "roc",
                "roc_code",
                "registration_number",
                "principal_business_activity_code",
                "principal_business_activity_description",
                "number_of_designated_partners",
                "number_of_partners",
                "date_of_incorporation",
                "age_of_company",
                "total_obligation_of_contribution",
                "authorised_capital",
                "paid_up_capital",
                "previous_names",
                "previous_company_names",
                "previous_cins",
                "previous_cin",
                "email",
                "email_id",
                "website",
                "registered_address",
                "address",
            } and normalized_value in {
                "cin",
                "llpin",
                "llp_identification_number",
                "company_name",
                "llp_name",
                "company_status",
                "llp_status",
                "roc",
                "roc_code",
                "registration_number",
                "principal_business_activity_code",
                "principal_business_activity_description",
                "number_of_designated_partners",
                "number_of_partners",
                "date_of_incorporation",
                "age_of_company",
                "total_obligation_of_contribution",
                "authorised_capital",
                "paid_up_capital",
                "previous_names",
                "previous_company_names",
                "previous_cins",
                "previous_cin",
                "email",
                "email_id",
                "website",
                "registered_address",
                "address",
            }:
                continue
            data[key] = value
    return data


def extract_directors(soup: BeautifulSoup) -> str:
    names = []
    heading_words = ["director", "designated partner", "partner", "key managerial personnel", "kmp"]
    skip_phrases = [
        "no current directors found",
        "no past directors found",
        "no current partners found",
        "no past partners found",
        "no directors found",
        "no partners found",
        "no kmp found",
    ]
    skip_prefixes = ("din", "name", "director", "designation", "appointment", "cessation", "sr.", "s. no", "s.no", "sr no")

    def is_director_table(table: BeautifulSoup) -> bool:
        table_text = table.get_text(" ").lower()
        if "number of partners" in table_text and "current directors" not in table_text and "past directors" not in table_text:
            return False
        caption = table.caption.get_text(" ").lower() if table.caption else ""
        if any(word in caption for word in heading_words):
            return True
        header_text = " ".join([clean_text(th.get_text(" ")).lower() for th in table.find_all("th")])
        if any(word in header_text for word in heading_words):
            return True
        if "current directors" in table_text or "past directors" in table_text or "key managerial personnel" in table_text:
            return True
        return False

    for table in soup.find_all("table"):
        if not is_director_table(table):
            continue
        for tr in table.find_all("tr"):
            cells = [clean_text(td.get_text(" ")) for td in tr.find_all(["td", "th"])]
            joined = " | ".join([c for c in cells if c])
            lower_joined = joined.lower()
            if not joined:
                continue
            if any(lower_joined.startswith(prefix) for prefix in skip_prefixes):
                continue
            if any(phrase in lower_joined for phrase in skip_phrases):
                continue
            names.append(joined)
    return "; ".join(dict.fromkeys(names))


def extract_contact_details(soup: BeautifulSoup) -> Dict[str, str]:
    text = soup.get_text(" ")
    email_match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", text)
    website_match = re.search(r"https?://[^\s'\"]+|www\.[^\s'\"]+", text)
    if not email_match:
        mailto = soup.select_one("a[href^='mailto:']")
        if mailto:
            email_match = re.search(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", mailto["href"])
    if not website_match:
        link = soup.find("a", href=re.compile(r"^https?://"))
        if link:
            website_match = re.search(r"https?://[^\s'\"]+", link["href"])
    return {
        "email": email_match.group(0) if email_match else "",
        "website": website_match.group(0) if website_match else "",
    }


def extract_company_details(url: str, fallback: Dict[str, str]) -> Dict[str, str]:
    result = {field: "" for field in DETAIL_FIELDS}
    result.update(
        {
            "cin": fallback.get("cin", ""),
            "company_name": fallback.get("name", ""),
            "company_status": fallback.get("status", ""),
            "paid_up_capital": fallback.get("paid_up_capital", ""),
            "address": fallback.get("address", ""),
            "source_url": url,
        }
    )
    if not url:
        return result

    soup = get_soup(url)
    if not soup:
        return result

    kv = extract_key_value_tables(soup)
    for key, value in kv.items():
        if key in result and value:
            result[key] = value

    contact = extract_contact_details(soup)
    if contact["email"] and not result.get("email"):
        result["email"] = contact["email"]
    if contact["website"] and not result.get("website"):
        result["website"] = contact["website"]

    directors = extract_directors(soup)
    if directors:
        result["directors"] = directors

    return result


def save_company_details(conn: sqlite3.Connection, data: Dict[str, str]) -> None:
    fields = DETAIL_FIELDS + ["scraped_at"]
    values = [data.get(field, "") for field in DETAIL_FIELDS] + [datetime.now().isoformat(timespec="seconds")]
    placeholders = ",".join(["?"] * len(fields))
    update_fields = ", ".join([f"{field}=excluded.{field}" for field in fields if field not in {"cin", "source_url"}])
    conn.execute(
        f"""
        INSERT INTO company_details ({','.join(fields)})
        VALUES ({placeholders})
        ON CONFLICT(cin, source_url) DO UPDATE SET {update_fields}
        """,
        values,
    )


def export_csv(conn: sqlite3.Connection, csv_path: str = CSV_NAME) -> None:
    query = """
        SELECT
            c.cin AS Listing_CIN,
            c.name AS Listing_Name,
            c.status AS Listing_Status,
            c.paid_up_capital AS Listing_Paid_Up_Capital,
            c.address AS Listing_Address,
            c.list_page AS List_Page,
            d.roc AS ROC,
            d.cin AS CIN,
            d.company_name AS Company_Name,
            d.company_status AS Company_Status,
            d.principal_business_activity_code AS Principal_Business_Activity_Code,
            d.principal_business_activity_description AS Principal_Business_Activity_Description,
            d.number_of_designated_partners AS Number_of_Designated_Partners,
            d.number_of_partners AS Number_of_Partners,
            d.date_of_incorporation AS Date_of_Incorporation,
            d.age_of_company AS Age_of_Company,
            d.total_obligation_of_contribution AS Total_Obligation_of_Contribution,
            d.authorised_capital AS Authorised_Capital,
            d.paid_up_capital AS Paid_Up_Capital,
            d.previous_names AS Previous_Names,
            d.previous_cins AS Previous_CINs,
            d.directors AS Directors,
            d.email AS Email,
            d.website AS Website,
            d.address AS Address,
            d.source_url AS Source_URL,
            d.scraped_at AS Scraped_At
        FROM companies c
        LEFT JOIN company_details d ON c.cin = d.cin
        ORDER BY c.id
    """
    cursor = conn.execute(query)
    headers = [description[0] for description in cursor.description]
    rows = cursor.fetchall()

    with open(csv_path, "w", newline="", encoding="utf-8-sig") as file:
        writer = csv.writer(file)
        writer.writerow(headers)
        writer.writerows(rows)

    print(f"\nCSV exported: {csv_path}")


def scrape_pages(start_page: int, end_page: int, delay: float = 2.0, csv_path: str = CSV_NAME) -> None:
    conn = create_connection()
    create_tables(conn)

    try:
        for page in range(start_page, end_page + 1):
            list_url = LIST_URL.format(page=page)
            print(f"\nPage {page}: {list_url}")
            soup = get_soup(list_url)
            if not soup:
                print("  Skipped page: could not load")
                continue

            rows = extract_listing_rows(soup, page)
            print(f"  Found {len(rows)} companies")

            for index, row in enumerate(rows, start=1):
                save_listing_row(conn, row)
                conn.commit()
                print(f"  [{index}/{len(rows)}] {row.get('cin')} | {row.get('name')}")

                details = extract_company_details(row.get("detail_url", ""), row)
                save_company_details(conn, details)
                conn.commit()
                time.sleep(delay)

            export_csv(conn, csv_path)
            time.sleep(delay)
    finally:
        export_csv(conn, csv_path)
        conn.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="ZaubaCorp scraper and CSV exporter")
    parser.add_argument("--start", type=int, help="Start page number for scraping")
    parser.add_argument("--end", type=int, help="End page number for scraping")
    parser.add_argument("--export-only", action="store_true", help="Export CSV from the existing database without scraping")
    parser.add_argument("--csv", default=CSV_NAME, help="Output CSV filename")
    parser.add_argument("--delay", type=float, default=2.0, help="Delay in seconds between requests")

    args = parser.parse_args()

    try:
        if args.export_only:
            if not os.path.exists(DB_NAME):
                raise FileNotFoundError(f"Database not found: {DB_NAME}")
            conn = create_connection()
            try:
                export_csv(conn, args.csv)
            finally:
                conn.close()
            return

        if args.start is not None or args.end is not None:
            if args.start is None or args.end is None:
                raise ValueError("Both --start and --end are required for scraping.")
            if args.start <= 0 or args.end < args.start:
                raise ValueError("End page must be greater than or equal to start page, and start must be positive.")
            scrape_pages(args.start, args.end, delay=args.delay, csv_path=args.csv)
            return

        start = int(input("Enter start page number: ").strip())
        end = int(input("Enter end page number: ").strip())
        if start <= 0 or end < start:
            raise ValueError("End page must be greater than or equal to start page, and start must be positive.")
        scrape_pages(start, end, delay=args.delay, csv_path=args.csv)
    except KeyboardInterrupt:
        print("\nStopped by user.")
    except Exception as exc:
        print(f"Error: {exc}")


if __name__ == "__main__":
    main()
