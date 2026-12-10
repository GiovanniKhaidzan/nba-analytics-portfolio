"""
utils/fetch_awards.py

Mengambil penghargaan pemain dari endpoint PlayerAwards khusus untuk pemain
dengan minimal 200 game NBA musim reguler (untuk menghemat jumlah request).
Menyimpan cache per pemain di data/raw/_cache_awards/{player_id}.csv dan hasil
gabungan ke data/raw/player_awards.csv, lalu mencetak seluruh nilai unik pada
kolom jenis penghargaan beserta jumlahnya.

Jalankan dari root project:
    python utils/fetch_awards.py --limit 20   # uji coba 20 pemain
    python utils/fetch_awards.py              # fetch semua pemain >= 200 game
    python utils/fetch_awards.py --force      # hapus cache dan ambil ulang
"""
import argparse
import shutil
import time
from pathlib import Path

import pandas as pd
from nba_api.stats.endpoints import playerawards

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
CAREER_FILE = RAW_DIR / "career_stats_by_season.csv"
DRAFT_FILE = RAW_DIR / "draft_1990_2025.csv"
CACHE_DIR = RAW_DIR / "_cache_awards"
OUT_FILE = RAW_DIR / "player_awards.csv"

MIN_GAMES = 200
RETRIES = 3
REQUEST_DELAY = 1.5
TIMEOUT = 60

KEEP_COLS = [
    "PLAYER_ID",
    "FIRST_NAME",
    "LAST_NAME",
    "TEAM",
    "DESCRIPTION",
    "ALL_NBA_TEAM_NUMBER",
    "SEASON",
    "MONTH",
    "WEEK",
    "CONFERENCE",
    "TYPE",
    "SUBTYPE1",
    "SUBTYPE2",
    "SUBTYPE3",
]


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def deduplicate_season_totals(career_df: pd.DataFrame) -> pd.DataFrame:
    """
    Pastikan setiap (PLAYER_ID, SEASON_ID) hanya dihitung sekali:
    jika pemain pindah tim di tengah musim (ada baris TEAM_ABBREVIATION == 'TOT'),
    ambil hanya baris 'TOT' untuk musim tersebut.
    """
    if career_df.empty:
        return career_df
    df = career_df.copy()
    df["IS_TOT"] = (df["TEAM_ABBREVIATION"].astype(str).str.upper() == "TOT").astype(int)
    has_tot = df.groupby(["PLAYER_ID", "SEASON_ID"])["IS_TOT"].transform("max") == 1
    dedup = df[(~has_tot) | (df["IS_TOT"] == 1)].drop(columns=["IS_TOT"]).copy()
    return dedup


def fetch_player_awards(player_id: int) -> pd.DataFrame | None:
    """Ambil penghargaan pemain via PlayerAwards dengan retry RETRIES kali."""
    for attempt in range(1, RETRIES + 1):
        try:
            df = playerawards.PlayerAwards(
                player_id=player_id,
                timeout=TIMEOUT,
            ).get_data_frames()[0]
            return df
        except Exception as e:
            log(f"   ⚠ PLAYER_ID {player_id} gagal (percobaan {attempt}/{RETRIES}): {type(e).__name__}: {e}")
            if attempt < RETRIES:
                time.sleep(REQUEST_DELAY * attempt)
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description="Ambil data penghargaan pemain NBA (>= 200 game).")
    parser.add_argument("--limit", type=int, default=None, help="batasi hanya N pemain untuk uji coba")
    parser.add_argument("--force", action="store_true", help="hapus cache dan ambil ulang")
    args = parser.parse_args()

    if not CAREER_FILE.exists():
        raise FileNotFoundError(
            f"File statistik karier belum ada: {CAREER_FILE}. Jalankan utils/fetch_career_stats.py dahulu."
        )

    if args.force and CACHE_DIR.exists():
        shutil.rmtree(CACHE_DIR)
        log("🗑 Cache penghargaan dihapus")
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    career_df = pd.read_csv(CAREER_FILE)
    dedup_df = deduplicate_season_totals(career_df)
    gp_by_player = (
        dedup_df.groupby("PLAYER_ID", as_index=False)["GP"]
        .sum()
        .rename(columns={"GP": "TOTAL_GP"})
    )
    eligible = gp_by_player[gp_by_player["TOTAL_GP"] >= MIN_GAMES].copy()

    if DRAFT_FILE.exists():
        draft_df = pd.read_csv(DRAFT_FILE)[["PLAYER_ID", "PLAYER_NAME"]].drop_duplicates("PLAYER_ID")
        eligible = eligible.merge(draft_df, on="PLAYER_ID", how="left")
    else:
        eligible["PLAYER_NAME"] = eligible["PLAYER_ID"].astype(str)

    eligible["PLAYER_NAME"] = eligible["PLAYER_NAME"].fillna(eligible["PLAYER_ID"].astype(str))
    eligible = eligible.sort_values("TOTAL_GP", ascending=False).reset_index(drop=True)

    if args.limit is not None:
        eligible = eligible.head(args.limit).copy()

    total = len(eligible)
    frames: list[pd.DataFrame] = []
    failed: list[tuple[int, str]] = []
    printed_cols = False
    t0 = time.time()

    log(f"=== Mengambil penghargaan untuk {total} pemain (minimal {MIN_GAMES} game NBA) ===")
    for i, row in enumerate(eligible.itertuples(index=False), start=1):
        pid = int(row.PLAYER_ID)
        pname = str(row.PLAYER_NAME)
        cache_path = CACHE_DIR / f"{pid}.csv"

        if cache_path.exists() and not args.force:
            df = pd.read_csv(cache_path)
            log(f"[{i}/{total}] {pname} ({pid}, {int(row.TOTAL_GP)} GP): dari cache ({len(df)} baris)")
        else:
            log(f"[{i}/{total}] {pname} ({pid}, {int(row.TOTAL_GP)} GP): mengambil dari NBA.com Stats ...")
            raw_df = fetch_player_awards(pid)
            if raw_df is None:
                failed.append((pid, pname))
                log(f"   ✗ Dilewati: {pname} ({pid})")
                continue

            if not printed_cols and not raw_df.empty:
                log(f"   Kolom asli PlayerAwards ({len(raw_df.columns)} kolom): {list(raw_df.columns)}")
                printed_cols = True

            if raw_df.empty:
                df = pd.DataFrame(columns=KEEP_COLS)
            else:
                df = raw_df.copy()
                if "PERSON_ID" in df.columns and "PLAYER_ID" not in df.columns:
                    df = df.rename(columns={"PERSON_ID": "PLAYER_ID"})
                cols = [c for c in KEEP_COLS if c in df.columns]
                df = df[cols].copy()

            df.to_csv(cache_path, index=False)
            log(f"   ✓ {len(df)} penghargaan disimpan ke cache")
            if i < total:
                time.sleep(REQUEST_DELAY)

        if not df.empty:
            frames.append(df)

    if frames:
        combined = pd.concat(frames, ignore_index=True)
    else:
        combined = pd.DataFrame(columns=KEEP_COLS)

    combined.to_csv(OUT_FILE, index=False)
    log(f"💾 Disimpan: {OUT_FILE} ({len(combined)} baris) dalam {time.time() - t0:.1f} detik")

    if not combined.empty and "DESCRIPTION" in combined.columns:
        log("=== Nilai unik kolom jenis penghargaan (DESCRIPTION) & jumlahnya ===")
        desc_counts = combined["DESCRIPTION"].fillna("(kosong)").value_counts()
        for desc, cnt in desc_counts.items():
            print(f"   {cnt:5d} | {desc}", flush=True)

        if "ALL_NBA_TEAM_NUMBER" in combined.columns:
            log("=== Rincian DESCRIPTION + ALL_NBA_TEAM_NUMBER ===")
            pair_counts = (
                combined.assign(
                    ALL_NBA_TEAM_NUMBER=combined["ALL_NBA_TEAM_NUMBER"].fillna("(None)").astype(str)
                )
                .groupby(["DESCRIPTION", "ALL_NBA_TEAM_NUMBER"])
                .size()
                .sort_values(ascending=False)
            )
            for (desc, team_num), cnt in pair_counts.items():
                print(f"   {cnt:5d} | {desc} | team={team_num}", flush=True)

    if failed:
        log(f"⚠ {len(failed)} pemain gagal diambil:")
        for pid, pname in failed[:20]:
            log(f"   - {pname} ({pid})")


if __name__ == "__main__":
    main()
