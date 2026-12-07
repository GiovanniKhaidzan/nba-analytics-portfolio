"""
utils/fetch_logos.py

Mengunduh logo PNG 30 tim NBA ke data/raw/logos/{ABBR}.png.
Mengutamakan sumber PNG dari ESPN CDN (siap pakai untuk matplotlib OffsetImage
tanpa library SVG tambahan seperti cairosvg di Windows).

Jalankan dari root project:
    python utils/fetch_logos.py            # lewati logo yang sudah ada
    python utils/fetch_logos.py --refresh  # unduh ulang semua logo
"""
import argparse
import io
import time
from pathlib import Path

import requests
from nba_api.stats.static import teams as static_teams
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
LOGOS_DIR = ROOT / "data" / "raw" / "logos"

RETRIES = 3
REQUEST_DELAY = 1.5
TIMEOUT = 30

# Kode ESPN yang berbeda dari singkatan resmi NBA
ESPN_CODE_OVERRIDES = {
    "GSW": "gs",
    "SAS": "sa",
    "NOP": "no",
    "NYK": "ny",
    "UTA": "utah",
    "WAS": "wsh",
}

ESPN_LOGO_URL = "https://a.espncdn.com/i/teamlogos/nba/500/{code}.png"
NBA_SVG_URL = "https://cdn.nba.com/logos/nba/{team_id}/global/L/logo.svg"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def espn_code(abbr: str) -> str:
    return ESPN_CODE_OVERRIDES.get(abbr, abbr.lower())


def download_png(url: str, label: str) -> bytes | None:
    """Unduh PNG dengan retry hingga RETRIES kali dan validasi isi gambar via Pillow."""
    for attempt in range(1, RETRIES + 1):
        try:
            resp = requests.get(url, timeout=TIMEOUT)
            resp.raise_for_status()
            img = Image.open(io.BytesIO(resp.content))
            img.verify()
            return resp.content
        except Exception as e:
            log(f"   ⚠ {label} gagal (percobaan {attempt}/{RETRIES}): {type(e).__name__}: {e}")
            if attempt < RETRIES:
                time.sleep(REQUEST_DELAY * attempt)
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Unduh logo PNG 30 tim NBA.")
    parser.add_argument("--refresh", action="store_true", help="unduh ulang semua logo")
    args = parser.parse_args()

    LOGOS_DIR.mkdir(parents=True, exist_ok=True)
    all_teams = sorted(static_teams.get_teams(), key=lambda t: t["abbreviation"])
    total = len(all_teams)

    log(f"=== Mengunduh logo {total} tim NBA ke {LOGOS_DIR} ===")
    downloaded = 0
    skipped = 0
    failed = []

    for i, team in enumerate(all_teams, start=1):
        abbr = team["abbreviation"]
        full_name = team["full_name"]
        out_path = LOGOS_DIR / f"{abbr}.png"

        if out_path.exists() and not args.refresh:
            skipped += 1
            log(f"[{i}/{total}] ⏭ {abbr} ({full_name}) sudah ada, dilewati")
            continue

        code = espn_code(abbr)
        url = ESPN_LOGO_URL.format(code=code)
        log(f"[{i}/{total}] Mengunduh {abbr} ({full_name}) dari {url} ...")
        content = download_png(url, f"{abbr} ({full_name})")

        if content is not None:
            out_path.write_bytes(content)
            downloaded += 1
            log(f"   ✓ Disimpan: {out_path.name} ({len(content):,} byte)")
        else:
            # Cek ketersediaan fallback SVG hanya untuk informasi diagnostik
            svg_url = NBA_SVG_URL.format(team_id=team["id"])
            failed.append((abbr, full_name, url, svg_url))
            log(f"   ✗ Gagal mengunduh PNG untuk {abbr} ({full_name})")

        time.sleep(REQUEST_DELAY)

    log(f"Selesai: {downloaded} diunduh, {skipped} dilewati, {len(failed)} gagal.")
    if failed:
        log("⚠ Daftar tim yang gagal diunduh:")
        for abbr, full_name, url, svg_url in failed:
            log(f"   - {abbr} ({full_name}) | PNG: {url} | SVG ref: {svg_url}")


if __name__ == "__main__":
    main()
