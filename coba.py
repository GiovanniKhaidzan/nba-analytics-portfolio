#!/usr/bin/env python3
"""
Scraper tabel NBA Salary Cap dari Spotrac -> CSV

Cara pakai:
    pip install requests pandas lxml beautifulsoup4
    python spotrac_nba_cap_scraper.py

Opsi:
    python spotrac_nba_cap_scraper.py --url https://www.spotrac.com/nba/cap
    python spotrac_nba_cap_scraper.py --html halaman_tersimpan.html   # pakai file HTML hasil Ctrl+S
    python spotrac_nba_cap_scraper.py --browser                       # pakai Playwright jika diblokir

Mode --browser butuh:
    pip install playwright
    playwright install chromium

Catatan: cek Terms of Service Spotrac sebelum memakai data untuk keperluan komersial.
"""
import argparse
import re
import sys
from io import StringIO
from pathlib import Path

import pandas as pd
import requests
from bs4 import BeautifulSoup

DEFAULT_URL = "https://www.spotrac.com/nba/cap"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Referer": "https://www.spotrac.com/nba/",
}


def fetch_with_requests(url: str) -> str:
    resp = requests.get(url, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    return resp.text


def fetch_with_browser(url: str) -> str:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sys.exit("Playwright belum terpasang. Jalankan: pip install playwright && playwright install chromium")
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(user_agent=HEADERS["User-Agent"])
        page.goto(url, wait_until="networkidle", timeout=60000)
        html = page.content()
        browser.close()
    return html


def clean_columns(df: pd.DataFrame) -> pd.DataFrame:
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [
            " ".join(str(c) for c in col if not str(c).startswith("Unnamed")).strip()
            for col in df.columns
        ]
    df.columns = [re.sub(r"\s+", " ", str(c)).strip() for c in df.columns]
    return df


def extract_tables(html: str) -> list:
    soup = BeautifulSoup(html, "lxml")
    tables = []
    for t in soup.find_all("table"):
        try:
            df = pd.read_html(StringIO(str(t)))[0]
        except ValueError:
            continue
        df = clean_columns(df)
        # tambahkan link tim (slug) kalau ada kolom nama tim
        links = []
        for tr in t.find_all("tr"):
            a = tr.find("a", href=re.compile(r"/nba/[^/]+/?"))
            links.append(a["href"] if a else None)
        body_links = [l for l in links if l]
        if len(body_links) == len(df):
            df["link"] = body_links
        tables.append(df)
    return tables


def main():
    ap = argparse.ArgumentParser(description="Scrape tabel NBA cap dari Spotrac ke CSV")
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--html", help="Pakai file HTML lokal (hasil Ctrl+S) alih-alih mengunduh")
    ap.add_argument("--browser", action="store_true", help="Pakai Playwright (browser sungguhan)")
    ap.add_argument("--out", default="spotrac_nba_cap", help="Awalan nama file output")
    args = ap.parse_args()

    if args.html:
        html = Path(args.html).read_text(encoding="utf-8", errors="ignore")
    elif args.browser:
        html = fetch_with_browser(args.url)
    else:
        try:
            html = fetch_with_requests(args.url)
        except requests.HTTPError as e:
            print(f"Request biasa ditolak ({e}). Coba lagi dengan: --browser", file=sys.stderr)
            sys.exit(1)

    tables = extract_tables(html)
    if not tables:
        sys.exit("Tidak ada tabel ditemukan. Halaman mungkin dimuat lewat JavaScript; coba --browser.")

    # tabel terbesar dianggap tabel utama (30 tim)
    tables.sort(key=len, reverse=True)
    main_df = tables[0]
    main_path = f"{args.out}.csv"
    main_df.to_csv(main_path, index=False, encoding="utf-8-sig")
    print(f"Tabel utama: {len(main_df)} baris, {len(main_df.columns)} kolom -> {main_path}")

    for i, df in enumerate(tables[1:], start=2):
        path = f"{args.out}_tabel{i}.csv"
        df.to_csv(path, index=False, encoding="utf-8-sig")
        print(f"Tabel {i}: {len(df)} baris -> {path}")


if __name__ == "__main__":
    main()