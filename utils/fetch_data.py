import os
import time
import pandas as pd
from nba_api.stats.static import teams
from nba_api.stats.endpoints import teamyearbyyearstats, leagueleaders

RAW_DIR = "data/raw"
os.makedirs(RAW_DIR, exist_ok=True)


def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def with_retry(fn, label, retries=3, wait=5):
    """Jalankan fn(); kalau gagal, coba lagi sampai `retries` kali."""
    for attempt in range(1, retries + 1):
        try:
            return fn()
        except Exception as e:
            log(f"   ⚠ {label} gagal (percobaan {attempt}/{retries}): {type(e).__name__}")
            if attempt == retries:
                log(f"   ✗ {label} dilewati")
                return None
            time.sleep(wait * attempt)


def fetch_team_history():
    all_teams = teams.get_teams()
    total = len(all_teams)
    frames = []
    start = time.time()

    log(f"=== TAHAP 1/2: Data sejarah tim ({total} tim) ===")
    for i, t in enumerate(all_teams, start=1):
        label = t["full_name"]
        log(f"[{i}/{total}] Mengambil {label} ...")

        df = with_retry(
            lambda: teamyearbyyearstats.TeamYearByYearStats(
                team_id=t["id"], per_mode_simple="Totals", timeout=60
            ).get_data_frames()[0],
            label,
        )
        if df is not None:
            frames.append(df)
            log(f"   ✓ {len(df)} baris | total terkumpul: {sum(len(f) for f in frames)}")
        time.sleep(1.5)

    log(f"Tahap 1 selesai dalam {time.time() - start:.0f} detik "
        f"({len(frames)}/{total} tim berhasil)\n")
    return pd.concat(frames, ignore_index=True)


def fetch_top_shooters(start=1984, end=2025):
    years = list(range(start, end + 1))
    total = len(years)
    frames = []
    t0 = time.time()

    log(f"=== TAHAP 2/2: Top 10 pemain 3PM per musim ({total} musim) ===")
    for i, y in enumerate(years, start=1):
        season = f"{y}-{str(y + 1)[-2:]}"
        log(f"[{i}/{total}] Musim {season} ...")

        df = with_retry(
            lambda: leagueleaders.LeagueLeaders(
                season=season,
                per_mode48="Totals",
                stat_category_abbreviation="FG3M",
                season_type_all_star="Regular Season",
                timeout=60,
            ).get_data_frames()[0],
            season,
        )
        if df is not None:
            df["SEASON"] = season
            top = df.head(10)
            frames.append(top)
            juara = top.iloc[0]
            log(f"   ✓ Teratas: {juara['PLAYER']} ({juara['FG3M']} 3PM)")
        time.sleep(1.5)

    log(f"Tahap 2 selesai dalam {time.time() - t0:.0f} detik "
        f"({len(frames)}/{total} musim berhasil)\n")
    return pd.concat(frames, ignore_index=True)


def save(df, filename):
    path = os.path.join(RAW_DIR, filename)
    df.to_csv(path, index=False)
    log(f"💾 Disimpan: {path} ({len(df)} baris, {len(df.columns)} kolom)\n")


if __name__ == "__main__":
    t_all = time.time()

    f1 = os.path.join(RAW_DIR, "team_history.csv")
    if os.path.exists(f1):
        log(f"⏭ {f1} sudah ada, tahap 1 dilewati (hapus file untuk fetch ulang)\n")
    else:
        save(fetch_team_history(), "team_history.csv")

    f2 = os.path.join(RAW_DIR, "top_shooters_1984_2025.csv")
    if os.path.exists(f2):
        log(f"⏭ {f2} sudah ada, tahap 2 dilewati (hapus file untuk fetch ulang)\n")
    else:
        save(fetch_top_shooters(), "top_shooters_1984_2025.csv")

    log(f"✅ SEMUA SELESAI dalam {time.time() - t_all:.0f} detik")