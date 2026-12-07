"""
cases/04_tax_vs_record/pipeline.py

Menyatukan data gaji roster (Sportradar) dengan klasemen NBA 2026-27 (nba_api)
serta data tagihan pajak manual opsional (data/raw/tax_bill_manual.csv),
lalu menyimpannya ke data/processed/tax_vs_record_2026_27.csv.

CATATAN PENTING:
- Angka gaji tim dihitung dari penjumlahan gaji pokok roster (data Sportradar),
  bukan hitungan resmi luxury tax NBA (yang juga memperhitungkan insentif,
  dead money, cap hold, dan mekanisme CBA lainnya).
- Angka bersifat estimasi dan dapat berubah sewaktu-waktu akibat trade,
  waive, atau penandatanganan kontrak baru.

Jalankan dari root project:
    python cases/04_tax_vs_record/pipeline.py
"""
from datetime import datetime
from pathlib import Path

import pandas as pd
from nba_api.stats.static import teams as static_teams

ROOT = Path(__file__).resolve().parent.parent.parent
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"

SALARIES_FILE = RAW_DIR / "player_salaries_current.csv"
STANDINGS_FILE = RAW_DIR / "standings_2026_27.csv"
MANUAL_TAX_FILE = RAW_DIR / "tax_bill_manual.csv"
OUT_FILE = PROCESSED_DIR / "tax_vs_record_2026_27.csv"

# Konstanta resmi NBA musim 2026-27 (USD)
SALARY_CAP_2026_27 = 164_961_000
LUXURY_TAX_2026_27 = 200_428_000
APRON_1_2026_27 = 209_015_000
APRON_2_2026_27 = 221_686_000

BASE_OUTPUT_COLS = [
    "team",
    "abbr",
    "team_id",
    "wins",
    "losses",
    "win_pct",
    "conference",
    "playoff_rank",
    "total_salary",
    "over_line",
    "num_players",
]
OPTIONAL_OUTPUT_COLS = ["tax_bill_usd", "repeater"]

# Normalisasi variasi penulisan nama tim antara Sportradar dan nba_api
TEAM_NAME_ALIASES = {
    "la clippers": "los angeles clippers",
    "l.a. clippers": "los angeles clippers",
}


def _normalize_name(name: str) -> str:
    cleaned = " ".join(str(name).strip().lower().split())
    return TEAM_NAME_ALIASES.get(cleaned, cleaned)


def load_salary_summary(salaries_path: Path = SALARIES_FILE) -> tuple[pd.DataFrame, list[dict]]:
    """
    Hitung total gaji pokok roster, selisih terhadap garis luxury tax, dan jumlah pemain per tim.
    Cocokkan tim Sportradar ke nba_api.stats.static.teams lewat singkatan dulu, lalu nama lengkap.
    Mengembalikan (DataFrame 30 tim, daftar log singkatan yang tidak cocok).
    """
    if not salaries_path.exists():
        raise FileNotFoundError(
            f"File gaji tidak ditemukan: {salaries_path}\n"
            "Jalankan `python utils/fetch_salaries.py` terlebih dahulu untuk menghasilkan data gaji Sportradar."
        )

    df = pd.read_csv(salaries_path)
    required_cols = {"nba_id", "player", "team", "team_alias", "salary"}
    missing = required_cols - set(df.columns)
    if missing:
        raise ValueError(f"Kolom wajib tidak ditemukan di {salaries_path}: {sorted(missing)}")

    df = df.copy()
    df["salary"] = pd.to_numeric(df["salary"], errors="coerce").fillna(0.0)
    df["team"] = df["team"].astype(str).str.strip()
    df["team_alias"] = df["team_alias"].astype(str).str.strip().str.upper()

    # Agregasi per tim dari data gaji pokok roster Sportradar (bukan hitungan resmi pajak)
    grouped = (
        df.groupby(["team_alias", "team"], as_index=False)
        .agg(
            total_salary=("salary", "sum"),
            num_players=("player", "count"),
        )
    )
    grouped["over_line"] = grouped["total_salary"] - LUXURY_TAX_2026_27

    nba_teams = static_teams.get_teams()
    by_abbr = {t["abbreviation"].upper(): t for t in nba_teams}
    by_name = {_normalize_name(t["full_name"]): t for t in nba_teams}

    matched_rows = []
    mismatches = []

    for _, row in grouped.iterrows():
        sr_alias = row["team_alias"]
        sr_team = row["team"]
        match = by_abbr.get(sr_alias)
        match_method = "singkatan"

        if match is None:
            match = by_name.get(_normalize_name(sr_team))
            match_method = "nama_lengkap"
            mismatches.append({
                "sr_alias": sr_alias,
                "sr_team": sr_team,
                "matched_abbr": match["abbreviation"] if match else None,
                "matched_team": match["full_name"] if match else None,
            })

        if match is None:
            raise ValueError(
                f"Tim Sportradar tidak cocok lewat singkatan maupun nama lengkap: "
                f"team_alias='{sr_alias}', team='{sr_team}'"
            )

        matched_rows.append({
            "team_id": int(match["id"]),
            "abbr": match["abbreviation"],
            "team": match["full_name"],
            "total_salary": float(row["total_salary"]),
            "over_line": float(row["over_line"]),
            "num_players": int(row["num_players"]),
            "match_method": match_method,
        })

    salary_df = pd.DataFrame(matched_rows)

    # Jika ada lebih dari satu alias Sportradar yang jatuh ke team_id yang sama, gabungkan agar tidak ganda
    if salary_df["team_id"].duplicated().any():
        salary_df = (
            salary_df.groupby(["team_id", "abbr", "team"], as_index=False)
            .agg(
                total_salary=("total_salary", "sum"),
                num_players=("num_players", "sum"),
            )
        )
        salary_df["over_line"] = salary_df["total_salary"] - LUXURY_TAX_2026_27

    if len(salary_df) != 30:
        expected_ids = {int(t["id"]) for t in nba_teams}
        found_ids = set(salary_df["team_id"].tolist())
        missing_teams = [t["full_name"] for t in nba_teams if int(t["id"]) in (expected_ids - found_ids)]
        raise ValueError(
            f"Jumlah tim gaji harus tepat 30, ditemukan {len(salary_df)}. "
            f"Tim yang hilang: {missing_teams}"
        )

    return salary_df, mismatches


def build_merged_dataset(
    salaries_path: Path = SALARIES_FILE,
    standings_path: Path = STANDINGS_FILE,
    manual_tax_path: Path = MANUAL_TAX_FILE,
    out_path: Path = OUT_FILE,
    save: bool = True,
) -> tuple[pd.DataFrame, dict]:
    """
    Gabungkan data gaji tim, klasemen nba_api, dan data tagihan pajak manual (bila ada).
    Mengembalikan (DataFrame gabungan 30 tim, dictionary metadata & hasil validasi).
    """
    if not standings_path.exists():
        raise FileNotFoundError(
            f"File klasemen tidak ditemukan: {standings_path}\n"
            "Jalankan `python utils/fetch_standings.py` terlebih dahulu."
        )

    salary_df, mismatches = load_salary_summary(salaries_path)
    standings_df = pd.read_csv(standings_path)

    standings_df = standings_df.copy()
    standings_df["team_id"] = standings_df["team_id"].astype(int)

    merged = standings_df.merge(
        salary_df[["team_id", "abbr", "team", "total_salary", "over_line", "num_players"]],
        on="team_id",
        how="inner",
    )

    has_manual_tax = manual_tax_path.exists()
    if has_manual_tax:
        manual_df = pd.read_csv(manual_tax_path)
        expected_manual = {"abbr", "tax_bill_usd", "repeater"}
        missing_manual = expected_manual - set(manual_df.columns)
        if missing_manual:
            raise ValueError(
                f"Kolom wajib tidak ditemukan di {manual_tax_path}: {sorted(missing_manual)}"
            )
        manual_df = manual_df.copy()
        manual_df["abbr"] = manual_df["abbr"].astype(str).str.strip().str.upper()
        merged = merged.merge(
            manual_df[["abbr", "tax_bill_usd", "repeater"]],
            on="abbr",
            how="left",
        )
        cols = BASE_OUTPUT_COLS + OPTIONAL_OUTPUT_COLS
    else:
        cols = BASE_OUTPUT_COLS

    merged = merged[cols].sort_values("over_line", ascending=False).reset_index(drop=True)

    # Validasi ketat: tepat 30 tim, tidak ada duplikat atau hilang
    assert len(merged) == 30, f"Ditemukan {len(merged)} baris, seharusnya 30."
    assert merged["team_id"].nunique() == 30, "Terdapat duplikasi team_id pada hasil gabungan."
    assert merged["abbr"].nunique() == 30, "Terdapat duplikasi abbr pada hasil gabungan."
    assert not merged[BASE_OUTPUT_COLS].isna().any().any(), "Terdapat nilai kosong (NaN) pada kolom wajib."

    if save:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        merged.to_csv(out_path, index=False)

    # Tanggal data terbaru dari file sumber
    latest_ts = max(salaries_path.stat().st_mtime, standings_path.stat().st_mtime)
    data_date = datetime.fromtimestamp(latest_ts).strftime("%d %b %Y")

    info = {
        "mismatches": mismatches,
        "has_manual_tax": has_manual_tax,
        "data_date": data_date,
        "num_rows": len(merged),
        "num_over_tax": int((merged["over_line"] > 0).sum()),
    }
    return merged, info


def main() -> None:
    merged, info = build_merged_dataset(save=True)
    print("=== Laporan Pencocokan Singkatan Sportradar -> nba_api ===")
    if info["mismatches"]:
        for m in info["mismatches"]:
            print(
                f"  - Tidak cocok: '{m['sr_alias']}' ({m['sr_team']}) "
                f"-> dicocokkan via nama lengkap ke {m['matched_abbr']} ({m['matched_team']})"
            )
    else:
        print("  Semua singkatan cocok langsung.")

    print(f"\nFile manual tax_bill_manual.csv: {'ADA' if info['has_manual_tax'] else 'TIDAK ADA (mode estimasi)'}")
    print(f"Total baris: {info['num_rows']} | Tim di atas garis luxury tax: {info['num_over_tax']}")
    print(f"Disimpan ke: {OUT_FILE}\n")
    print(merged.to_string(index=False))


if __name__ == "__main__":
    main()
