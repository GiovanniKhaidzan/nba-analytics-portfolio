"""
cases/03_salary_tax/main.py

Batang bertumpuk per tim NBA: tiap kotak di dalam batang = satu pemain (nama + gajinya),
dan garis horizontal menunjukkan batas salary cap, luxury tax, serta apron.

Alur:
    utils/fetch_salaries.py  ->  data/raw/player_salaries_current.csv
    main.py (file ini)       ->  dashboard

Jalankan dari root project:
    streamlit run cases/03_salary_tax/main.py
"""
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent.parent
DATA_FILE = ROOT / "data" / "raw" / "player_salaries_current.csv"

# Default batas (juta dolar). Ganti lewat sidebar kalau angkanya berbeda di sumber resmi.
DEFAULT_CAP, DEFAULT_TAX, DEFAULT_APRON1, DEFAULT_APRON2 = 165.0, 201.0, 209.0, 222.0

KATEGORI = ["≥ $30 jt", "$15-30 jt", "$5-15 jt", "< $5 jt"]
WARNA = {"≥ $30 jt": "#1b4f9c", "$15-30 jt": "#4f86c6",
         "$5-15 jt": "#8fb4e3", "< $5 jt": "#cfdff3"}
SUFFIX = {"Jr.", "Sr.", "II", "III", "IV", "V"}

st.set_page_config(page_title="Gaji Tim NBA vs Luxury Tax", page_icon="💰", layout="wide")


# ------------------------------------------------------------------ DATA
def nama_pendek(nama):
    bagian = str(nama).split()
    while len(bagian) > 1 and bagian[-1] in SUFFIX:
        bagian = bagian[:-1]
    return bagian[-1]


@st.cache_data
def load_data():
    df = pd.read_csv(DATA_FILE)
    df = df.dropna(subset=["salary", "team"])
    df = df[df["salary"] > 0].copy()
    df["gaji_juta"] = df["salary"] / 1e6
    df["nama_pendek"] = df["player"].apply(nama_pendek)
    df["Kategori"] = pd.cut(
        df["gaji_juta"], bins=[0, 5, 15, 30, float("inf")], right=False,
        labels=["< $5 jt", "$5-15 jt", "$15-30 jt", "≥ $30 jt"],
    ).astype(str)
    return df.sort_values(["team", "gaji_juta"], ascending=[True, False])


if not DATA_FILE.exists():
    st.error("Data gaji belum ada. Jalankan dulu dari root project:\n\n"
             "`python utils/fetch_salaries.py`")
    st.stop()

df = load_data()

# ------------------------------------------------------------------ SIDEBAR
st.sidebar.title("💰 Batas gaji (juta $)")
cap = st.sidebar.number_input("Salary cap", value=DEFAULT_CAP, step=1.0)
tax = st.sidebar.number_input("Luxury tax", value=DEFAULT_TAX, step=1.0)
apron1 = st.sidebar.number_input("Apron 1", value=DEFAULT_APRON1, step=1.0)
apron2 = st.sidebar.number_input("Apron 2", value=DEFAULT_APRON2, step=1.0)
st.sidebar.caption("Angka default dari tracker salary cap musim 2026-27. "
                   "Cocokkan dengan Spotrac atau RealGM sebelum dipublikasikan.")

semua_tim = sorted(df["team"].unique())
pilih_tim = st.sidebar.multiselect("Tim yang ditampilkan", semua_tim, default=semua_tim)

# ------------------------------------------------------------------ RINGKASAN PER TIM
d = df[df["team"].isin(pilih_tim)]
ringkas = (d.groupby(["team", "team_alias"])
             .agg(total=("gaji_juta", "sum"), pemain=("player", "count"))
             .reset_index())
top_pemain = d.loc[d.groupby("team")["gaji_juta"].idxmax(), ["team", "player", "gaji_juta"]]
ringkas = ringkas.merge(top_pemain, on="team").rename(
    columns={"player": "pemain_termahal", "gaji_juta": "gaji_termahal"})
ringkas["selisih_pajak"] = ringkas["total"] - tax


def status(total):
    if total > apron2:
        return "Di atas apron 2"
    if total > apron1:
        return "Di atas apron 1"
    if total > tax:
        return "Di atas pajak"
    if total > cap:
        return "Di atas cap"
    return "Di bawah cap"


ringkas["status"] = ringkas["total"].apply(status)
ringkas = ringkas.sort_values("total", ascending=False).reset_index(drop=True)

# ------------------------------------------------------------------ HEADER
st.title("💰 Gaji Tim NBA vs Luxury Tax")
st.caption("Tiap batang = satu tim. Tiap kotak di dalamnya = satu pemain dengan gaji pokoknya. "
           "Garis putus-putus = batas salary cap, luxury tax, dan apron.")
st.caption("Total di sini adalah jumlah gaji pokok pemain di roster (data Sportradar). Hitungan "
           "resmi pajak memakai komponen lain juga (bonus, dead money, dan sebagainya), "
           "jadi angkanya bisa sedikit berbeda.")

tab1, tab2, tab3 = st.tabs(["📊 Semua tim", "🔍 Satu tim", "📋 Tabel"])


def tambah_garis(fig, y_max):
    garis = [
        (cap, "Salary cap", "#6b7280", "dot"),
        (tax, "Luxury tax", "#d6453d", "solid"),
        (apron1, "Apron 1", "#e08a1e", "dash"),
        (apron2, "Apron 2", "#8e44ad", "dash"),
    ]
    for y, nama, warna, gaya in garis:
        if y <= y_max:
            fig.add_hline(y=y, line_color=warna, line_dash=gaya, line_width=2,
                          annotation_text=f"{nama} ${y:.0f} jt",
                          annotation_position="top left",
                          annotation_font_color=warna, annotation_font_size=11)


# ------------------------------------------------------------------ TAB 1: SEMUA TIM
with tab1:
    di_atas = int((ringkas["total"] > tax).sum())
    c1, c2, c3 = st.columns(3)
    c1.metric("Tim di atas luxury tax", f"{di_atas} dari {len(ringkas)}")
    termahal = ringkas.iloc[0]
    c2.metric("Total gaji tertinggi", f"${termahal['total']:.0f} jt", termahal["team_alias"])
    c3.metric("Pemain bergaji tertinggi",
              d.loc[d["gaji_juta"].idxmax(), "player"], f"${d['gaji_juta'].max():.1f} jt",
              delta_color="off")

    plot = d.merge(ringkas[["team", "team_alias"]].rename(columns={"team_alias": "alias"}),
                   on="team")
    # label di dalam kotak hanya untuk pemain bergaji besar (supaya tidak berantakan)
    plot["label"] = plot.apply(
        lambda r: f"{r['nama_pendek']} ${r['gaji_juta']:.0f}M" if r["gaji_juta"] >= 12 else "",
        axis=1)

    urutan_tim = ringkas["team_alias"].tolist()
    fig = px.bar(
        plot, x="team_alias", y="gaji_juta", color="Kategori", text="label",
        color_discrete_map=WARNA,
        category_orders={"team_alias": urutan_tim, "Kategori": KATEGORI},
        hover_name="player",
        hover_data={"team": True, "position": True, "gaji_juta": ":.1f",
                    "team_alias": False, "Kategori": False, "label": False},
        labels={"gaji_juta": "Gaji (juta $)", "team_alias": "", "team": "Tim",
                "position": "Posisi"},
    )
    fig.update_traces(textposition="inside", insidetextanchor="middle", textangle=-90,
                      marker_line_color="white", marker_line_width=1,
                      textfont=dict(size=10))
    fig.update_layout(uniformtext_minsize=7, uniformtext_mode="hide")

    # total di atas tiap batang
    fig.add_trace(go.Scatter(
        x=ringkas["team_alias"], y=ringkas["total"],
        mode="text", text=[f"${t:.0f}" for t in ringkas["total"]],
        textposition="top center", showlegend=False, hoverinfo="skip",
        textfont=dict(size=11),
    ))

    y_max = max(ringkas["total"].max(), apron2) * 1.1
    tambah_garis(fig, y_max)
    fig.update_layout(height=820, margin=dict(t=30, b=10), legend_title_text="Gaji pemain",
                      yaxis=dict(range=[0, y_max]), bargap=0.15)
    st.plotly_chart(fig, width="stretch")
    st.caption("Arahkan mouse ke kotak untuk melihat nama pemain, tim, posisi, dan gajinya. "
               "Angka di atas batang = total gaji tim (juta $).")

# ------------------------------------------------------------------ TAB 2: SATU TIM
with tab2:
    default = ringkas["team"].iloc[0] if len(ringkas) else semua_tim[0]
    opsi = ringkas["team"].tolist() or semua_tim
    tim = st.selectbox("Pilih tim", opsi, index=opsi.index(default))
    t = df[df["team"] == tim].sort_values("gaji_juta", ascending=False)
    total = t["gaji_juta"].sum()
    selisih = total - tax

    k1, k2, k3 = st.columns(3)
    k1.metric("Total gaji pokok", f"${total:.1f} jt")
    k2.metric("Selisih dengan luxury tax", f"{selisih:+.1f} jt",
              "di atas pajak" if selisih > 0 else "di bawah pajak", delta_color="off")
    k3.metric("Status", status(total))

    kiri, kanan = st.columns([1, 1])
    with kiri:
        t = t.copy()
        t["label"] = t.apply(lambda r: f"{r['player']}  ${r['gaji_juta']:.1f}M", axis=1)
        fig2 = px.bar(
            t, x=["Roster"] * len(t), y="gaji_juta", color="Kategori", text="label",
            color_discrete_map=WARNA, category_orders={"Kategori": KATEGORI},
            hover_name="player",
            hover_data={"position": True, "gaji_juta": ":.1f", "Kategori": False, "label": False},
            labels={"gaji_juta": "Gaji (juta $)", "x": ""},
        )
        fig2.update_traces(textposition="inside", insidetextanchor="middle",
                           marker_line_color="white", marker_line_width=1,
                           textfont=dict(size=11))
        fig2.update_layout(uniformtext_minsize=8, uniformtext_mode="hide")
        y_max2 = max(total, apron2) * 1.1
        tambah_garis(fig2, y_max2)
        fig2.update_layout(height=760, margin=dict(t=30, b=10), showlegend=False,
                           yaxis=dict(range=[0, y_max2]), xaxis_title="", bargap=0.35)
        st.plotly_chart(fig2, width="stretch")

    with kanan:
        st.subheader(f"Roster {tim}")
        st.dataframe(
            t[["player", "position", "gaji_juta"]].rename(
                columns={"player": "Pemain", "position": "Posisi", "gaji_juta": "Gaji (juta $)"}),
            hide_index=True, width="stretch", height=700,
            column_config={"Gaji (juta $)": st.column_config.NumberColumn(format="%.1f")},
        )

# ------------------------------------------------------------------ TAB 3: TABEL
with tab3:
    tabel = ringkas[["team", "pemain", "total", "selisih_pajak", "status",
                     "pemain_termahal", "gaji_termahal"]]
    st.dataframe(
        tabel, hide_index=True, width="stretch",
        column_config={
            "team": "Tim", "pemain": "Jumlah pemain",
            "total": st.column_config.NumberColumn("Total gaji (juta $)", format="%.1f"),
            "selisih_pajak": st.column_config.NumberColumn("Selisih vs pajak (juta $)", format="%+.1f"),
            "status": "Status",
            "pemain_termahal": "Gaji tertinggi",
            "gaji_termahal": st.column_config.NumberColumn("Gajinya (juta $)", format="%.1f"),
        },
    )
    st.download_button("⬇ Download CSV", tabel.to_csv(index=False).encode(),
                       "salary_vs_tax.csv", "text/csv")
