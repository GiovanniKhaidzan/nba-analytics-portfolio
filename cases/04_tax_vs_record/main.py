"""
cases/04_tax_vs_record/main.py

Dashboard Streamlit untuk menampilkan perbandingan estimasi total gaji pokok roster
NBA musim 2026-27 terhadap garis luxury tax dan rekor menang-kalah musim reguler.

CATATAN:
- Angka gaji merupakan estimasi dari penjumlahan gaji pokok roster (Sportradar),
  bukan hitungan resmi tagihan luxury tax NBA.
- Angka bersifat estimasi dan dapat berubah sewaktu-waktu akibat trade atau
  transaksi roster lainnya.
- Tampilan dan narasi bersifat deskriptif, tidak menyimpulkan hubungan sebab-akibat.

Jalankan dari root project:
    streamlit run cases/04_tax_vs_record/main.py
"""
import io
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent.parent
CASE_DIR = Path(__file__).resolve().parent
if str(CASE_DIR) not in sys.path:
    sys.path.insert(0, str(CASE_DIR))

from charts import (
    OUTPUT_DIR,
    create_tax_ranking_chart,
    create_tax_vs_wins_chart,
    fmt_juta,
)
from pipeline import (
    APRON_1_2026_27,
    APRON_2_2026_27,
    LUXURY_TAX_2026_27,
    OUT_FILE,
    SALARIES_FILE,
    SALARY_CAP_2026_27,
    STANDINGS_FILE,
    build_merged_dataset,
)

TAX_RANKING_PNG = OUTPUT_DIR / "tax_ranking.png"
TAX_VS_WINS_PNG = OUTPUT_DIR / "tax_vs_wins.png"

st.set_page_config(
    page_title="Gaji Luxury Tax vs Rekor Menang-Kalah NBA 2026-27",
    page_icon="🏀",
    layout="wide",
)


@st.cache_data
def load_and_build() -> tuple[pd.DataFrame, dict]:
    return build_merged_dataset(save=True)


def fig_to_png_bytes(fig: plt.Figure, out_path: Path) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100, facecolor=fig.get_facecolor())
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(buf.getvalue())
    plt.close(fig)
    return buf.getvalue()


st.title("🏀 Estimasi Gaji Luxury Tax vs Rekor Menang-Kalah NBA 2026-27")
st.caption(
    "Ringkasan deskriptif estimasi total gaji pokok roster (Sportradar) dibandingkan dengan "
    "garis luxury tax resmi NBA 2026-27 dan rekor menang-kalah musim reguler (NBA.com Stats)."
)
st.info(
    "**Catatan metodologi:** Total gaji tim dihitung dari penjumlahan gaji pokok pemain pada roster "
    "(bukan tagihan pajak resmi NBA yang mencakup insentif, *dead money*, dan penyesuaian CBA lain). "
    "Angka ini bersifat estimasi dan dapat berubah akibat *trade* atau pergerakan roster."
)

missing_files = [p for p in (SALARIES_FILE, STANDINGS_FILE) if not p.exists()]
if missing_files:
    st.error(
        "File data mentah belum lengkap:\n"
        + "\n".join(f"- `{p.relative_to(ROOT)}`" for p in missing_files)
        + "\n\nPastikan script pengambilan data sudah dijalankan dari root project:\n"
        "1. `python utils/fetch_salaries.py`\n"
        "2. `python utils/fetch_standings.py`\n"
        "3. `python utils/fetch_logos.py`"
    )
    st.stop()

try:
    df, info = load_and_build()
except Exception as exc:
    st.error(f"Gagal memproses data: {exc}")
    st.stop()

# Ringkasan metrik utama
over_df = df[df["over_line"] > 0]
top_team = df.iloc[0]

c1, c2, c3, c4 = st.columns(4)
c1.metric("Tim di atas garis pajak", f"{len(over_df)} dari {len(df)}")
c2.metric(
    "Selisih terbesar di atas garis",
    fmt_juta(top_team["over_line"], decimals=1, signed=True),
    f"{top_team['abbr']} ({int(top_team['wins'])}-{int(top_team['losses'])})",
    delta_color="off",
)
c3.metric("Garis Luxury Tax 2026-27", fmt_juta(LUXURY_TAX_2026_27, decimals=3))
c4.metric(
    "Batas Apron 1 / Apron 2",
    f"{fmt_juta(APRON_1_2026_27, decimals=1)} / {fmt_juta(APRON_2_2026_27, decimals=1)}",
)

with st.expander("Acuan resmi NBA musim 2026-27 & status data", expanded=False):
    st.markdown(
        f"- **Salary Cap:** ${SALARY_CAP_2026_27:,.0f}\n"
        f"- **Garis Luxury Tax:** ${LUXURY_TAX_2026_27:,.0f}\n"
        f"- **Apron 1:** ${APRON_1_2026_27:,.0f}\n"
        f"- **Apron 2:** ${APRON_2_2026_27:,.0f}\n"
        f"- **Tanggal data terbaru:** {info['data_date']}\n"
        f"- **Data tagihan pajak manual (`tax_bill_manual.csv`):** "
        f"{'Tersedia' if info['has_manual_tax'] else 'Tidak tersedia (hanya menampilkan estimasi selisih gaji pokok)'}"
    )

fig1 = create_tax_ranking_chart(df, data_date=info["data_date"])
png1_bytes = fig_to_png_bytes(fig1, TAX_RANKING_PNG)

fig2 = create_tax_vs_wins_chart(df, data_date=info["data_date"])
png2_bytes = fig_to_png_bytes(fig2, TAX_VS_WINS_PNG)

tab1, tab2, tab3 = st.tabs([
    "📊 Peringkat di Atas Garis Pajak",
    "📈 Gaji Pokok vs Persentase Menang",
    "📋 Tabel Gabungan (30 Tim)",
])

with tab1:
    st.subheader("Tim dengan Estimasi Gaji Pokok di Atas Garis Luxury Tax")
    st.caption(
        "Menampilkan tim dengan estimasi total gaji pokok melewati $200,428 juta, "
        "diurutkan dari selisih terbesar di bagian paling atas. Warna bar menunjukkan "
        "apakah jumlah menang lebih besar dari kalah pada saat data diambil."
    )
    st.image(png1_bytes, width="stretch")
    st.download_button(
        label="⬇ Download PNG Grafik 1 (tax_ranking.png)",
        data=png1_bytes,
        file_name="tax_ranking.png",
        mime="image/png",
    )

with tab2:
    st.subheader("Sebaran Total Gaji Pokok Roster dan Persentase Menang")
    st.caption(
        "Menampilkan posisi 30 tim NBA berdasarkan estimasi total gaji pokok roster "
        "dan persentase menang musim reguler 2026-27."
    )
    st.image(png2_bytes, width="stretch")
    st.download_button(
        label="⬇ Download PNG Grafik 2 (tax_vs_wins.png)",
        data=png2_bytes,
        file_name="tax_vs_wins.png",
        mime="image/png",
    )

with tab3:
    st.subheader("Data Gabungan 30 Tim NBA (2026-27)")
    st.caption(
        f"Data tersimpan di `{OUT_FILE.relative_to(ROOT)}`. "
        "Angka gaji adalah penjumlahan gaji pokok roster (estimasi, dapat berubah karena trade)."
    )

    display_df = df.copy()
    display_df["total_salary_m"] = display_df["total_salary"] / 1e6
    display_df["over_line_m"] = display_df["over_line"] / 1e6
    display_df["win_pct_100"] = display_df["win_pct"] * 100

    show_cols = [
        "team",
        "abbr",
        "conference",
        "playoff_rank",
        "wins",
        "losses",
        "win_pct_100",
        "num_players",
        "total_salary_m",
        "over_line_m",
    ]
    col_cfg = {
        "team": "Tim",
        "abbr": "Singkatan",
        "conference": "Wilayah",
        "playoff_rank": st.column_config.NumberColumn("Peringkat", format="%d"),
        "wins": st.column_config.NumberColumn("Menang", format="%d"),
        "losses": st.column_config.NumberColumn("Kalah", format="%d"),
        "win_pct_100": st.column_config.NumberColumn("Menang (%)", format="%.1f%%"),
        "num_players": st.column_config.NumberColumn("Pemain", format="%d"),
        "total_salary_m": st.column_config.NumberColumn("Total Gaji Pokok (Juta $)", format="$%.2f"),
        "over_line_m": st.column_config.NumberColumn("Selisih vs Pajak (Juta $)", format="%+.2f"),
    }
    if "tax_bill_usd" in display_df.columns:
        display_df["tax_bill_m"] = display_df["tax_bill_usd"] / 1e6
        show_cols.extend(["tax_bill_m", "repeater"])
        col_cfg["tax_bill_m"] = st.column_config.NumberColumn("Tagihan Pajak Resmi (Juta $)", format="$%.2f")
        col_cfg["repeater"] = "Repeater"

    st.dataframe(
        display_df[show_cols],
        hide_index=True,
        width="stretch",
        column_config=col_cfg,
    )

    st.download_button(
        label="⬇ Download CSV Gabungan (tax_vs_record_2026_27.csv)",
        data=df.to_csv(index=False).encode("utf-8"),
        file_name="tax_vs_record_2026_27.csv",
        mime="text/csv",
    )
