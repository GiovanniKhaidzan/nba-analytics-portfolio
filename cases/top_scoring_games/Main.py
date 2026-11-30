"""
cases/02_top_scoring_games/main.py

Top 10 game dengan poin individu tertinggi untuk setiap tim NBA yang ada sekarang.

Jalankan dari root project:
    streamlit run cases/02_top_scoring_games/main.py
"""
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st
from nba_api.stats.static import teams as static_teams

ROOT = Path(__file__).resolve().parent.parent.parent
RAW_FILE = ROOT / "data" / "raw" / "player_games_40plus.csv"
OUT_FILE = ROOT / "data" / "processed" / "top10_scoring_by_team.csv"

TOP_N = 10
HIGH = 50  # batas "game besar"
COLOR_MAP = {"Menang": "#2e9e5b", "Kalah": "#d6453d"}

# Nama tim lama (singkatan di data lama berbeda dengan singkatan sekarang)
HISTORICAL = {
    "SEA": "Seattle SuperSonics", "NJN": "New Jersey Nets", "VAN": "Vancouver Grizzlies",
    "NOH": "New Orleans Hornets", "NOK": "New Orleans/Oklahoma City Hornets",
    "CHH": "Charlotte Hornets (lama)", "CHA": "Charlotte Bobcats/Hornets",
    "SDC": "San Diego Clippers", "BUF": "Buffalo Braves", "KCK": "Kansas City Kings",
    "KCO": "Kansas City-Omaha Kings", "WSB": "Washington Bullets", "CAP": "Capital Bullets",
    "BAL": "Baltimore Bullets", "PHW": "Philadelphia Warriors", "SFW": "San Francisco Warriors",
    "SYR": "Syracuse Nationals", "STL": "St. Louis Hawks", "MLH": "Milwaukee Hawks",
    "TRI": "Tri-Cities Blackhawks", "CIN": "Cincinnati Royals", "ROC": "Rochester Royals",
    "MNL": "Minneapolis Lakers", "FTW": "Fort Wayne Pistons", "SDR": "San Diego Rockets",
    "NYN": "New York Nets", "CHZ": "Chicago Zephyrs", "CHP": "Chicago Packers",
    "NOJ": "New Orleans Jazz", "UTH": "Utah Jazz", "PHO": "Phoenix Suns",
}

st.set_page_config(page_title="Top Scoring Games per Tim", page_icon="🏀", layout="wide")


# ------------------------------------------------------------------ DATA
@st.cache_data
def load_data():
    df = pd.read_csv(RAW_FILE, parse_dates=["GAME_DATE"])

    # Hanya 30 tim yang ada sekarang, dicocokkan lewat TEAM_ID (riwayat franchise ikut)
    sekarang = pd.DataFrame(static_teams.get_teams())[["id", "full_name", "abbreviation"]]
    sekarang.columns = ["TEAM_ID", "TIM", "TIM_ABBR"]
    df = df.merge(sekarang, on="TEAM_ID", how="inner")

    # Nama lawan
    nama = {**HISTORICAL, **dict(zip(sekarang["TIM_ABBR"], sekarang["TIM"]))}
    df["OPP_ABBR"] = df["MATCHUP"].str.split().str[-1]
    df["LAWAN"] = df["OPP_ABBR"].map(nama).fillna(df["OPP_ABBR"])

    df["LOKASI"] = np.where(df["MATCHUP"].str.contains("vs.", regex=False), "Kandang", "Tandang")
    df["HASIL"] = df["WL"].map({"W": "Menang", "L": "Kalah"})
    df["MUSIM"] = df["SEASON"]

    # Top N per tim (poin tertinggi dulu; kalau seri, yang lebih lama dulu)
    top = (df.sort_values(["PTS", "GAME_DATE"], ascending=[False, True])
             .groupby("TIM").head(TOP_N).copy())
    top = top.sort_values(["TIM", "PTS", "GAME_DATE"], ascending=[True, False, True])
    top["PERINGKAT"] = top.groupby("TIM").cumcount() + 1

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    top.to_csv(OUT_FILE, index=False)
    return df, top


if not RAW_FILE.exists():
    st.error("Data belum ada. Jalankan dulu dari root project:\n\n"
             "`python utils/fetch_scoring_games.py`")
    st.stop()

df_all, top = load_data()
daftar_tim = sorted(top["TIM"].unique())

TABLE_COLS = ["PERINGKAT", "PLAYER_NAME", "PTS", "LAWAN", "LOKASI", "GAME_DATE", "MUSIM", "HASIL"]
COLUMN_CONFIG = {
    "PERINGKAT": st.column_config.NumberColumn("#", width="small"),
    "PLAYER_NAME": "Pemain",
    "PTS": st.column_config.NumberColumn("Poin", format="%d"),
    "LAWAN": "Lawan",
    "LOKASI": "Lokasi",
    "GAME_DATE": st.column_config.DateColumn("Tanggal", format="DD MMM YYYY"),
    "MUSIM": "Musim",
    "HASIL": "Hasil",
}

# ------------------------------------------------------------------ HEADER
st.title("🏀 Game Poin Tertinggi per Tim NBA")
st.caption("Top 10 game dengan poin individu tertinggi (musim reguler) untuk tiap tim yang ada "
           "sekarang. Riwayat franchise ikut dihitung, termasuk saat tim masih di kota lama.")

tab1, tab2, tab3 = st.tabs(["🏟 Per tim", "🏆 Rekor semua tim", "📋 Data lengkap"])

# ------------------------------------------------------------------ TAB 1
with tab1:
    default = daftar_tim.index("Golden State Warriors") if "Golden State Warriors" in daftar_tim else 0
    tim = st.selectbox("Pilih tim", daftar_tim, index=default)

    t = top[top["TIM"] == tim].sort_values("PERINGKAT")
    game_besar = df_all[(df_all["TIM"] == tim) & (df_all["PTS"] >= HIGH)]
    rekor = t.iloc[0]

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Rekor tim", f"{int(rekor['PTS'])} poin")
    k2.metric("Pemain rekor", rekor["PLAYER_NAME"])
    k3.metric(f"Game {HIGH}+ poin", len(game_besar))
    if len(game_besar):
        k4.metric(f"Menang saat {HIGH}+ poin", f"{(game_besar['WL'] == 'W').mean():.0%}")
    else:
        k4.metric(f"Menang saat {HIGH}+ poin", "-")

    st.caption(f"Rekor: {rekor['PLAYER_NAME']} melawan {rekor['LAWAN']} pada "
               f"{rekor['GAME_DATE']:%d %b %Y}, {rekor['HASIL'].lower()}.")

    chart = t.copy()
    chart["LABEL"] = (chart["PERINGKAT"].astype(str) + ". " + chart["PLAYER_NAME"] + " vs "
                      + chart["OPP_ABBR"] + " (" + chart["GAME_DATE"].dt.strftime("%Y") + ")")
    fig = px.bar(
        chart, x="PTS", y="LABEL", orientation="h", text="PTS",
        color="HASIL", color_discrete_map=COLOR_MAP,
        category_orders={"LABEL": chart["LABEL"].tolist()[::-1]},
        hover_data={"LAWAN": True, "LOKASI": True, "MUSIM": True, "LABEL": False},
        labels={"PTS": "Poin", "LABEL": "", "HASIL": "Hasil"},
    )
    fig.update_layout(height=420, margin=dict(t=10, b=10), legend_title_text="")
    st.plotly_chart(fig, use_container_width=True)

    st.dataframe(t[TABLE_COLS], hide_index=True, use_container_width=True,
                 column_config=COLUMN_CONFIG)

# ------------------------------------------------------------------ TAB 2
with tab2:
    st.subheader("Rekor poin satu game untuk tiap tim")
    rekor_tim = (top[top["PERINGKAT"] == 1]
                 .sort_values(["PTS", "GAME_DATE"], ascending=[False, True]))

    fig2 = px.bar(
        rekor_tim, x="PTS", y="TIM", orientation="h", text="PTS",
        color="HASIL", color_discrete_map=COLOR_MAP,
        category_orders={"TIM": rekor_tim["TIM"].tolist()[::-1]},
        hover_data={"PLAYER_NAME": True, "LAWAN": True, "MUSIM": True},
        labels={"PTS": "Poin", "TIM": "", "HASIL": "Hasil"},
    )
    fig2.update_layout(height=750, margin=dict(t=10, b=10), legend_title_text="")
    st.plotly_chart(fig2, use_container_width=True)

    st.dataframe(
        rekor_tim[["TIM", "PLAYER_NAME", "PTS", "LAWAN", "GAME_DATE", "HASIL"]],
        hide_index=True, use_container_width=True,
        column_config={"TIM": "Tim", **COLUMN_CONFIG},
    )

# ------------------------------------------------------------------ TAB 3
with tab3:
    min_pts = st.slider("Poin minimal", int(top["PTS"].min()), int(top["PTS"].max()), HIGH)
    tampil = top[top["PTS"] >= min_pts][["TIM"] + TABLE_COLS]
    st.caption(f"{len(tampil)} game")
    st.dataframe(tampil, hide_index=True, use_container_width=True,
                 column_config={"TIM": "Tim", **COLUMN_CONFIG})
    st.download_button("⬇ Download CSV", tampil.to_csv(index=False).encode(),
                       "top_scoring_games_by_team.csv", "text/csv")