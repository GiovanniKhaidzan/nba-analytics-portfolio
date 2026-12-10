"""
utils/fetch_career_stats.py

Mengambil statistik karier per musim (musim reguler) untuk tiap pemain hasil draft
1990-2025 via endpoint PlayerCareerStats. Cache per pemain di
data/raw/_cache_careers/{player_id}.csv agar bisa dilanjutkan kalau terputus, lalu
digabungkan ke data/raw/career_stats_by_season.csv.

Jalankan dari root project:
    python utils/fetch_career_stats.py --limit 20   # uji coba 20 pemain
    python utils/fetch_career_stats.py              # fetch semua pemain (lanjut cache)
    python utils/fetch_career_stats.py --force      # hapus cache dan ambil ulang
"""
import argparse
import shutil
import time
from pathlib import Path

import pandas as pd
from nba_api.stats.endpoints import playercareerstats

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
DRAFT_FILE = RAW_DIR / "draft_1990_2025.csv"
CACHE_DIR = RAW_DIR / "_cache_careers"
OUT_FILE = RAW_DIR / "career_stats_by_season.csv"

RETRIES = 3
REQUEST_DELAY = 1.5
TIMEOUT = 60

KEEP_COLS = [
    "PLAYER_ID",
    "SEASON_ID",
    "LEAGUE_ID",
    "TEAM_ID",
    "TEAM_ABBREVIATION",
    "PLAYER_AGE",
    "GP",
    "GS",
    "MIN",
    "FGM",
    "FGA",
    "FG3M",
    "FG3A",
    "FTM",
    "FTA",
    "OREB",
    "DREB",
    "REB",
    "AST",
    "STL",
    "BLK",
    "TOV",
    "PF",
    "PTS",
]


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def fetch_player_career(player_id: int) -> pd.DataFrame | None:
    """Ambil statistik reguler per musim untuk satu pemain dengan retry RETRIES kali."""
    for attempt in range(1, RETRIES + 1):
        try:
            df = playercareerstats.PlayerCareerStats(
                player_id=player_id,
                per_mode36="Totals",
                league_id_nullable="00",
                timeout=TIMEOUT,
            ).get_data_frames()[0]
            return df
        except Exception as e:
            log(f"   ⚠ PLAYER_ID {player_id} gagal (percobaan {attempt}/{RETRIES}): {type(e).__name__}: {e}")
            if attempt < RETRIES:
                time.sleep(REQUEST_DELAY * attempt)
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Ambil statistik karier per musim via PlayerCareerStats.")
    parser.add_argument("--limit", type=int, default=None, help="batasi hanya N pemain pertama untuk uji coba")
    parser.add_argument("--force", action="store_true", help="hapus cache dan ambil ulang")
    args = parser.parse_args()

    if not DRAFT_FILE.exists():
        raise FileNotFoundError(f"File draft belum ada: {DRAFT_FILE}. Jalankan utils/fetch_draft.py terlebih dahulu.")

    if args.force and CACHE_DIR.exists():
        shutil.rmtree(CACHE_DIR)
        log("🗑 Cache statistik karier dihapus")
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    draft_df = pd.read_csv(DRAFT_FILE)
    draft_df = draft_df.dropna(subset=["PLAYER_ID"]).copy()
    draft_df["PLAYER_ID"] = draft_df["PLAYER_ID"].astype(int)
    draft_df = draft_df[draft_df["PLAYER_ID"] > 0].drop_duplicates(subset=["PLAYER_ID"]).reset_index(drop=True)

    if args.limit is not None:
        draft_df = draft_df.head(args.limit).copy()

    total = len(draft_df)
    frames: list[pd.DataFrame] = []
    failed: list[tuple[int, str]] = []
    printed_cols = False
    t0 = time.time()

    log(f"=== Mengambil statistik karier untuk {total} pemain ===")
    for i, row in enumerate(draft_df.itertuples(index=False), start=1):
        pid = int(row.PLAYER_ID)
        pname = str(row.PLAYER_NAME)
        cache_path = CACHE_DIR / f"{pid}.csv"

        if cache_path.exists() and not args.force:
            df = pd.read_csv(cache_path)
            log(f"[{i}/{total}] {pname} ({pid}): dari cache ({len(df)} baris)")
        else:
            log(f"[{i}/{total}] {pname} ({pid}): mengambil dari NBA.com Stats ...")
            raw_df = fetch_player_career(pid)
            if raw_df is None:
                failed.append((pid, pname))
                log(f"   ✗ Dilewati: {pname} ({pid})")
                continue

            if not printed_cols and not raw_df.empty:
                log(f"   Kolom asli PlayerCareerStats ({len(raw_df.columns)} kolom): {list(raw_df.columns)}")
                printed_cols = True

            cols = [c for c in KEEP_COLS if c in raw_df.columns]
            df = raw_df[cols].copy()
            if df.empty:
                df = pd.DataFrame(columns=KEEP_COLS)
            df.to_csv(cache_path, index=False)
            log(f"   ✓ {len(df)} baris musim disimpan ke cache")
            if i < total:
                time.sleep(REQUEST_DELAY)

        if not df.empty:
            frames.append(df)

    if frames:
        combined = pd.concat(frames, ignore_index=True)
    else:
        combined = pd.DataFrame(columns=KEEP_COLS)

    combined.to_csv(OUT_FILE, index=False)
    elapsed = time.time() - t0
    unique_players_with_stats = combined["PLAYER_ID"].nunique() if not combined.empty else 0
    log(
        f"💾 Disimpan: {OUT_FILE} ({len(combined)} baris, {unique_players_with_stats} pemain bermain NBA) "
        f"dalam {elapsed:.1f} detik"
    )
    if failed:
        log(f"⚠ {len(failed)} pemain gagal diambil (jalankan ulang tanpa --force untuk melanjutkan):")
        for pid, pname in failed[:20]:
            log(f"   - {pname} ({pid})")


if __name__ == "__main__":
    main()
