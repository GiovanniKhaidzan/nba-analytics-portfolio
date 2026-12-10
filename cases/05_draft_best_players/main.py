"""
cases/05_draft_best_players/main.py

Dashboard Streamlit untuk menganalisis pemain terbaik dari seluruh pemain
yang di-draft NBA tahun 1990 sampai 2025 berdasarkan statistik karier
(musim reguler) dan capaian prestasi.

CATATAN:
- Semua narasi dan caption bersifat deskriptif, tidak menyimpulkan sebab-akibat.
- Bobot Skor Prestasi bersifat subjektif dan dapat diubah langsung di sidebar.
- Rumus efisiensi per game dihitung dari total karier nba_api
  (bukan PER atau Win Shares karena metrik tersebut tidak tersedia di nba_api).

Jalankan dari root project:
    streamlit run cases/05_draft_best_players/main.py
"""
import io
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent.parent
CASE_DIR = Path(__file__).resolve().parent
if str(CASE_DIR) not in sys.path:
    sys.path.insert(0, str(CASE_DIR))

from charts import (
    BEST_METRIC_OPTIONS,
    CLASS_METRIC_OPTIONS,
    OUTPUT_DIR,
    X_AXIS_OPTIONS,
    Y_AXIS_OPTIONS,
    create_best_by_draft_plotly,
    create_best_by_draft_png,
    create_class_comparison_plotly,
    create_class_ranking_plotly,
    create_class_ranking_png,
    create_scatter_plotly,
    select_best_per_draft_year,
)
from scoring import (
    AWARD_LABELS_ID,
    AWARDS_FILE,
    CAREER_FILE,
    CLASS_OUT_FILE,
    DEFAULT_AWARD_WEIGHTS,
    DEFAULT_MATURE_CUTOFF_YEAR,
    DEFAULT_MIN_CAREER_GAMES,
    DRAFT_FILE,
    OUT_FILE,
    apply_weights_and_ranks,
    compute_draft_class_rankings,
    compute_player_metrics,
)

BEST_BY_DRAFT_PNG = OUTPUT_DIR / "best_by_draft_1990_2025.png"
CLASS_RANKING_PNG = OUTPUT_DIR / "best_draft_classes_ig_4x5.png"

st.set_page_config(
    page_title="Pemain Terbaik NBA Draft 1990–2025",
    page_icon="🏀",
    layout="wide",
)


@st.cache_data
def load_base_metrics() -> tuple[pd.DataFrame, dict]:
    draft_df = pd.read_csv(DRAFT_FILE)
    career_df = pd.read_csv(CAREER_FILE)
    awards_df = pd.read_csv(AWARDS_FILE) if AWARDS_FILE.exists() else pd.DataFrame()
    return compute_player_metrics(draft_df, career_df, awards_df)


def fig_to_png_bytes(fig: plt.Figure, out_path: Path) -> bytes:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100, facecolor=fig.get_facecolor())
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(buf.getvalue())
    plt.close(fig)
    return buf.getvalue()


st.title("🏀 Pemain Terbaik NBA Draft 1990–2025")
st.caption(
    "Ringkasan deskriptif statistik karier musim reguler dan capaian penghargaan pemain hasil NBA Draft "
    "1990–2025 (sumber: NBA.com Stats lewat `nba_api`)."
)
st.info(
    "**Keterbukaan metodologi:** Bobot **Skor Prestasi** bersifat subjektif dan dapat diubah di *sidebar*. "
    "**Efisiensi per game** dihitung dengan rumus "
    "`(PTS + REB + AST + STL + BLK - (FGA - FGM) - (FTA - FTM) - TOV) / GP` "
    "(bukan PER, Win Shares, atau BPM karena data tersebut tidak tersedia di `nba_api`). "
    "Pemain berstatus **Aktif** (memiliki data musim 2026-27) diberi label karena kariernya belum selesai."
)

missing_files = [p for p in (DRAFT_FILE, CAREER_FILE) if not p.exists()]
if missing_files:
    st.error(
        "File data mentah belum lengkap:\n"
        + "\n".join(f"- `{p.relative_to(ROOT)}`" for p in missing_files)
        + "\n\nJalankan script fetch dari root project:\n"
        "1. `python utils/fetch_draft.py`\n"
        "2. `python utils/fetch_career_stats.py`\n"
        "3. `python utils/fetch_awards.py`\n"
        "4. `python utils/fetch_headshots.py`"
    )
    st.stop()

try:
    base_df, info = load_base_metrics()
except Exception as exc:
    st.error(f"Gagal memproses data mentah: {exc}")
    st.stop()

# Sidebar: Filter & Bobot Skor Prestasi
st.sidebar.header("⚙️ Filter Data")
min_yr = int(base_df["DRAFT_YEAR"].min()) if not base_df.empty else 1990
max_yr = int(base_df["DRAFT_YEAR"].max()) if not base_df.empty else 2025
if min_yr == max_yr:
    draft_range = (min_yr, max_yr)
    st.sidebar.caption(f"Tahun draft tersedia saat ini: {min_yr}")
else:
    draft_range = st.sidebar.slider(
        "Rentang tahun draft",
        min_value=min_yr,
        max_value=max_yr,
        value=(min_yr, max_yr),
    )

min_games = st.sidebar.slider(
    "Minimal game karier (GP)",
    min_value=0,
    max_value=1000,
    value=DEFAULT_MIN_CAREER_GAMES,
    step=50,
    help="Dipakai untuk menyaring pemain dan menghitung peringkat gabungan.",
)

status_filter = st.sidebar.selectbox(
    "Status pemain",
    options=["Semua", "Aktif", "Pensiun / Tidak Aktif"],
)

st.sidebar.divider()
st.sidebar.header("📊 Opsi Grafik 1")
x_col = st.sidebar.selectbox(
    "Sumbu X",
    options=list(X_AXIS_OPTIONS.keys()),
    format_func=lambda k: X_AXIS_OPTIONS[k][0],
    index=0,
)
y_col = st.sidebar.selectbox(
    "Sumbu Y",
    options=list(Y_AXIS_OPTIONS.keys()),
    format_func=lambda k: Y_AXIS_OPTIONS[k][0],
    index=0,
)
top_n_photos = st.sidebar.slider(
    "Jumlah foto pemain teratas (Grafik 1)",
    min_value=0,
    max_value=50,
    value=30,
    step=5,
)

st.sidebar.divider()
st.sidebar.header("🏅 Bobot Skor Prestasi (Subjektif)")
if st.sidebar.button("Reset ke bobot awal"):
    for k, v in DEFAULT_AWARD_WEIGHTS.items():
        st.session_state[f"w_{k}"] = float(v)

custom_weights: dict[str, float] = {}
for k, default_v in DEFAULT_AWARD_WEIGHTS.items():
    custom_weights[k] = st.sidebar.number_input(
        AWARD_LABELS_ID[k],
        min_value=0.0,
        max_value=50.0,
        value=float(st.session_state.get(f"w_{k}", default_v)),
        step=0.5,
        key=f"w_{k}",
    )

# Hitung ulang skor & peringkat sesuai bobot dan minimal game di sidebar
scored_df = apply_weights_and_ranks(base_df, weights=custom_weights, min_games=min_games)

# Terapkan filter tampilan
mask = (
    (scored_df["DRAFT_YEAR"] >= draft_range[0])
    & (scored_df["DRAFT_YEAR"] <= draft_range[1])
    & (scored_df["GP"] >= min_games)
)
if status_filter != "Semua":
    mask = mask & (scored_df["status"] == status_filter)

filtered_df = scored_df[mask].copy()

# Ringkasan KPI atas
c1, c2, c3, c4 = st.columns(4)
c1.metric("Total pemain draft (1990–2025)", f"{info['draft_total_players']:,}")
c2.metric("Pemain lolos filter", f"{len(filtered_df):,}")
if not filtered_df.empty:
    top_player = filtered_df.iloc[0]
    c3.metric(
        "Peringkat #1 (filter aktif)",
        top_player["PLAYER_NAME"],
        f"Draft {int(top_player['DRAFT_YEAR'])} (#{int(top_player['OVERALL_PICK'])}) · {top_player['status']}",
        delta_color="off",
    )
    active_cnt = int(filtered_df["is_active"].sum())
    c4.metric("Pemain aktif lolos filter", f"{active_cnt:,} dari {len(filtered_df):,}")
else:
    c3.metric("Peringkat #1 (filter aktif)", "-")
    c4.metric("Pemain aktif lolos filter", "0")

tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "🏀 Semua pemain",
    "🏆 Terbaik tiap angkatan",
    "📅 Per tahun draft",
    "🏅 Adu angkatan draft",
    "📋 Tabel dan bobot",
])

with tab1:
    st.subheader("Sebaran Statistik Karier Pemain Draft NBA")
    st.caption(
        f"Menampilkan {len(filtered_df):,} pemain dengan minimal {min_games} game karier "
        f"(foto ditampilkan untuk {min(top_n_photos, len(filtered_df))} pemain teratas menurut peringkat gabungan; "
        "ukuran titik sebanding dengan total menit karier)."
    )
    fig1 = create_scatter_plotly(
        filtered_df,
        x_col=x_col,
        y_col=y_col,
        top_n_photos=top_n_photos,
        title=f"{X_AXIS_OPTIONS[x_col][0]} vs {Y_AXIS_OPTIONS[y_col][0]} (Draft {draft_range[0]}–{draft_range[1]})",
    )
    st.plotly_chart(fig1, width="stretch")

with tab2:
    st.subheader("Pemain Terbaik dari Tiap Angkatan Draft (1990–2025)")
    best_metric = st.selectbox(
        "Pilih ukuran pemain terbaik tiap angkatan",
        options=list(BEST_METRIC_OPTIONS.keys()),
        format_func=lambda k: BEST_METRIC_OPTIONS[k][0],
        index=3,
    )

    # Gunakan semua pemain yang memenuhi min_games (dan filter status jika dipilih)
    draft_pool = scored_df[scored_df["GP"] >= min_games].copy()
    if status_filter != "Semua":
        draft_pool = draft_pool[draft_pool["status"] == status_filter]
    best_df = select_best_per_draft_year(draft_pool, metric_col=best_metric)

    if best_df.empty:
        st.warning("Belum ada angkatan draft yang memiliki pemain memenuhi batas minimal game.")
    else:
        metric_label, metric_fmt, ascending = BEST_METRIC_OPTIONS[best_metric]
        top_row = best_df.sort_values(best_metric, ascending=ascending).iloc[0]
        outside_top5 = best_df[best_df["OVERALL_PICK"].fillna(99) > 5].copy()

        m1, m2, m3 = st.columns(3)
        m1.metric(
            "Angkatan tertinggi (ukuran terpilih)",
            f"Draft {int(top_row['DRAFT_YEAR'])}",
            f"{top_row['PLAYER_NAME']} ({format(top_row[best_metric], metric_fmt)})",
            delta_color="off",
        )
        m2.metric(
            "Angkatan tercakup",
            f"{len(best_df)} dari 36 tahun",
            f"Batas minimal {min_games} game",
            delta_color="off",
        )
        m3.metric(
            "Terbaik di luar 5 pick teratas",
            f"{len(outside_top5)} angkatan",
        )

        st.caption(
            "Setiap titik menampilkan pemain terbaik dari angkatan draft tersebut berdasarkan ukuran yang dipilih "
            "(beserta label nama belakang dan nomor pick). Grafik bersifat deskriptif."
        )
        fig2 = create_best_by_draft_plotly(best_df, metric_col=best_metric)
        st.plotly_chart(fig2, width="stretch")

        if not outside_top5.empty:
            with st.expander(f"Daftar pemain terbaik angkatan yang dipilih di luar 5 pick teratas ({len(outside_top5)} pemain)"):
                show_out5 = outside_top5[
                    ["DRAFT_YEAR", "PLAYER_NAME", "OVERALL_PICK", best_metric, "GP", "ppg", "achievement_score", "status"]
                ].copy()
                st.dataframe(show_out5, hide_index=True, width="stretch")

        st.markdown("#### Ekspor PNG 1080×1350 px (Rasio 4:5)")
        png_fig = create_best_by_draft_png(
            best_df,
            metric_col=best_metric,
            min_games=min_games,
            output_path=BEST_BY_DRAFT_PNG,
        )
        png_bytes = fig_to_png_bytes(png_fig, BEST_BY_DRAFT_PNG)
        col_btn, col_prev = st.columns([1, 2])
        with col_btn:
            st.download_button(
                label="⬇ Download PNG Grafik 2 (1080×1350)",
                data=png_bytes,
                file_name=f"best_by_draft_{best_metric}.png",
                mime="image/png",
            )
            st.caption(f"Tersimpan juga di `{BEST_BY_DRAFT_PNG.relative_to(ROOT)}`.")
        with col_prev:
            with st.expander("Pratinjau PNG 1080×1350 px", expanded=False):
                st.image(png_bytes, width="stretch")

with tab3:
    st.subheader("Analisis per Tahun Draft")
    avail_years = sorted(scored_df["DRAFT_YEAR"].unique().tolist(), reverse=True)
    if not avail_years:
        st.warning("Belum ada data tahun draft dengan statistik NBA.")
    else:
        selected_year = st.selectbox("Pilih tahun draft", options=avail_years, index=0)
        year_all = scored_df[scored_df["DRAFT_YEAR"] == selected_year].copy()
        year_elig = year_all[year_all["GP"] >= min_games].copy()

        # Jika angkatan sangat baru belum punya pemain >= min_games, tampilkan semua yg sudah main
        using_fallback_all = False
        if year_elig.empty:
            year_plot = year_all.sort_values(["career_eff_total", "GP"], ascending=[False, False]).copy()
            using_fallback_all = True
        else:
            year_plot = year_elig.sort_values(["combined_rank", "career_eff_total"], ascending=[True, False]).copy()

        best_yr_player = year_plot.iloc[0] if not year_plot.empty else None
        max_champs_row = year_all.sort_values(["cnt_champion", "GP"], ascending=[False, False]).iloc[0] if not year_all.empty else None
        longevity_10plus = int((year_all["seasons_played"] >= 10).sum())

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Pemain bermain di NBA", f"{len(year_all)}")
        if best_yr_player is not None:
            k2.metric(
                "Pemain terbaik angkatan",
                best_yr_player["PLAYER_NAME"],
                f"Pick #{int(best_yr_player['OVERALL_PICK'])} · {best_yr_player['status']}",
                delta_color="off",
            )
        if max_champs_row is not None:
            champ_n = int(max_champs_row["cnt_champion"])
            k3.metric(
                "Juara NBA terbanyak",
                f"{champ_n} cincin" if champ_n > 0 else "0 cincin",
                max_champs_row["PLAYER_NAME"] if champ_n > 0 else "Belum ada juara NBA",
                delta_color="off",
            )
        k4.metric("Bertahan 10+ musim", f"{longevity_10plus} pemain")

        if using_fallback_all:
            st.caption(
                f"Catatan: Belum ada pemain angkatan {selected_year} yang mencapai {min_games} game; "
                "grafik & tabel sementara menampilkan seluruh pemain yang sudah bermain di NBA, diurutkan dari total efisiensi karier."
            )
        else:
            st.caption(
                f"Menampilkan scatter PPG vs MPG untuk angkatan draft {selected_year} "
                f"(foto untuk 10 pemain teratas dari {len(year_plot)} pemain dengan ≥ {min_games} game)."
            )

        fig3 = create_scatter_plotly(
            year_plot,
            x_col="ppg",
            y_col="mpg",
            top_n_photos=10,
            title=f"PPG vs MPG Pemain Angkatan Draft {selected_year}",
        )
        st.plotly_chart(fig3, width="stretch")

        st.markdown(f"#### Top 10 Pemain Angkatan Draft {selected_year}")
        top10 = year_plot.head(10).copy()
        top10["peringkat_angkatan"] = range(1, len(top10) + 1)
        top10_cols = [
            "peringkat_angkatan",
            "PLAYER_NAME",
            "OVERALL_PICK",
            "GP",
            "ppg",
            "mpg",
            "eff_pg",
            "achievement_score",
            "status",
        ]
        st.dataframe(
            top10[top10_cols],
            hide_index=True,
            width="stretch",
            column_config={
                "peringkat_angkatan": st.column_config.NumberColumn("Peringkat", format="%d"),
                "PLAYER_NAME": "Nama Pemain",
                "OVERALL_PICK": st.column_config.NumberColumn("No. Pick", format="%d"),
                "GP": st.column_config.NumberColumn("Game (GP)", format="%d"),
                "ppg": st.column_config.NumberColumn("PPG", format="%.1f"),
                "mpg": st.column_config.NumberColumn("MPG", format="%.1f"),
                "eff_pg": st.column_config.NumberColumn("Efisiensi/G", format="%.1f"),
                "achievement_score": st.column_config.NumberColumn("Skor Prestasi", format="%.1f"),
                "status": "Status",
            },
        )

with tab4:
    st.subheader("Adu Kualitas Angkatan Draft (Untuk Konten IG & Portofolio)")
    st.caption(
        "Menilai tiap angkatan secara menyeluruh dari 4 pilar: Star Power (prestasi puncak), "
        "Kedalaman (jumlah pemain All-Star unik, All-NBA, dan bertahan 10+ musim), "
        "Volume Produksi Karier, serta Draft Steal (di luar 5 pick teratas). Deskriptif dan tidak menyimpulkan sebab-akibat."
    )

    col_opt1, col_opt2, col_opt3 = st.columns(3)
    with col_opt1:
        class_metric = st.selectbox(
            "Urutkan angkatan berdasarkan",
            options=list(CLASS_METRIC_OPTIONS.keys()),
            format_func=lambda k: CLASS_METRIC_OPTIONS[k][0],
            index=0,
        )
    with col_opt2:
        mature_only = st.checkbox(
            f"Fokus angkatan matang saja (≤ {DEFAULT_MATURE_CUTOFF_YEAR})",
            value=False,
            help="Angkatan setelah 2016 masih aktif mengumpulkan volume & penghargaan.",
        )
    with col_opt3:
        mature_cutoff = st.number_input(
            "Batas tahun angkatan matang",
            min_value=2000,
            max_value=2024,
            value=DEFAULT_MATURE_CUTOFF_YEAR,
            step=1,
        )

    class_df = compute_draft_class_rankings(scored_df, mature_cutoff_year=int(mature_cutoff))
    if mature_only and not class_df.empty:
        class_view_df = class_df[class_df["DRAFT_YEAR"] <= int(mature_cutoff)].copy()
    else:
        class_view_df = class_df.copy()

    if class_view_df.empty:
        st.warning("Belum ada data angkatan draft untuk ditampilkan.")
    else:
        metric_lbl, metric_fmt = CLASS_METRIC_OPTIONS[class_metric]
        top_cls = class_view_df.sort_values(
            [class_metric, "total_achievement_score", "all_star_players"],
            ascending=[False, False, False],
        ).iloc[0]
        deepest_cls = class_view_df.sort_values(
            ["all_star_players", "players_10plus_seasons"], ascending=[False, False]
        ).iloc[0]
        steal_cls = class_view_df.sort_values(
            ["steals_outside_top5_allstar", "total_achievement_score"], ascending=[False, False]
        ).iloc[0]

        cm1, cm2, cm3 = st.columns(3)
        cm1.metric(
            "Angkatan #1 (ukuran terpilih)",
            f"Draft {int(top_cls['DRAFT_YEAR'])}",
            f"{format(top_cls[class_metric], metric_fmt)} · Terbaik: {top_cls['best_player_name']}",
            delta_color="off",
        )
        cm2.metric(
            "Angkatan paling dalam (All-Star terbanyak)",
            f"Draft {int(deepest_cls['DRAFT_YEAR'])}",
            f"{int(deepest_cls['all_star_players'])} All-Star unik · {int(deepest_cls['players_10plus_seasons'])} pemain 10+ musim",
            delta_color="off",
        )
        cm3.metric(
            "All-Star terbanyak di luar Top 5 pick",
            f"Draft {int(steal_cls['DRAFT_YEAR'])}",
            f"{int(steal_cls['steals_outside_top5_allstar'])} pemain · Steal terbaik: {steal_cls['best_steal_name']}",
            delta_color="off",
        )

        fig_cls = create_class_ranking_plotly(class_view_df, metric_col=class_metric, top_n=12)
        st.plotly_chart(fig_cls, width="stretch")

        st.markdown("#### Perbandingan Head-to-Head Antar Angkatan Pilihan")
        avail_cls_years = sorted(class_df["DRAFT_YEAR"].astype(int).tolist())
        preferred_defaults = [y for y in (1996, 2003, 2009, 2018) if y in avail_cls_years]
        if not preferred_defaults:
            preferred_defaults = avail_cls_years[: min(3, len(avail_cls_years))]

        selected_compare = st.multiselect(
            "Pilih 2–4 angkatan draft untuk dibandingkan (mis. 1996 vs 2003 vs 2009)",
            options=avail_cls_years,
            default=preferred_defaults,
            max_selections=5,
        )
        if selected_compare:
            fig_cmp = create_class_comparison_plotly(class_df, selected_compare)
            st.plotly_chart(fig_cmp, width="stretch")

            cmp_tbl = class_df[class_df["DRAFT_YEAR"].isin(selected_compare)].sort_values("DRAFT_YEAR")
            st.dataframe(
                cmp_tbl[
                    [
                        "class_rank",
                        "DRAFT_YEAR",
                        "class_maturity",
                        "class_composite_score",
                        "star_power_score",
                        "depth_score",
                        "volume_score",
                        "all_star_players",
                        "players_10plus_seasons",
                        "total_mvp",
                        "total_championships",
                        "best_player_name",
                        "best_steal_name",
                    ]
                ],
                hide_index=True,
                width="stretch",
                column_config={
                    "class_rank": st.column_config.NumberColumn("Peringkat", format="%d"),
                    "DRAFT_YEAR": st.column_config.NumberColumn("Tahun Draft", format="%d"),
                    "class_maturity": "Status Kematangan",
                    "class_composite_score": st.column_config.NumberColumn("Skor Komposit", format="%.1f"),
                    "star_power_score": st.column_config.NumberColumn("Star Power", format="%.1f"),
                    "depth_score": st.column_config.NumberColumn("Depth", format="%.1f"),
                    "volume_score": st.column_config.NumberColumn("Volume", format="%.1f"),
                    "all_star_players": st.column_config.NumberColumn("All-Star Unik", format="%d"),
                    "players_10plus_seasons": st.column_config.NumberColumn("10+ Musim", format="%d"),
                    "total_mvp": st.column_config.NumberColumn("MVP", format="%d"),
                    "total_championships": st.column_config.NumberColumn("Cincin Juara", format="%d"),
                    "best_player_name": "Pemain Terbaik",
                    "best_steal_name": "Steal Terbaik (>Pick 5)",
                },
            )

        st.markdown("#### Ekspor PNG Siap IG Carousel 1080×1350 px (Rasio 4:5)")
        cls_png_fig = create_class_ranking_png(
            class_view_df,
            metric_col=class_metric,
            top_n=10,
            output_path=CLASS_RANKING_PNG,
        )
        cls_png_bytes = fig_to_png_bytes(cls_png_fig, CLASS_RANKING_PNG)
        col_cbtn, col_cprev = st.columns([1, 2])
        with col_cbtn:
            st.download_button(
                label="⬇ Download PNG Peringkat Angkatan (1080×1350)",
                data=cls_png_bytes,
                file_name=f"best_draft_classes_{class_metric}.png",
                mime="image/png",
            )
            st.download_button(
                label="⬇ Download CSV Peringkat Angkatan (draft_class_rankings.csv)",
                data=class_df.to_csv(index=False).encode("utf-8"),
                file_name="draft_class_rankings.csv",
                mime="text/csv",
            )
            st.caption(f"PNG tersimpan di `{CLASS_RANKING_PNG.relative_to(ROOT)}` dan CSV dasar di `{CLASS_OUT_FILE.relative_to(ROOT)}`.")
        with col_cprev:
            with st.expander("Pratinjau PNG Top 10 Angkatan (1080×1350 px)", expanded=False):
                st.image(cls_png_bytes, width="stretch")

with tab5:
    st.subheader("Tabel Lengkap Pemain & Transparansi Bobot Prestasi")
    st.caption(
        f"Data dasar tersimpan di `{OUT_FILE.relative_to(ROOT)}`. "
        "Tabel di bawah mengikuti filter dan bobot aktif di sidebar."
    )

    col_w1, col_w2 = st.columns(2)
    with col_w1:
        st.markdown("**Bobot Skor Prestasi yang Aktif Saat Ini**")
        weights_tbl = pd.DataFrame(
            [
                {"Kategori": AWARD_LABELS_ID[k], "Bobot": custom_weights[k]}
                for k in DEFAULT_AWARD_WEIGHTS
            ]
        )
        st.dataframe(weights_tbl, hide_index=True, width="stretch")

    with col_w2:
        st.markdown("**Kategori Penghargaan di Data yang Tidak Terpetakan (Bobot = 0)**")
        unmapped_df: pd.DataFrame = info["unmapped_awards"]
        if unmapped_df.empty:
            st.success("Semua kategori penghargaan di `player_awards.csv` sudah terpetakan.")
        else:
            st.dataframe(
                unmapped_df.rename(
                    columns={
                        "DESCRIPTION": "Nama Kategori Asli (DESCRIPTION)",
                        "ALL_NBA_TEAM_NUMBER": "Tim",
                        "jumlah": "Jumlah Baris",
                    }
                ),
                hide_index=True,
                width="stretch",
            )

    display_cols = [
        "combined_rank",
        "PLAYER_NAME",
        "DRAFT_YEAR",
        "OVERALL_PICK",
        "TEAM_ABBREVIATION",
        "status",
        "GP",
        "seasons_played",
        "ppg",
        "mpg",
        "rpg",
        "apg",
        "ts_pct",
        "eff_pg",
        "peak_eff_pg",
        "peak_season",
        "career_eff_total",
        "achievement_score",
        "awards_summary",
    ]
    st.dataframe(
        filtered_df[display_cols],
        hide_index=True,
        width="stretch",
        column_config={
            "combined_rank": st.column_config.NumberColumn("Peringkat Gabungan", format="%d"),
            "PLAYER_NAME": "Nama Pemain",
            "DRAFT_YEAR": st.column_config.NumberColumn("Tahun Draft", format="%d"),
            "OVERALL_PICK": st.column_config.NumberColumn("No. Pick", format="%d"),
            "TEAM_ABBREVIATION": "Tim Draft",
            "status": "Status",
            "GP": st.column_config.NumberColumn("GP", format="%d"),
            "seasons_played": st.column_config.NumberColumn("Musim", format="%d"),
            "ppg": st.column_config.NumberColumn("PPG", format="%.1f"),
            "mpg": st.column_config.NumberColumn("MPG", format="%.1f"),
            "rpg": st.column_config.NumberColumn("RPG", format="%.1f"),
            "apg": st.column_config.NumberColumn("APG", format="%.1f"),
            "ts_pct": st.column_config.NumberColumn("TS%", format="%.1f%%"),
            "eff_pg": st.column_config.NumberColumn("Efisiensi/G", format="%.1f"),
            "peak_eff_pg": st.column_config.NumberColumn("Puncak Efisiensi/G", format="%.1f"),
            "peak_season": "Musim Puncak",
            "career_eff_total": st.column_config.NumberColumn("Total Efisiensi Karier", format="%,.0f"),
            "achievement_score": st.column_config.NumberColumn("Skor Prestasi", format="%.1f"),
            "awards_summary": "Ringkasan Penghargaan",
        },
    )

    st.download_button(
        label="⬇ Download CSV Hasil Filter (draft_players_filtered.csv)",
        data=filtered_df.to_csv(index=False).encode("utf-8"),
        file_name="draft_players_filtered.csv",
        mime="text/csv",
    )
