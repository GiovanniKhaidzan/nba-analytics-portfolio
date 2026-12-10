"""
utils/fetch_draft.py

Mengambil riwayat NBA Draft tahun 1990 sampai 2025 dari nba_api
(endpoint DraftHistory) dan menyimpannya ke data/raw/draft_1990_2025.csv.

Jalankan dari root project:
    python utils/fetch_draft.py            # fetch (lanjut dari cache per tahun kalau terputus)
    python utils/fetch_draft.py --force    # hapus cache dan ambil ulang semua tahun
"""
import argparse
import shutil
import time
from pathlib import Path

import pandas as pd
from nba_api.stats.endpoints import drafthistory

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
CACHE_DIR = RAW_DIR / "_cache_draft"
OUT_FILE = RAW_DIR / "draft_1990_2025.csv"

START_YEAR = 1990
END_YEAR = 2025
RETRIES = 3
REQUEST_DELAY = 1.5
TIMEOUT = 60


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def fetch_year(year: int) -> pd.DataFrame:
    """Ambil data draft satu tahun dengan retry hingga RETRIES kali."""
    for attempt in range(1, RETRIES + 1):
        try:
            df = drafthistory.DraftHistory(
                season_year_nullable=str(year),
                timeout=TIMEOUT,
            ).get_data_frames()[0]
            return df
        except Exception as e:
            log(f"   ⚠ Tahun {year} gagal (percobaan {attempt}/{RETRIES}): {type(e).__name__}: {e}")
            if attempt == RETRIES:
                raise RuntimeError(f"Gagal mengambil DraftHistory tahun {year}") from e
            time.sleep(REQUEST_DELAY * attempt)
    return pd.DataFrame()


def normalize_draft_df(raw_df: pd.DataFrame, year: int) -> pd.DataFrame:
    """Ambil dan rapikan kolom utama hasil DraftHistory."""
    team_city = raw_df["TEAM_CITY"].fillna("").astype(str).str.strip()
    team_name = raw_df["TEAM_NAME"].fillna("").astype(str).str.strip()
    full_team = (team_city + " " + team_name).str.strip()

    out = pd.DataFrame({
        "PLAYER_ID": pd.to_numeric(raw_df["PERSON_ID"], errors="coerce").astype("Int64"),
        "PLAYER_NAME": raw_df["PLAYER_NAME"].astype(str).str.strip(),
        "DRAFT_YEAR": pd.to_numeric(raw_df["SEASON"], errors="coerce").fillna(year).astype(int),
        "ROUND_NUMBER": pd.to_numeric(raw_df["ROUND_NUMBER"], errors="coerce").astype("Int64"),
        "ROUND_PICK": pd.to_numeric(raw_df["ROUND_PICK"], errors="coerce").astype("Int64"),
        "OVERALL_PICK": pd.to_numeric(raw_df["OVERALL_PICK"], errors="coerce").astype("Int64"),
        "TEAM_ID": pd.to_numeric(raw_df["TEAM_ID"], errors="coerce").astype("Int64"),
        "TEAM_ABBREVIATION": raw_df["TEAM_ABBREVIATION"].fillna("").astype(str).str.strip(),
        "TEAM_NAME": full_team,
        "ORGANIZATION": raw_df["ORGANIZATION"].fillna("").astype(str).str.strip(),
        "ORGANIZATION_TYPE": raw_df["ORGANIZATION_TYPE"].fillna("").astype(str).str.strip(),
    })
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Ambil data NBA Draft 1990-2025 via nba_api.")
    parser.add_argument("--force", action="store_true", help="hapus cache dan ambil ulang semua tahun")
    parser.add_argument("--limit", type=int, default=None, help="batasi jumlah tahun untuk uji coba")
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if args.force and CACHE_DIR.exists():
        shutil.rmtree(CACHE_DIR)
        log("🗑 Cache draft dihapus")
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    years = list(range(START_YEAR, END_YEAR + 1))
    if args.limit is not None:
        years = years[: args.limit]

    total = len(years)
    frames: list[pd.DataFrame] = []
    printed_cols = False
    t0 = time.time()

    log(f"=== Mengambil NBA Draft {years[0]}-{years[-1]} ({total} tahun) ===")
    for i, year in enumerate(years, start=1):
        cache_path = CACHE_DIR / f"{year}.csv"
        if cache_path.exists() and not args.force:
            df = pd.read_csv(cache_path)
            log(f"[{i}/{total}] Draft {year}: dari cache ({len(df)} pemain)")
        else:
            log(f"[{i}/{total}] Draft {year}: mengambil dari NBA.com Stats ...")
            raw_df = fetch_year(year)
            if not printed_cols:
                log(f"   Kolom asli DraftHistory ({len(raw_df.columns)} kolom): {list(raw_df.columns)}")
                printed_cols = True
            df = normalize_draft_df(raw_df, year)
            df.to_csv(cache_path, index=False)
            log(f"   ✓ {len(df)} pemain disimpan ke cache")
            if i < total:
                time.sleep(REQUEST_DELAY)
        frames.append(df)

    combined = pd.concat(frames, ignore_index=True)
    combined = combined.sort_values(["DRAFT_YEAR", "OVERALL_PICK", "PLAYER_ID"]).reset_index(drop=True)
    combined.to_csv(OUT_FILE, index=False)

    dup_count = int(combined["PLAYER_ID"].duplicated().sum())
    null_id_count = int(combined["PLAYER_ID"].isna().sum() + (combined["PLAYER_ID"] == 0).sum())
    log(f"💾 Disimpan: {OUT_FILE} ({len(combined)} baris, selesai dalam {time.time() - t0:.1f} detik)")
    log(f"   Pengecekan ID: {combined['PLAYER_ID'].nunique()} ID unik, {dup_count} ID ganda, {null_id_count} ID kosong/0")

    counts_per_year = combined.groupby("DRAFT_YEAR")["PLAYER_ID"].count()
    log("   Jumlah pemain per tahun draft:")
    for yr, cnt in counts_per_year.items():
        print(f"      {yr}: {cnt} pemain", flush=True)


if __name__ == "__main__":
    main()
