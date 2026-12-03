"""
Tea auction prices — Colombo Tea Auction weekly averages.

Source: Forbes & Walker Tea Brokers' "Weekly Tea Auction Quantities &
Averages" yearly PDFs (figures sourced from the Sri Lanka Tea Board).
https://www.forbestea.com/statistics-weekly-tea-auction-quantities-&-averages

Each PDF row looks like:
  07-JAN-2026 843 810 3,099 4,752 1145.14 994.84 1243.94 1183.95
  = sale date | qty ('000 kg) High, Medium, Low, Total | avg Rs/kg High, Medium, Low, Total

The PDFs are real text (not scans), so no OCR is needed. Every run
re-reads all yearly PDFs listed on the page (only a few files), so
corrections the publisher makes are picked up automatically.
"""
import io
import json
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import pdfplumber
from html import unescape
import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "data" / "tea.json"
INDEX_URL = "https://www.forbestea.com/statistics-weekly-tea-auction-quantities-&-averages"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept": "text/html,application/pdf,*/*",
}
MONTHS = {m: i for i, m in enumerate(
    ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"], 1)}
SEGMENTS = ["High Grown", "Medium Grown", "Low Grown", "Total"]

NUM = r"([\d,]+(?:\.\d+)?)"
ROW_RE = re.compile(
    r"(\d{1,2})\s*-\s*([A-Za-z]{3,5})\s*-\s*(\d{4})"   # 07-JAN-2026 (also 03-JUNE-2026)
    + r"\s+" + r"\s+".join([NUM] * 8)
)


def find_pdf_links():
    html = requests.get(INDEX_URL, headers=HEADERS, timeout=60).text
    links = set()
    for href in re.findall(r'href="([^"]+\.pdf)"', html, re.IGNORECASE):
                full = urljoin(INDEX_URL, unescape(href))
        if "weekly" in full.lower() and "average" in full.lower():
            links.add(full)
    return sorted(links)


def year_of(url):
    m = re.findall(r"(20\d\d)", requests.utils.unquote(url))
    return int(m[0]) if m else None


def pdf_text(content):
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        return "\n".join((p.extract_text() or "") for p in pdf.pages)


def parse(text, doc_year):
    # Fix rows the PDF splits across lines, e.g. "10\n-JUN-2026 ..."
    text = re.sub(r"(\b\d{1,2})\s*\n\s*(-[A-Za-z]{3,5}-)", r"\1\2", text)
    rows = []
    for m in ROW_RE.finditer(text):
        day, mon, yr = int(m.group(1)), m.group(2).upper()[:3], int(m.group(3))
        if mon not in MONTHS:
            continue
        # The publisher occasionally typos the year (e.g. 01-JUL-2027 in the
        # 2026 file) — trust the file's own year instead.
        if doc_year and yr != doc_year:
            yr = doc_year
        try:
            d = date(yr, MONTHS[mon], day)
        except ValueError:
            continue
        nums = [float(m.group(i).replace(",", "")) for i in range(4, 12)]
        qty, avg = nums[:4], nums[4:]
        # Sanity: tea averages are hundreds-to-low-thousands Rs/kg
        if not all(100 <= a <= 5000 for a in avg):
            continue
        rows.append({
            "date": d.isoformat(),
            "prices": dict(zip(SEGMENTS, avg)),
            "volumes": dict(zip(SEGMENTS, qty)),
        })
    return rows


def main():
    links = find_pdf_links()
    print(f"Found {len(links)} yearly PDFs")
    if not links:
        print("No PDF links found — page layout may have changed.")
        sys.exit(1)

    by_date = {}
    if OUT.exists():
        for e in json.loads(OUT.read_text()).get("entries", []):
            by_date[e["date"]] = e

    for url in links:
        try:
            r = requests.get(url, headers=HEADERS, timeout=120)
            r.raise_for_status()
            rows = parse(pdf_text(r.content), year_of(url))
        except Exception as e:
            print(f"  {url}: failed ({e})")
            continue
        print(f"  {url.rsplit('/', 1)[-1]}: {len(rows)} sales")
        for row in rows:
            by_date[row["date"]] = row

    entries = sorted(by_date.values(), key=lambda e: e["date"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "source": "Forbes & Walker Tea Brokers — Weekly Tea Auction Quantities & Averages (Sri Lanka Tea Board data)",
        "source_url": INDEX_URL,
        "price_unit": "Rs/kg",
        "volume_unit": "'000 kg",
        "updated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "entries": entries,
    }, indent=1))
    print(f"Saved {len(entries)} tea auctions to {OUT}")


if __name__ == "__main__":
    main()
