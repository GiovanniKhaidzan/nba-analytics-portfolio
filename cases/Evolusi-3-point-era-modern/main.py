"""
Evolusi 3-Point NBA (1984-85 sampai sekarang)
Letakkan file ini di folder cases/, jalankan dari root project:
    streamlit run cases/three_point_app.py
"""
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent.parent
RAW = ROOT / "data" / "raw"

st.set_page_config(page_title="Evolusi 3-Point NBA", page_icon="🏀", layout="wide")


# ------------------------------------------------------------------ DATA
@st.cache_data
def load_data():
    teams = pd.read_csv(RAW / "team_history.csv")
    players = pd.read_csv(RAW / "top_shooters_1984_2025.csv")

    # Era Jordan sampai sekarang
    teams = teams[teams["YEAR"] >= "1984-85"].copy()
    teams["TEAM"] = teams["TEAM_CITY"] + " " + teams["TEAM_NAME"]

    # Tren liga per musim
    liga = (
        teams.groupby("YEAR")
        .agg(GP=("GP", "sum"), FGA=("FGA", "sum"),
             FG3A=("FG3A", "sum"), FG3M=("FG3M", "sum"))
        .reset_index()
    )
    # GP dijumlah dari semua tim = total "team-game", jadi sudah per tim per game
    liga["3PA_per_game"] = liga["FG3A"] / liga["GP"]
    liga["3PM_per_game"] = liga["FG3M"] / liga["GP"]
    liga["3P_pct"] = liga["FG3M"] / liga["FG3A"]
    liga["3PA_rate"] = liga["FG3A"] / liga["FGA"]
    liga["lonjakan"] = liga["3PA_per_game"].diff()
    liga["START"] = liga["YEAR"].str[:4].astype(int)

    # Tim teratas per musim (berdasarkan 3PA)
    top_tim = teams.loc[teams.groupby("YEAR")["FG3A"].idxmax(),
                        ["YEAR", "TEAM", "FG3A"]]
    top_tim.columns = ["YEAR", "TOP_TEAM", "TOP_TEAM_3PA"]

    # Pemain teratas per musim (berdasarkan 3PM)
    team_col = "TEAM" if "TEAM" in players.columns else "TEAM_ABBREVIATION"
    players = players.rename(columns={team_col: "PLAYER_TEAM"})
    top_pemain = players.loc[players.groupby("SEASON")["FG3M"].idxmax(),
                             ["SEASON", "PLAYER", "PLAYER_TEAM", "FG3M"]]
    top_pemain.columns = ["YEAR", "TOP_PLAYER", "TOP_PLAYER_TEAM", "TOP_PLAYER_3PM"]

    cerita = (liga.merge(top_tim, on="YEAR", how="left")
                  .merge(top_pemain, on="YEAR", how="left"))
    return cerita, teams, players


try:
    cerita, teams, players = load_data()
except FileNotFoundError as e:
    st.error(f"File data tidak ditemukan: {e.filename}\n\n"
             "Jalankan dulu `python utils/fetch_data.py` dari root project.")
    st.stop()


# ------------------------------------------------------------------ HELPER
EVENTS = [
    # (x0, x1, label) pakai tahun awal musim
    (1993.5, 1996.5, "Garis 3 poin dipendekkan<br>(1994-97)"),
]
EVENT_LINES = [
    (2015, "Warriors 73 menang<br>(2015-16)"),
    (2018, "Era Rockets/Harden<br>(2018-19)"),
]


def trend_figure(df, y_col="3PA_per_game", y_title="3PA per game per tim",
                 highlight=None):
    df = df.copy()
    df["TOP_TEAM"] = df["TOP_TEAM"].fillna("-")
    df["TOP_PLAYER"] = df["TOP_PLAYER"].fillna("-")
    df["TOP_PLAYER_TEAM"] = df["TOP_PLAYER_TEAM"].fillna("")

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=df["START"], y=df[y_col], mode="lines+markers",
        line=dict(width=3), marker=dict(size=7),
        customdata=df[["YEAR", "TOP_TEAM", "TOP_PLAYER", "TOP_PLAYER_TEAM",
                       "TOP_PLAYER_3PM", "3P_pct"]].values,
        hovertemplate=(
            "<b>Musim %{customdata[0]}</b><br>"
            + y_title + ": %{y:.1f}<br>"
            "3P%% liga: %{customdata[5]:.1%}<br>"
            "🏀 Tim terbanyak nembak 3: %{customdata[1]}<br>"
            "👤 Pemain 3PM terbanyak: %{customdata[2]} "
            "(%{customdata[3]}, %{customdata[4]:.0f})"
            "<extra></extra>"
        ),
        name="Liga",
    ))

    for x0, x1, label in EVENTS:
        fig.add_vrect(x0=x0, x1=x1, opacity=0.12, line_width=0,
                      annotation_text=label, annotation_position="top left",
                      annotation_font_size=10)
    for x, label in EVENT_LINES:
        fig.add_vline(x=x, line_dash="dot", opacity=0.5,
                      annotation_text=label, annotation_position="top left",
                      annotation_font_size=10)

    if highlight is not None:
        r = df[df["YEAR"] == highlight]
        if not r.empty:
            fig.add_trace(go.Scatter(
                x=r["START"], y=r[y_col], mode="markers",
                marker=dict(size=16, color="red", symbol="circle-open",
                            line=dict(width=3)),
                hoverinfo="skip", showlegend=False,
            ))

    tick_idx = df["START"].tolist()[::3]
    fig.update_layout(
        height=480, margin=dict(t=30, b=10),
        xaxis=dict(tickmode="array", tickvals=tick_idx,
                   ticktext=df.set_index("START").loc[tick_idx, "YEAR"].tolist(),
                   title="Musim"),
        yaxis_title=y_title, showlegend=False, hovermode="closest",
    )
    return fig


def fmt_delta(cur, prev, suffix="", pct=False):
    if prev is None or pd.isna(prev):
        return None
    d = (cur - prev) * (100 if pct else 1)
    return f"{d:+.1f}{suffix}"


# ------------------------------------------------------------------ SIDEBAR
st.sidebar.title("🏀 Filter")
semua_musim = cerita["YEAR"].tolist()
rentang = st.sidebar.select_slider(
    "Rentang musim", options=semua_musim,
    value=(semua_musim[0], semua_musim[-1]),
)
metrik = st.sidebar.radio(
    "Metrik tren",
    ["3PA per game", "3PM per game", "3P% liga", "Porsi 3PA dari total FGA"],
)
METRIK_MAP = {
    "3PA per game": ("3PA_per_game", "3PA per game per tim"),
    "3PM per game": ("3PM_per_game", "3PM per game per tim"),
    "3P% liga": ("3P_pct", "3P% liga"),
    "Porsi 3PA dari total FGA": ("3PA_rate", "Porsi 3PA dari total FGA"),
}
y_col, y_title = METRIK_MAP[metrik]

mask = (cerita["YEAR"] >= rentang[0]) & (cerita["YEAR"] <= rentang[1])
cerita_f = cerita[mask].reset_index(drop=True)

# ------------------------------------------------------------------ HEADER
st.title("Evolusi 3-Point NBA")
st.caption("Dari era Jordan sampai sekarang: kapan NBA mulai banyak nembak 3 poin, "
           "dan tim serta pemain mana yang memimpinnya.")

tab1, tab2, tab3 = st.tabs(["📈 Tren liga", "🔍 Per musim", "📋 Tabel cerita"])

# ------------------------------------------------------------------ TAB 1
with tab1:
    awal, akhir = cerita_f.iloc[0], cerita_f.iloc[-1]
    c1, c2, c3 = st.columns(3)
    c1.metric(f"3PA/game {awal['YEAR']}", f"{awal['3PA_per_game']:.1f}")
    c2.metric(f"3PA/game {akhir['YEAR']}", f"{akhir['3PA_per_game']:.1f}")
    naik = (akhir["3PA_per_game"] / awal["3PA_per_game"] - 1) * 100
    c3.metric("Kenaikan", f"{naik:,.0f}%")

    st.plotly_chart(
        trend_figure(cerita_f, y_col, y_title), use_container_width=True
    )
    st.caption("Arahkan mouse ke titik untuk melihat tim dan pemain teratas musim itu.")

    st.subheader("Musim dengan lonjakan 3PA terbesar")
    lonj = (cerita_f.dropna(subset=["lonjakan"])
            .sort_values("lonjakan", ascending=False).head(5))
    st.dataframe(
        lonj[["YEAR", "3PA_per_game", "lonjakan", "TOP_TEAM", "TOP_PLAYER"]]
        .rename(columns={"YEAR": "Musim", "3PA_per_game": "3PA/game",
                         "lonjakan": "Naik dari musim lalu",
                         "TOP_TEAM": "Tim teratas",
                         "TOP_PLAYER": "Pemain teratas"}),
        hide_index=True, use_container_width=True,
        column_config={
            "3PA/game": st.column_config.NumberColumn(format="%.1f"),
            "Naik dari musim lalu": st.column_config.NumberColumn(format="+%.1f"),
        },
    )

# ------------------------------------------------------------------ TAB 2
with tab2:
    musim = st.select_slider("Pilih musim", options=cerita_f["YEAR"].tolist(),
                             value=cerita_f["YEAR"].iloc[-1])
    row = cerita[cerita["YEAR"] == musim].iloc[0]
    prev = cerita[cerita["START"] == row["START"] - 1]
    p = prev.iloc[0] if not prev.empty else None

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("3PA per game per tim", f"{row['3PA_per_game']:.1f}",
              fmt_delta(row["3PA_per_game"], None if p is None else p["3PA_per_game"]))
    k2.metric("3P% liga", f"{row['3P_pct']:.1%}",
              fmt_delta(row["3P_pct"], None if p is None else p["3P_pct"], " pt", pct=True))
    k3.metric("Tim paling banyak nembak 3", str(row["TOP_TEAM"]),
              f"{row['TOP_TEAM_3PA']:.0f} 3PA" if pd.notna(row["TOP_TEAM_3PA"]) else None,
              delta_color="off")
    k4.metric("Pemain 3PM terbanyak", str(row["TOP_PLAYER"]),
              f"{row['TOP_PLAYER_TEAM']} | {row['TOP_PLAYER_3PM']:.0f} 3PM"
              if pd.notna(row["TOP_PLAYER_3PM"]) else None,
              delta_color="off")

    st.plotly_chart(
        trend_figure(cerita, y_col, y_title, highlight=musim),
        use_container_width=True,
    )

    col_a, col_b = st.columns(2)

    # Top 10 tim
    with col_a:
        st.subheader(f"Top 10 tim (3PA), {musim}")
        t = teams[teams["YEAR"] == musim].nlargest(10, "FG3A").sort_values("FG3A")
        t["Peringkat"] = ["Teratas" if v == t["FG3A"].max() else "Lainnya"
                          for v in t["FG3A"]]
        fig_t = px.bar(
            t, x="FG3A", y="TEAM", orientation="h", text="FG3A",
            color="Peringkat",
            color_discrete_map={"Teratas": "#e4572e", "Lainnya": "#8fa3b8"},
            hover_data={"FG3M": True, "FG3_PCT": ":.1%", "Peringkat": False},
            labels={"FG3A": "Percobaan 3 poin", "TEAM": ""},
        )
        fig_t.update_layout(height=450, showlegend=False, margin=dict(t=10))
        st.plotly_chart(fig_t, use_container_width=True)

    # Top 10 pemain
    with col_b:
        st.subheader(f"Top 10 pemain (3PM), {musim}")
        pl = players[players["SEASON"] == musim].nlargest(10, "FG3M").sort_values("FG3M")
        if pl.empty:
            st.info("Data pemain untuk musim ini tidak tersedia.")
        else:
            pl["LABEL"] = pl["PLAYER"] + " (" + pl["PLAYER_TEAM"].astype(str) + ")"
            pl["Peringkat"] = ["Teratas" if v == pl["FG3M"].max() else "Lainnya"
                               for v in pl["FG3M"]]
            hover = {"Peringkat": False}
            if "FG3A" in pl.columns:
                hover["FG3A"] = True
            if "FG3_PCT" in pl.columns:
                hover["FG3_PCT"] = ":.1%"
            fig_p = px.bar(
                pl, x="FG3M", y="LABEL", orientation="h", text="FG3M",
                color="Peringkat",
                color_discrete_map={"Teratas": "#e4572e", "Lainnya": "#8fa3b8"},
                hover_data=hover,
                labels={"FG3M": "3 poin masuk", "LABEL": ""},
            )
            fig_p.update_layout(height=450, showlegend=False, margin=dict(t=10))
            st.plotly_chart(fig_p, use_container_width=True)

# ------------------------------------------------------------------ TAB 3
with tab3:
    tabel = cerita_f[[
        "YEAR", "3PA_per_game", "3PM_per_game", "3P_pct", "3PA_rate",
        "TOP_TEAM", "TOP_TEAM_3PA", "TOP_PLAYER", "TOP_PLAYER_TEAM", "TOP_PLAYER_3PM",
    ]]
    st.dataframe(
        tabel, hide_index=True, use_container_width=True,
        column_config={
            "YEAR": "Musim",
            "3PA_per_game": st.column_config.NumberColumn("3PA/game", format="%.1f"),
            "3PM_per_game": st.column_config.NumberColumn("3PM/game", format="%.1f"),
            "3P_pct": st.column_config.NumberColumn("3P%", format="%.3f"),
            "3PA_rate": st.column_config.NumberColumn("Porsi 3PA", format="%.3f"),
            "TOP_TEAM": "Tim teratas (3PA)",
            "TOP_TEAM_3PA": "3PA tim",
            "TOP_PLAYER": "Pemain teratas (3PM)",
            "TOP_PLAYER_TEAM": "Tim pemain",
            "TOP_PLAYER_3PM": "3PM pemain",
        },
    )
    st.download_button("⬇ Download CSV", tabel.to_csv(index=False).encode(),
                       "three_point_story.csv", "text/csv")