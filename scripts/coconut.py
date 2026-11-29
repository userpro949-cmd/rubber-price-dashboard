"""
Coconut prices — Coconut Development Authority (CDA), Sri Lanka.

Source: CDA "Local Market" page, which links a PDF price bulletin for
(almost) every working day under "MARKET DETAILS - <year>":
https://www.cda.gov.lk/web/index.php?option=com_content&view=article&id=16&lang=en

Each bulletin carries:
  B  CDA Colombo Coconut Auction <auction date>
     Average Price (Ex-Husked Nuts) (Rs./1,000 Nuts)  113,070.13
     Nuts Offered 600,346 / Nuts Traded 316,637
  plus related prices: copra, coconut oil, desiccated coconut, farm-gate,
  wholesale/retail fresh nuts.

The auction is weekly, but the bulletin is daily and repeats the latest
auction until the next one, so auction rows are de-duplicated by auction
date. File names on the CDA site are inconsistent, so links are always read
from the page rather than guessed. Already-processed PDFs are remembered in
the JSON so daily runs only download new bulletins.
"""
import io
import json
import re
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urljoin

import pdfplumber
import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "data" / "coconut.json"
INDEX_URL = "https://www.cda.gov.lk/web/index.php?option=com_content&view=article&id=16&lang=en"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept": "text/html,application/pdf,*/*",
    "Accept-Language": "en-US,en;q=0.9",
}

DATE_RE = r"(\d{1,2})\s*[.\-/]\s*(\d{1,2})\s*[.\-/]\s*(\d{4})"
NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")
RANGE = r"([\d,]+(?:\.\d+)?)\s*-\s*([\d,]+(?:\.\d+)?)"


def to_date(d, m, y):
    try:
        return date(int(y), int(m), int(d)).isoformat()
    except ValueError:
        return None


def num(s):
    return float(s.replace(",", ""))


def mid_range(pattern, text, lo, hi):
    """Midpoint of a 'a - b' price range following `pattern`, sanity-bounded."""
    m = re.search(pattern + r"[^\d\n]*?" + RANGE, text, re.IGNORECASE)
    if not m:
        return None
    a, b = num(m.group(1)), num(m.group(2))
    if not (lo <= a <= hi and lo <= b <= hi):
        return None
    return round((a + b) / 2, 2)


def parse_bulletin(text):
    flat = re.sub(r"[ \t]+", " ", text)
    out = {"bulletin_date": None, "auction": None, "products": {}}

    m = re.search(r"declared\s+on\s+" + DATE_RE, flat, re.IGNORECASE)
    if m:
        out["bulletin_date"] = to_date(*m.groups())

    # --- Auction block: everything between the auction header and "Next Auction"
    m = re.search(r"Coconut\s+Auction\s+" + DATE_RE + r"(.*?)(Next\s+Auction|Farm[\s-]*Gate|\bC\b)",
                  flat, re.IGNORECASE | re.DOTALL)
    if m:
        a_date = to_date(m.group(1), m.group(2), m.group(3))
        block = re.sub(r"\(Rs\./\s*1,000\s*Nuts\)", " ", m.group(4), flags=re.IGNORECASE)
        nums = [num(x) for x in NUM_RE.findall(block)]
        # In order: average price, nuts offered, nuts traded. (Older bulletins
        # put these on shifted lines, but the order is always the same.)
        if a_date and nums and 20_000 <= nums[0] <= 500_000:
            auction = {"date": a_date, "avg_per_1000": nums[0]}
            if len(nums) > 1 and nums[1] >= 1_000:
                auction["offered"] = nums[1]
            if len(nums) > 2 and nums[2] >= 1_000:
                auction["traded"] = nums[2]
            out["auction"] = auction

    p = out["products"]
    p["Wholesale large nut (Rs/nut)"] = mid_range(r"Large\s+Size\s*\(Rs\./Nut\)", flat, 20, 1000)
    p["Farm-gate Kurunegala (Rs/1,000 nuts)"] = mid_range(r"Kurunegala", flat, 10_000, 500_000)
    p["Copra (Rs/250kg)"] = mid_range(r"COPRA\s*\(Rs\./250\s*Kg\)", flat, 10_000, 500_000)
    p["Coconut oil wholesale (Rs/MT)"] = mid_range(
        r"Coconut\s+Oil\s*-\s*Local\s+Wholesale\s+Price\s*\(Rs\./MT\)", flat, 100_000, 3_000_000)
    p["Desiccated coconut fine (Rs/kg)"] = mid_range(r"Fine\s*\(Sri\s+Lanka\s*-\s*Domestic\)\s*\(Rs\./Kg\)", flat, 100, 5000)
    p["Desiccated coconut medium (Rs/kg)"] = mid_range(r"Medium\s*\(Sri\s+Lanka\s*-\s*Domestic\)\s*\(Rs\./Kg\)", flat, 100, 5000)
    out["products"] = {k: v for k, v in p.items() if v is not None}
    return out


def find_pdf_links():
    html = requests.get(INDEX_URL, headers=HEADERS, timeout=60).text
    links = []
    for href in re.findall(r'href="([^"]+\.pdf)"', html, re.IGNORECASE):
        if "MARKET_DETAILS" in href.upper():
            full = urljoin(INDEX_URL, href.replace("&amp;", "&"))
            if full not in links:
                links.append(full)
    return links


def main():
    data = json.loads(OUT.read_text()) if OUT.exists() else {}
    auctions = {a["date"]: a for a in data.get("auctions", [])}
    bulletins = {b["date"]: b for b in data.get("bulletins", [])}
    processed = set(data.get("processed", []))

    links = find_pdf_links()
    print(f"Found {len(links)} bulletin PDFs on the CDA page")
    if not links:
        print("No bulletin links found — the CDA page may be down or its layout changed.")
        sys.exit(1)

    new = [u for u in links if u not in processed]
    print(f"{len(new)} not processed yet")
    failed = 0
    for i, url in enumerate(new, 1):
        try:
            r = requests.get(url, headers=HEADERS, timeout=60)
            r.raise_for_status()
            with pdfplumber.open(io.BytesIO(r.content)) as pdf:
                text = "\n".join((pg.extract_text() or "") for pg in pdf.pages)
            parsed = parse_bulletin(text)
        except Exception as e:
            print(f"  [{i}/{len(new)}] {url}: failed ({e})")
            failed += 1
            continue

        if parsed["auction"]:
            auctions[parsed["auction"]["date"]] = parsed["auction"]
        if parsed["bulletin_date"] and parsed["products"]:
            bulletins[parsed["bulletin_date"]] = {"date": parsed["bulletin_date"],
                                                  "values": parsed["products"]}
        if parsed["auction"] or parsed["products"]:
            processed.add(url)   # unparseable files get retried next run
        print(f"  [{i}/{len(new)}] {parsed['bulletin_date']} auction="
              f"{parsed['auction']['date'] if parsed['auction'] else '-'} "
              f"products={len(parsed['products'])}")
        time.sleep(0.3)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "source": "Coconut Development Authority (CDA), Sri Lanka — daily price bulletin",
        "source_url": INDEX_URL,
        "updated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "auctions": sorted(auctions.values(), key=lambda a: a["date"]),
        "bulletins": sorted(bulletins.values(), key=lambda b: b["date"]),
        "processed": sorted(processed),
    }, indent=1))
    print(f"Saved {len(auctions)} auctions, {len(bulletins)} bulletins ({failed} failed downloads)")


if __name__ == "__main__":
    main()
