"""
utils/fetch_scoring_games.py

Menarik data game dengan poin individu tinggi (musim reguler, 1946-47 sampai sekarang)
dan menyimpannya ke data/raw/player_games_40plus.csv

Jalankan dari root project:
    python utils/fetch_scoring_games.py            # fetch (lanjut dari cache kalau terputus)
    python utils/fetch_scoring_games.py --force    # hapus cache dan ambil ulang semua
"""
import argparse
import shutil
import time
from pathlib import Path

import pandas as pd
from nba_api.stats.endpoints import leaguegamelog

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
CACHE_DIR = RAW_DIR / "_cache_scoring"
OUT_FILE = RAW_DIR / "player_games_40plus.csv"

MIN_PTS = 40          # simpan game >= 40 poin
START_YEAR = 1946     # musim 1946-47
END_YEAR = 2026       # musim 2026-27 (sedang berjalan)

KEEP_COLS = [
    "SEASON", "PLAYER_ID", "PLAYER_NAME", "TEAM_ID", "TEAM_ABBREVIATION",
    "TEAM_NAME", "GAME_ID", "GAME_DATE", "MATCHUP", "WL",
    "MIN", "FGM", "FGA", "FG3M", "FTM", "FTA", "REB", "AST", "PTS",
]


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def season_label(year):
    return f"{year}-{str(year + 1)[-2:]}"


def fetch_season(season, min_pts=MIN_PTS, retries=3):
    """Ambil log semua pemain pada satu musim, simpan hanya game >= min_pts."""
    for attempt in range(1, retries + 1):
        try:
            df = leaguegamelog.LeagueGameLog(
                season=season,
                player_or_team_abbreviation="P",        # P = per pemain
                season_type_all_star="Regular Season",
                timeout=60,
            ).get_data_frames()[0]
            df["SEASON"] = season
            df = df[df["PTS"] >= min_pts]
            return df[[c for c in KEEP_COLS if c in df.columns]].copy()
        except Exception as e:
            log(f"   ⚠ {season} gagal (percobaan {attempt}/{retries}): {type(e).__name__}")
            time.sleep(5 * attempt)
    log(f"   ✗ {season} dilewati")
    return None


def fetch_all(start=START_YEAR, end=END_YEAR):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    years = list(range(start, end + 1))
    frames, failed = [], []
    t0 = time.time()

    log(f"=== Mengambil {len(years)} musim ({season_label(start)} sampai {season_label(end)}) ===")
    for i, y in enumerate(years, start=1):
        season = season_label(y)
        cache = CACHE_DIR / f"{season}.csv"

        if cache.exists():
            df = pd.read_csv(cache)
            log(f"[{i}/{len(years)}] {season}: dari cache ({len(df)} game)")
        else:
            log(f"[{i}/{len(years)}] {season}: mengambil dari NBA.com ...")
            df = fetch_season(season)
            if df is None:
                failed.append(season)
                continue
            df.to_csv(cache, index=False)
            log(f"   ✓ {len(df)} game dengan {MIN_PTS}+ poin")
            time.sleep(1.5)                               # jeda supaya tidak kena rate limit

        frames.append(df)

    log(f"Selesai dalam {time.time() - t0:.0f} detik "
        f"({len(frames)}/{len(years)} musim berhasil)")
    if failed:
        log(f"⚠ Musim gagal: {', '.join(failed)}. Jalankan ulang script untuk mencoba lagi.")
    return pd.concat(frames, ignore_index=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true",
                        help="hapus cache dan ambil ulang semua musim")
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if args.force and CACHE_DIR.exists():
        shutil.rmtree(CACHE_DIR)
        log("🗑 Cache dihapus")

    df = fetch_all()
    df.to_csv(OUT_FILE, index=False)
    log(f"Disimpan: {OUT_FILE} ({len(df)} baris, {len(df.columns)} kolom)")


if __name__ == "__main__":
    main()