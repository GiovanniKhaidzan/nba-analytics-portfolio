"""
utils/fetch_headshots.py

Mengunduh foto headshot pemain dari CDN resmi NBA ke data/raw/headshots/{player_id}.png
khusus untuk pemain dengan minimal 300 game NBA musim reguler. Melewati file yang
sudah ada (kecuali --force) dan melaporkan pemain yang fotonya gagal diunduh.

Jalankan dari root project:
    python utils/fetch_headshots.py --limit 20   # uji coba 20 pemain
    python utils/fetch_headshots.py              # unduh semua pemain >= 300 game
    python utils/fetch_headshots.py --force      # unduh ulang semua foto
"""
import argparse
import hashlib
import io
import time
from pathlib import Path

import pandas as pd
import requests
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
CAREER_FILE = RAW_DIR / "career_stats_by_season.csv"
DRAFT_FILE = RAW_DIR / "draft_1990_2025.csv"
HEADSHOTS_DIR = RAW_DIR / "headshots"
MISSING_LOG = HEADSHOTS_DIR / "_missing_headshots.txt"

MIN_GAMES = 300
RETRIES = 3
REQUEST_DELAY = 1.5
TIMEOUT = 30
HEADSHOT_URL = "https://cdn.nba.com/headshots/nba/latest/1040x760/{player_id}.png"
# NBA CDN mengembalikan PNG siluet placeholder (HTTP 200) untuk pemain tanpa foto
PLACEHOLDER_SHA256 = "e366885fc4212e3a4100f49ed48ad866fd05b32e2d25898c2c24205e789e2632"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def deduplicate_season_totals(career_df: pd.DataFrame) -> pd.DataFrame:
    """Ambil satu baris per (PLAYER_ID, SEASON_ID) dengan mengutamakan baris TOT."""
    if career_df.empty:
        return career_df
    df = career_df.copy()
    df["IS_TOT"] = (df["TEAM_ABBREVIATION"].astype(str).str.upper() == "TOT").astype(int)
    has_tot = df.groupby(["PLAYER_ID", "SEASON_ID"])["IS_TOT"].transform("max") == 1
    return df[(~has_tot) | (df["IS_TOT"] == 1)].drop(columns=["IS_TOT"]).copy()


def download_headshot(player_id: int, label: str) -> tuple[bytes | None, str]:
    """Unduh PNG headshot dari CDN NBA; tolak siluet placeholder NBA dan validasi via Pillow."""
    url = HEADSHOT_URL.format(player_id=player_id)
    for attempt in range(1, RETRIES + 1):
        try:
            resp = requests.get(url, timeout=TIMEOUT)
            resp.raise_for_status()
            digest = hashlib.sha256(resp.content).hexdigest()
            if digest == PLACEHOLDER_SHA256:
                return None, "placeholder_nba"
            img = Image.open(io.BytesIO(resp.content))
            img.verify()
            return resp.content, "ok"
        except Exception as e:
            log(f"   ⚠ {label} gagal (percobaan {attempt}/{RETRIES}): {type(e).__name__}: {e}")
            if attempt < RETRIES:
                time.sleep(REQUEST_DELAY * attempt)
    return None, "error"


def main() -> None:
    parser = argparse.ArgumentParser(description="Unduh foto headshot pemain NBA (>= 300 game).")
    parser.add_argument("--limit", type=int, default=None, help="batasi hanya N pemain untuk uji coba")
    parser.add_argument("--force", action="store_true", help="unduh ulang foto yang sudah ada")
    args = parser.parse_args()

    if not CAREER_FILE.exists():
        raise FileNotFoundError(
            f"File statistik karier belum ada: {CAREER_FILE}. Jalankan utils/fetch_career_stats.py dahulu."
        )

    HEADSHOTS_DIR.mkdir(parents=True, exist_ok=True)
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

    if args.force and MISSING_LOG.exists():
        MISSING_LOG.unlink()

    known_missing: set[int] = set()
    if MISSING_LOG.exists() and not args.force:
        for line in MISSING_LOG.read_text(encoding="utf-8").splitlines():
            if line.strip().isdigit():
                known_missing.add(int(line.strip()))

    total = len(eligible)
    downloaded = 0
    skipped = 0
    failed: list[tuple[int, str, str, str]] = []

    log(f"=== Mengunduh headshot untuk {total} pemain (minimal {MIN_GAMES} game NBA) ===")
    for i, row in enumerate(eligible.itertuples(index=False), start=1):
        pid = int(row.PLAYER_ID)
        pname = str(row.PLAYER_NAME)
        out_path = HEADSHOTS_DIR / f"{pid}.png"

        if out_path.exists() and not args.force:
            if hashlib.sha256(out_path.read_bytes()).hexdigest() == PLACEHOLDER_SHA256:
                out_path.unlink()
            else:
                skipped += 1
                log(f"[{i}/{total}] ⏭ {pname} ({pid}) sudah ada, dilewati")
                continue

        if pid in known_missing and not args.force:
            skipped += 1
            failed.append((pid, pname, HEADSHOT_URL.format(player_id=pid), "placeholder/tidak tersedia (cache)"))
            log(f"[{i}/{total}] ⏭ {pname} ({pid}) tercatat tidak punya foto asli, dilewati")
            continue

        log(f"[{i}/{total}] Mengunduh {pname} ({pid}) ...")
        content, status = download_headshot(pid, f"{pname} ({pid})")
        if content is not None:
            out_path.write_bytes(content)
            downloaded += 1
            log(f"   ✓ Disimpan: {out_path.name} ({len(content):,} byte)")
        else:
            url = HEADSHOT_URL.format(player_id=pid)
            reason = "siluet placeholder NBA CDN" if status == "placeholder_nba" else "gagal unduh"
            failed.append((pid, pname, url, reason))
            if status == "placeholder_nba":
                known_missing.add(pid)
            log(f"   ✗ Foto tidak tersedia untuk {pname} ({pid}) [{reason}] -> akan pakai fallback inisial")

        if i < total:
            time.sleep(REQUEST_DELAY)

    if known_missing:
        MISSING_LOG.write_text("\n".join(str(x) for x in sorted(known_missing)) + "\n", encoding="utf-8")

    log(f"Selesai: {downloaded} diunduh, {skipped} dilewati, {len(failed)} tanpa foto.")
    if failed:
        log("⚠ Daftar pemain yang fotonya gagal/placeholder (akan memakai fallback inisial):")
        for pid, pname, url, reason in failed:
            log(f"   - {pname} ({pid}) [{reason}]: {url}")


if __name__ == "__main__":
    main()
