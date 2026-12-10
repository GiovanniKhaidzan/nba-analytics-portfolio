"""
cases/05_draft_best_players/scoring.py

Menghitung metrik statistik karier, puncak performa, umur panjang/volume,
dan Skor Prestasi untuk seluruh pemain NBA hasil draft 1990-2025,
lalu menyimpan ringkasan ke data/processed/draft_players_summary.csv.

Jalankan dari root project:
    python cases/05_draft_best_players/scoring.py
"""
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent.parent
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"

DRAFT_FILE = RAW_DIR / "draft_1990_2025.csv"
CAREER_FILE = RAW_DIR / "career_stats_by_season.csv"
AWARDS_FILE = RAW_DIR / "player_awards.csv"
OUT_FILE = PROCESSED_DIR / "draft_players_summary.csv"
CLASS_OUT_FILE = PROCESSED_DIR / "draft_class_rankings.csv"

ACTIVE_SEASON_ID = "2026-27"
DEFAULT_MIN_CAREER_GAMES = 300
MIN_PEAK_SEASON_GAMES = 50
DEFAULT_MATURE_CUTOFF_YEAR = 2016

# Bobot awal Skor Prestasi (subjektif, dapat diubah dari sidebar Streamlit)
DEFAULT_AWARD_WEIGHTS: dict[str, float] = {
    "mvp": 10.0,
    "finals_mvp": 6.0,
    "champion": 3.0,
    "all_nba_1": 5.0,
    "all_nba_2": 3.0,
    "all_nba_3": 2.0,
    "dpoy": 4.0,
    "roy": 2.0,
    "all_star": 2.0,
    "all_defensive": 1.0,
}

AWARD_LABELS_ID: dict[str, str] = {
    "mvp": "MVP (NBA Most Valuable Player)",
    "finals_mvp": "Finals MVP",
    "champion": "Juara NBA",
    "all_nba_1": "All-NBA Tim 1",
    "all_nba_2": "All-NBA Tim 2",
    "all_nba_3": "All-NBA Tim 3",
    "dpoy": "DPOY (Defensive Player of the Year)",
    "roy": "ROY (Rookie of the Year)",
    "all_star": "NBA All-Star",
    "all_defensive": "All-Defensive Team",
}

# Pemetaan langsung ke nilai kolom DESCRIPTION (+ ALL_NBA_TEAM_NUMBER) dari PlayerAwards
SIMPLE_AWARD_MAP: dict[str, str] = {
    "NBA Most Valuable Player": "mvp",
    "NBA Finals Most Valuable Player": "finals_mvp",
    "NBA Champion": "champion",
    "NBA Defensive Player of the Year": "dpoy",
    "NBA Rookie of the Year": "roy",
    "NBA All-Star": "all_star",
    "All-Defensive Team": "all_defensive",
}

STAT_COLS = ["GP", "MIN", "FGM", "FGA", "FG3M", "FG3A", "FTM", "FTA", "REB", "AST", "STL", "BLK", "TOV", "PTS"]


def deduplicate_season_totals(career_df: pd.DataFrame) -> pd.DataFrame:
    """
    Hindari penghitungan ganda pada musim ketika pemain pindah tim (trade):
    bila ada baris TEAM_ABBREVIATION == 'TOT' untuk (PLAYER_ID, SEASON_ID),
    gunakan hanya baris 'TOT' tersebut.
    """
    if career_df.empty:
        return career_df.copy()
    df = career_df.copy()
    df["IS_TOT"] = (df["TEAM_ABBREVIATION"].fillna("").astype(str).str.upper() == "TOT").astype(int)
    has_tot = df.groupby(["PLAYER_ID", "SEASON_ID"])["IS_TOT"].transform("max") == 1
    return df[(~has_tot) | (df["IS_TOT"] == 1)].drop(columns=["IS_TOT"]).copy()


def draft_era_label(draft_year: int) -> str:
    if draft_year < 2000:
        return "1990-an"
    if draft_year < 2010:
        return "2000-an"
    if draft_year < 2020:
        return "2010-an"
    return "2020-an"


def classify_award_row(description: object, team_num: object) -> str | None:
    """Petakan satu baris PlayerAwards ke key bobot, atau None jika tidak terpetakan."""
    desc = str(description).strip() if pd.notna(description) else ""
    if desc in SIMPLE_AWARD_MAP:
        return SIMPLE_AWARD_MAP[desc]
    if desc == "All-NBA":
        num_str = str(team_num).strip() if pd.notna(team_num) else ""
        # Handle '1', '1.0', etc.
        if num_str in {"1", "1.0"}:
            return "all_nba_1"
        if num_str in {"2", "2.0"}:
            return "all_nba_2"
        if num_str in {"3", "3.0"}:
            return "all_nba_3"
    return None


def summarize_awards(awards_df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Hitung jumlah masing-masing kategori penghargaan per PLAYER_ID dan laporkan
    kategori apa saja di data asli yang tidak terpetakan ke bobot.
    """
    award_keys = list(DEFAULT_AWARD_WEIGHTS.keys())
    empty_counts = pd.DataFrame(columns=["PLAYER_ID"] + [f"cnt_{k}" for k in award_keys] + ["awards_summary"])
    empty_unmapped = pd.DataFrame(columns=["DESCRIPTION", "ALL_NBA_TEAM_NUMBER", "jumlah"])

    if awards_df.empty:
        return empty_counts, empty_unmapped

    df = awards_df.copy()
    df["PLAYER_ID"] = pd.to_numeric(df["PLAYER_ID"], errors="coerce")
    df = df.dropna(subset=["PLAYER_ID"]).copy()
    df["PLAYER_ID"] = df["PLAYER_ID"].astype(int)

    team_col = df["ALL_NBA_TEAM_NUMBER"] if "ALL_NBA_TEAM_NUMBER" in df.columns else pd.Series(None, index=df.index)
    df["award_key"] = [classify_award_row(d, t) for d, t in zip(df["DESCRIPTION"], team_col)]

    unmapped_raw = df[df["award_key"].isna()].copy()
    if unmapped_raw.empty:
        unmapped_df = empty_unmapped
    else:
        unmapped_raw["DESCRIPTION"] = unmapped_raw["DESCRIPTION"].fillna("(kosong)").astype(str)
        t_series = unmapped_raw["ALL_NBA_TEAM_NUMBER"] if "ALL_NBA_TEAM_NUMBER" in unmapped_raw.columns else pd.Series("(None)", index=unmapped_raw.index)
        unmapped_raw["ALL_NBA_TEAM_NUMBER"] = (
            t_series.fillna("(None)")
            .astype(str)
            .str.strip()
            .str.removesuffix(".0")
            .replace("", "(None)")
        )
        unmapped_df = (
            unmapped_raw.groupby(["DESCRIPTION", "ALL_NBA_TEAM_NUMBER"], as_index=False)
            .size()
            .rename(columns={"size": "jumlah"})
            .sort_values("jumlah", ascending=False)
            .reset_index(drop=True)
        )

    mapped = df[df["award_key"].notna()].copy()
    if mapped.empty:
        return empty_counts, unmapped_df

    piv = (
        mapped.groupby(["PLAYER_ID", "award_key"])
        .size()
        .unstack(fill_value=0)
    )
    for k in award_keys:
        if k not in piv.columns:
            piv[k] = 0
    piv = piv[award_keys].rename(columns={k: f"cnt_{k}" for k in award_keys}).reset_index()

    # Ringkasan teks penghargaan untuk hover/tabel
    short_labels = {
        "mvp": "MVP",
        "finals_mvp": "Finals MVP",
        "champion": "Juara NBA",
        "all_nba_1": "All-NBA 1st",
        "all_nba_2": "All-NBA 2nd",
        "all_nba_3": "All-NBA 3rd",
        "dpoy": "DPOY",
        "roy": "ROY",
        "all_star": "All-Star",
        "all_defensive": "All-Def",
    }
    summaries: list[str] = []
    for row in piv.itertuples(index=False):
        parts = []
        for k in award_keys:
            val = int(getattr(row, f"cnt_{k}"))
            if val > 0:
                parts.append(f"{val}x {short_labels[k]}")
        summaries.append(", ".join(parts) if parts else "Tidak ada penghargaan terboboti")
    piv["awards_summary"] = summaries

    return piv, unmapped_df


def compute_player_metrics(
    draft_df: pd.DataFrame,
    career_df: pd.DataFrame,
    awards_df: pd.DataFrame,
) -> tuple[pd.DataFrame, dict]:
    """
    Gabungkan data draft, statistik karier reguler, dan jumlah penghargaan per pemain.
    Mengembalikan (DataFrame pemain, dict info diagnostik).
    """
    dedup_seasons = deduplicate_season_totals(career_df)
    for col in STAT_COLS:
        if col not in dedup_seasons.columns:
            dedup_seasons[col] = 0.0
        dedup_seasons[col] = pd.to_numeric(dedup_seasons[col], errors="coerce")

    missing_mask = dedup_seasons[STAT_COLS].isna().any(axis=1)
    missing_stat_rows = int(missing_mask.sum())
    pre96_rows = int((dedup_seasons["SEASON_ID"].astype(str) < "1996-97").sum())
    pre96_missing_rows = int((missing_mask & (dedup_seasons["SEASON_ID"].astype(str) < "1996-97")).sum())

    # Isi NaN dengan 0 hanya setelah mencatat jumlah baris yang kosong
    clean_seasons = dedup_seasons.copy()
    clean_seasons[STAT_COLS] = clean_seasons[STAT_COLS].fillna(0.0)
    clean_seasons = clean_seasons[clean_seasons["GP"] > 0].copy()

    # Efisiensi per baris musim
    clean_seasons["SEASON_EFF_TOTAL"] = (
        clean_seasons["PTS"]
        + clean_seasons["REB"]
        + clean_seasons["AST"]
        + clean_seasons["STL"]
        + clean_seasons["BLK"]
        - (clean_seasons["FGA"] - clean_seasons["FGM"])
        - (clean_seasons["FTA"] - clean_seasons["FTM"])
        - clean_seasons["TOV"]
    )
    clean_seasons["SEASON_EFF_PG"] = clean_seasons["SEASON_EFF_TOTAL"] / clean_seasons["GP"]

    # Agregasi total karier (bukan rata-rata dari rata-rata)
    agg_dict = {col: "sum" for col in STAT_COLS}
    agg_dict["SEASON_EFF_TOTAL"] = "sum"
    career_totals = clean_seasons.groupby("PLAYER_ID", as_index=False).agg(agg_dict)
    career_totals = career_totals.rename(columns={"SEASON_EFF_TOTAL": "career_eff_total"})

    seasons_played = (
        clean_seasons.groupby("PLAYER_ID")["SEASON_ID"]
        .nunique()
        .reset_index()
        .rename(columns={"SEASON_ID": "seasons_played"})
    )

    active_ids = set(
        clean_seasons.loc[clean_seasons["SEASON_ID"].astype(str) == ACTIVE_SEASON_ID, "PLAYER_ID"]
        .astype(int)
        .tolist()
    )

    # Puncak performa: efisiensi per game tertinggi pada satu musim (min 50 game)
    peak_candidates = clean_seasons[clean_seasons["GP"] >= MIN_PEAK_SEASON_GAMES].copy()
    if peak_candidates.empty:
        peak_df = pd.DataFrame(columns=["PLAYER_ID", "peak_eff_pg", "peak_season", "peak_season_gp"])
    else:
        idx_max = peak_candidates.groupby("PLAYER_ID")["SEASON_EFF_PG"].idxmax()
        peak_df = peak_candidates.loc[
            idx_max, ["PLAYER_ID", "SEASON_EFF_PG", "SEASON_ID", "GP"]
        ].rename(
            columns={
                "SEASON_EFF_PG": "peak_eff_pg",
                "SEASON_ID": "peak_season",
                "GP": "peak_season_gp",
            }
        )

    # Penghargaan
    awards_summary_df, unmapped_awards_df = summarize_awards(awards_df)

    # Gabungkan dengan daftar draft
    draft_clean = draft_df.dropna(subset=["PLAYER_ID"]).copy()
    draft_clean["PLAYER_ID"] = draft_clean["PLAYER_ID"].astype(int)
    draft_clean = draft_clean[draft_clean["PLAYER_ID"] > 0].drop_duplicates("PLAYER_ID")

    merged = (
        draft_clean.merge(career_totals, on="PLAYER_ID", how="inner")
        .merge(seasons_played, on="PLAYER_ID", how="left")
        .merge(peak_df, on="PLAYER_ID", how="left")
        .merge(awards_summary_df, on="PLAYER_ID", how="left")
    )

    merged["is_active"] = merged["PLAYER_ID"].isin(active_ids)
    merged["status"] = np.where(merged["is_active"], "Aktif", "Pensiun / Tidak Aktif")
    merged["draft_era"] = merged["DRAFT_YEAR"].astype(int).map(draft_era_label)
    merged["seasons_played"] = merged["seasons_played"].fillna(0).astype(int)

    for k in DEFAULT_AWARD_WEIGHTS:
        col = f"cnt_{k}"
        if col not in merged.columns:
            merged[col] = 0
        merged[col] = merged[col].fillna(0).astype(int)
    merged["awards_summary"] = merged["awards_summary"].fillna("Tidak ada penghargaan terboboti")

    # Metrik karier dari total karier
    gp = merged["GP"].astype(float)
    merged["ppg"] = merged["PTS"] / gp
    merged["mpg"] = merged["MIN"] / gp
    merged["rpg"] = merged["REB"] / gp
    merged["apg"] = merged["AST"] / gp
    ts_denom = 2.0 * (merged["FGA"] + 0.44 * merged["FTA"])
    merged["ts_pct"] = np.where(ts_denom > 0, (merged["PTS"] / ts_denom) * 100.0, 0.0)
    merged["eff_pg"] = merged["career_eff_total"] / gp

    info = {
        "draft_total_players": len(draft_clean),
        "players_with_nba_games": len(merged),
        "missing_stat_rows": missing_stat_rows,
        "pre96_rows": pre96_rows,
        "pre96_missing_rows": pre96_missing_rows,
        "unmapped_awards": unmapped_awards_df,
    }
    return merged, info


def apply_weights_and_ranks(
    df: pd.DataFrame,
    weights: dict[str, float] | None = None,
    min_games: int = DEFAULT_MIN_CAREER_GAMES,
) -> pd.DataFrame:
    """
    Hitung Skor Prestasi sesuai bobot yang diberikan, lalu hitung peringkat
    masing-masing ukuran (puncak performa, umur panjang/volume, prestasi)
    serta peringkat gabungan untuk pemain dengan GP >= min_games.
    """
    w = weights if weights is not None else DEFAULT_AWARD_WEIGHTS
    out = df.copy()

    score = pd.Series(0.0, index=out.index)
    for k, weight_val in w.items():
        score = score + out[f"cnt_{k}"].astype(float) * float(weight_val)
    out["achievement_score"] = score

    out["eligible_min_games"] = out["GP"] >= min_games
    out["eligible_300"] = out["GP"] >= DEFAULT_MIN_CAREER_GAMES

    # Reset kolom peringkat
    for col in ("rank_peak", "rank_longevity", "rank_awards", "avg_rank", "combined_rank"):
        out[col] = np.nan

    elig_mask = out["eligible_min_games"]
    if elig_mask.any():
        elig = out.loc[elig_mask].copy()
        # Pemain tanpa musim >= 50 game (jika ada) diberi peringkat paling akhir pada puncak performa
        elig["rank_peak"] = elig["peak_eff_pg"].rank(ascending=False, method="min", na_option="bottom")
        elig["rank_longevity"] = elig["career_eff_total"].rank(ascending=False, method="min")
        elig["rank_awards"] = elig["achievement_score"].rank(ascending=False, method="min")
        elig["avg_rank"] = (elig["rank_peak"] + elig["rank_longevity"] + elig["rank_awards"]) / 3.0
        elig = elig.sort_values(
            ["avg_rank", "career_eff_total", "achievement_score"],
            ascending=[True, False, False],
        )
        elig["combined_rank"] = np.arange(1, len(elig) + 1)

        for col in ("rank_peak", "rank_longevity", "rank_awards", "avg_rank", "combined_rank"):
            out.loc[elig.index, col] = elig[col]

    out = out.sort_values(
        ["combined_rank", "career_eff_total", "GP"],
        ascending=[True, False, False],
        na_position="last",
    ).reset_index(drop=True)
    return out


def _minmax_0_100(series: pd.Series) -> pd.Series:
    """Normalisasi min-max ke skala 0–100 dengan aman jika seluruh nilai sama."""
    s = series.astype(float)
    s_min = float(s.min())
    s_max = float(s.max())
    if s_max <= s_min:
        return pd.Series(np.where(s > 0, 100.0, 0.0), index=s.index)
    return ((s - s_min) / (s_max - s_min)) * 100.0


def compute_draft_class_rankings(
    scored_df: pd.DataFrame,
    mature_cutoff_year: int = DEFAULT_MATURE_CUTOFF_YEAR,
    w_star: float = 0.40,
    w_depth: float = 0.35,
    w_volume: float = 0.25,
) -> pd.DataFrame:
    """
    Hitung peringkat kualitas angkatan draft berdasarkan 4 pilar terukur:
    1. Star Power (total Skor Prestasi & rata-rata Skor Prestasi Top 5)
    2. Depth / Kedalaman (jumlah pemain All-Star unik, All-NBA unik, bertahan 10+ musim)
    3. Volume / Produksi Karier (total efisiensi karier & total poin angkatan)
    4. Draft Steals (pemain All-Star & pemain terbaik di luar Top 5 pick)
    """
    if scored_df.empty:
        return pd.DataFrame()

    rows: list[dict] = []
    for yr, grp in scored_df.groupby("DRAFT_YEAR"):
        yr_int = int(yr)
        sorted_grp = grp.sort_values(
            ["combined_rank", "achievement_score", "career_eff_total", "GP"],
            ascending=[True, False, False, False],
            na_position="last",
        ).reset_index(drop=True)

        best_row = sorted_grp.iloc[0]
        top5 = sorted_grp.head(5)

        all_nba_mask = (grp["cnt_all_nba_1"] + grp["cnt_all_nba_2"] + grp["cnt_all_nba_3"]) > 0
        outside_top5 = sorted_grp[sorted_grp["OVERALL_PICK"].fillna(99) > 5]
        steal_row = outside_top5.iloc[0] if not outside_top5.empty else None

        rows.append({
            "DRAFT_YEAR": yr_int,
            "class_maturity": (
                f"Matang (≤ {mature_cutoff_year})"
                if yr_int <= mature_cutoff_year
                else f"Berkembang (> {mature_cutoff_year})"
            ),
            "nba_players": int(len(grp)),
            "eligible_players": int(grp["eligible_min_games"].sum()),
            "total_achievement_score": float(grp["achievement_score"].sum()),
            "top5_avg_achievement": float(top5["achievement_score"].mean()),
            "all_star_players": int((grp["cnt_all_star"] > 0).sum()),
            "total_all_star_apps": int(grp["cnt_all_star"].sum()),
            "all_nba_players": int(all_nba_mask.sum()),
            "players_10plus_seasons": int((grp["seasons_played"] >= 10).sum()),
            "total_mvp": int(grp["cnt_mvp"].sum()),
            "total_finals_mvp": int(grp["cnt_finals_mvp"].sum()),
            "total_championships": int(grp["cnt_champion"].sum()),
            "total_all_nba_1": int(grp["cnt_all_nba_1"].sum()),
            "total_class_pts": float(grp["PTS"].sum()),
            "total_class_eff": float(grp["career_eff_total"].sum()),
            "steals_outside_top5_allstar": int(
                ((grp["OVERALL_PICK"].fillna(99) > 5) & (grp["cnt_all_star"] > 0)).sum()
            ),
            "best_player_id": int(best_row["PLAYER_ID"]),
            "best_player_name": str(best_row["PLAYER_NAME"]),
            "best_player_pick": int(best_row["OVERALL_PICK"]) if pd.notna(best_row["OVERALL_PICK"]) else np.nan,
            "best_player_era": str(best_row["draft_era"]),
            "best_steal_name": str(steal_row["PLAYER_NAME"]) if steal_row is not None else "-",
            "best_steal_pick": (
                int(steal_row["OVERALL_PICK"])
                if steal_row is not None and pd.notna(steal_row["OVERALL_PICK"])
                else np.nan
            ),
        })

    cls_df = pd.DataFrame(rows)

    # Sub-skor terukur (0–100) untuk tiap pilar
    star_raw = 0.6 * _minmax_0_100(cls_df["total_achievement_score"]) + 0.4 * _minmax_0_100(
        cls_df["top5_avg_achievement"]
    )
    depth_raw = (
        0.5 * _minmax_0_100(cls_df["all_star_players"])
        + 0.3 * _minmax_0_100(cls_df["all_nba_players"])
        + 0.2 * _minmax_0_100(cls_df["players_10plus_seasons"])
    )
    volume_raw = _minmax_0_100(cls_df["total_class_eff"])

    cls_df["star_power_score"] = star_raw.round(1)
    cls_df["depth_score"] = depth_raw.round(1)
    cls_df["volume_score"] = volume_raw.round(1)

    w_sum = max(w_star + w_depth + w_volume, 1e-6)
    cls_df["class_composite_score"] = (
        (w_star * star_raw + w_depth * depth_raw + w_volume * volume_raw) / w_sum
    ).round(1)

    cls_df = cls_df.sort_values(
        ["class_composite_score", "total_achievement_score", "all_star_players", "total_class_eff"],
        ascending=[False, False, False, False],
    ).reset_index(drop=True)
    cls_df["class_rank"] = np.arange(1, len(cls_df) + 1)
    return cls_df


def build_summary_dataset(
    weights: dict[str, float] | None = None,
    min_games: int = DEFAULT_MIN_CAREER_GAMES,
    save: bool = True,
) -> tuple[pd.DataFrame, dict]:
    """Muat data mentah, hitung seluruh metrik + skor, dan opsional simpan CSV olahan."""
    if not DRAFT_FILE.exists():
        raise FileNotFoundError(f"File tidak ditemukan: {DRAFT_FILE}")
    if not CAREER_FILE.exists():
        raise FileNotFoundError(f"File tidak ditemukan: {CAREER_FILE}")

    draft_df = pd.read_csv(DRAFT_FILE)
    career_df = pd.read_csv(CAREER_FILE)
    awards_df = pd.read_csv(AWARDS_FILE) if AWARDS_FILE.exists() else pd.DataFrame()

    base_df, info = compute_player_metrics(draft_df, career_df, awards_df)
    scored_df = apply_weights_and_ranks(base_df, weights=weights, min_games=min_games)

    if save:
        PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
        scored_df.to_csv(OUT_FILE, index=False)
        class_df = compute_draft_class_rankings(scored_df)
        class_df.to_csv(CLASS_OUT_FILE, index=False)

    return scored_df, info


def main() -> None:
    df, info = build_summary_dataset(save=True)
    print(f"Disimpan: {OUT_FILE}")
    print(f"Total pemain draft: {info['draft_total_players']}")
    print(f"Pemain dengan data statistik NBA: {info['players_with_nba_games']}")
    print(f"Pemain memenuhi minimal {DEFAULT_MIN_CAREER_GAMES} game: {int(df['eligible_300'].sum())}")
    print(f"Baris musim < 1996-97: {info['pre96_rows']} (baris stat kosong/NaN: {info['pre96_missing_rows']})")
    print(f"Total baris stat kosong/NaN seluruh musim: {info['missing_stat_rows']}")

    unmapped: pd.DataFrame = info["unmapped_awards"]
    if unmapped.empty:
        print("Semua kategori penghargaan di player_awards.csv berhasil terpetakan.")
    else:
        print("\nKategori penghargaan yang TIDAK terpetakan ke bobot (bobot = 0):")
        print(unmapped.to_string(index=False))

    cols = [
        "combined_rank",
        "PLAYER_NAME",
        "DRAFT_YEAR",
        "OVERALL_PICK",
        "GP",
        "ppg",
        "mpg",
        "ts_pct",
        "eff_pg",
        "peak_eff_pg",
        "career_eff_total",
        "achievement_score",
        "status",
    ]
    print("\nTop 10 berdasarkan Peringkat Gabungan:")
    print(df[df["eligible_300"]].head(10)[cols].round(2).to_string(index=False))


if __name__ == "__main__":
    main()
