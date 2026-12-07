"""
utils/fetch_standings.py

Mengambil klasemen (menang-kalah) NBA musim reguler 2026-27 dari nba_api
(endpoint leaguestandingsv3) dan menyimpannya ke data/raw/standings_2026_27.csv.

Jalankan dari root project:
    python utils/fetch_standings.py            # gunakan cache bila file sudah ada
    python utils/fetch_standings.py --refresh  # ambil ulang dari NBA.com Stats
"""
import argparse
import time
from pathlib import Path

import pandas as pd
from nba_api.stats.endpoints import leaguestandingsv3

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
OUT_FILE = RAW_DIR / "standings_2026_27.csv"

SEASON = "2026-27"
SEASON_TYPE = "Regular Season"
TIMEOUT = 60
RETRIES = 3
REQUEST_DELAY = 1.5


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def with_retry(fn, label: str, retries: int = RETRIES, wait: float = REQUEST_DELAY):
    """Jalankan fn(); jika gagal, coba ulang hingga `retries` kali."""
    for attempt in range(1, retries + 1):
        try:
            return fn()
        except Exception as e:
            log(f"   ⚠ {label} gagal (percobaan {attempt}/{retries}): {type(e).__name__}: {e}")
            if attempt == retries:
                raise RuntimeError(f"Gagal mengambil {label} setelah {retries} percobaan.") from e
            time.sleep(wait * attempt)


def fetch_standings(season: str = SEASON) -> pd.DataFrame:
    """Ambil klasemen musim reguler dari NBA Stats dan pilih kolom yang dibutuhkan."""
    log(f"Mengambil klasemen {season} ({SEASON_TYPE}) dari leaguestandingsv3 ...")

    def _call():
        endpoint = leaguestandingsv3.LeagueStandingsV3(
            season=season,
            season_type=SEASON_TYPE,
            timeout=TIMEOUT,
        )
        time.sleep(REQUEST_DELAY)
        return endpoint.get_data_frames()[0]

    raw_df = with_retry(_call, f"klasemen {season}")
    log(f"Kolom asli leaguestandingsv3 ({len(raw_df.columns)} kolom):")
    log(f"   {list(raw_df.columns)}")

    required = ["TeamID", "TeamCity", "TeamName", "WINS", "LOSSES", "WinPCT", "Conference", "PlayoffRank"]
    missing = [c for c in required if c not in raw_df.columns]
    if missing:
        raise KeyError(f"Kolom yang diharapkan tidak ditemukan di response: {missing}")

    df = pd.DataFrame({
        "team_id": raw_df["TeamID"].astype(int),
        "team_name": (raw_df["TeamCity"].astype(str).str.strip() + " " + raw_df["TeamName"].astype(str).str.strip()),
        "wins": raw_df["WINS"].astype(int),
        "losses": raw_df["LOSSES"].astype(int),
        "win_pct": raw_df["WinPCT"].astype(float),
        "conference": raw_df["Conference"].astype(str).str.strip(),
        "playoff_rank": raw_df["PlayoffRank"].astype(int),
    })

    df = df.sort_values(["conference", "playoff_rank", "team_name"]).reset_index(drop=True)
    log(f"Berhasil memproses {len(df)} tim.")
    return df


def main() -> None:
    parser = argparse.ArgumentParser(description="Ambil klasemen NBA 2026-27.")
    parser.add_argument("--refresh", action="store_true", help="ambil ulang dari NBA.com Stats")
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if OUT_FILE.exists() and not args.refresh:
        cached = pd.read_csv(OUT_FILE)
        log(f"⏭ {OUT_FILE} sudah ada ({len(cached)} baris), gunakan --refresh untuk ambil ulang.")
        return

    df = fetch_standings()
    df.to_csv(OUT_FILE, index=False)
    log(f"💾 Disimpan: {OUT_FILE} ({len(df)} baris, {len(df.columns)} kolom)")


if __name__ == "__main__":
    main()
