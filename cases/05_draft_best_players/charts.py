"""
cases/05_draft_best_players/charts.py

Fungsi pembuat grafik interaktif Plotly (untuk dashboard Streamlit) dan ekspor PNG
matplotlib bertema gelap (1080x1350 px, rasio 4:5) dengan OffsetImage dan AnnotationBbox.

Catatan:
- Caption dan teks bersifat netral serta deskriptif (tidak menyimpulkan sebab-akibat).
- Pemain tanpa foto valid di data/raw/headshots/ otomatis memakai fallback lingkaran inisial.
"""
import base64
import hashlib
import io
from functools import lru_cache
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent.parent
HEADSHOTS_DIR = ROOT / "data" / "raw" / "headshots"
OUTPUT_DIR = Path(__file__).resolve().parent / "output"

# Hash SHA-256 placeholder siluet NBA CDN (jangan dipakai sebagai foto asli)
PLACEHOLDER_SHA256 = "e366885fc4212e3a4100f49ed48ad866fd05b32e2d25898c2c24205e789e2632"

# Dimensi ekspor PNG 1080x1350 px (rasio 4:5) dengan margin luar 60 px
FIG_W_PX = 1080
FIG_H_PX = 1350
DPI = 100
MARGIN_X = 60 / FIG_W_PX
MARGIN_Y = 60 / FIG_H_PX

# Palet tema gelap (konsisten dengan cases/04_tax_vs_record)
BG_COLOR = "#0F1419"
PANEL_COLOR = "#161E27"
GRID_COLOR = "#263241"
TEXT_PRIMARY = "#F3F6FA"
TEXT_SECONDARY = "#A9B7C6"
TEXT_MUTED = "#7E8E9F"

ERA_COLORS: dict[str, str] = {
    "1990-an": "#F5B041",
    "2000-an": "#5DADE2",
    "2010-an": "#2ECC71",
    "2020-an": "#E67E22",
}

ERA_ORDER = ["1990-an", "2000-an", "2010-an", "2020-an"]

X_AXIS_OPTIONS: dict[str, tuple[str, str]] = {
    "ppg": ("PPG (Poin per Game)", ".1f"),
    "rpg": ("RPG (Rebound per Game)", ".1f"),
    "apg": ("APG (Assist per Game)", ".1f"),
    "ts_pct": ("True Shooting % (TS%)", ".1f"),
    "eff_pg": ("Efisiensi per Game", ".1f"),
}

Y_AXIS_OPTIONS: dict[str, tuple[str, str]] = {
    "mpg": ("MPG (Menit per Game)", ".1f"),
    "MIN": ("Total Menit Karier", ",.0f"),
}

BEST_METRIC_OPTIONS: dict[str, tuple[str, str, bool]] = {
    # key: (label_id, fmt, ascending_is_better)
    "peak_eff_pg": ("Puncak Performa (Efisiensi/Game Musim Terbaik, min 50 GP)", ".2f", False),
    "career_eff_total": ("Umur Panjang & Volume (Total Efisiensi Karier)", ",.0f", False),
    "achievement_score": ("Skor Prestasi (Subjektif)", ".1f", False),
    "combined_rank": ("Peringkat Gabungan (#1 = Terbaik)", ".0f", True),
}

CLASS_METRIC_OPTIONS: dict[str, tuple[str, str]] = {
    "class_composite_score": ("Skor Komposit Angkatan (0–100)", ".1f"),
    "total_achievement_score": ("Total Skor Prestasi Angkatan", ".1f"),
    "all_star_players": ("Jumlah Pemain All-Star Unik", ".0f"),
    "players_10plus_seasons": ("Jumlah Pemain Bertahan 10+ Musim", ".0f"),
    "total_class_eff": ("Total Efisiensi Karier Angkatan", ",.0f"),
}


def _player_initials(name: str) -> str:
    parts = [p for p in str(name).strip().split() if p]
    if not parts:
        return "?"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[-1][0]).upper()


def _make_initials_circle_pil(name: str, bg_hex: str = "#2A3B4D", size_px: int = 160) -> Image.Image:
    """Buat avatar lingkaran RGBA berisi inisial nama untuk pemain tanpa foto."""
    img = Image.new("RGBA", (size_px, size_px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    pad = 4
    draw.ellipse((pad, pad, size_px - pad, size_px - pad), fill=bg_hex, outline="#F3F6FA", width=5)

    initials = _player_initials(name)
    font = None
    for font_name in ("arialbd.ttf", "DejaVuSans-Bold.ttf", "calibrib.ttf"):
        try:
            font = ImageFont.truetype(font_name, size=int(size_px * 0.36))
            break
        except OSError:
            continue
    if font is None:
        font = ImageFont.load_default()

    bbox = draw.textbbox((0, 0), initials, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    tx = (size_px - tw) / 2 - bbox[0]
    ty = (size_px - th) / 2 - bbox[1]
    draw.text((tx, ty), initials, fill="#F3F6FA", font=font)
    return img


@lru_cache(maxsize=256)
def load_player_avatar_pil(player_id: int, player_name: str, era: str, target_px: int = 140) -> Image.Image:
    """
    Muat foto PNG pemain dari data/raw/headshots/{player_id}.png (menolak placeholder NBA).
    Jika tidak ada atau rusak, kembalikan avatar lingkaran berisi inisial nama.
    """
    img_path = HEADSHOTS_DIR / f"{int(player_id)}.png"
    if img_path.exists():
        try:
            raw_bytes = img_path.read_bytes()
            if hashlib.sha256(raw_bytes).hexdigest() != PLACEHOLDER_SHA256:
                with Image.open(io.BytesIO(raw_bytes)) as im:
                    rgba = im.convert("RGBA")
                    rgba.thumbnail((target_px, target_px), Image.Resampling.LANCZOS)
                    return rgba
        except Exception:
            pass

    bg_hex = ERA_COLORS.get(era, "#2A3B4D")
    return _make_initials_circle_pil(player_name, bg_hex=bg_hex, size_px=target_px)


@lru_cache(maxsize=256)
def get_player_avatar_data_uri(player_id: int, player_name: str, era: str, target_px: int = 128) -> str:
    """Konversi avatar PIL (foto atau inisial) menjadi data URI PNG base64 untuk Plotly."""
    pil_img = load_player_avatar_pil(int(player_id), str(player_name), str(era), target_px=target_px)
    buf = io.BytesIO()
    pil_img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def _build_hover_text(df: pd.DataFrame) -> list[str]:
    texts: list[str] = []
    for row in df.itertuples(index=False):
        rank_str = f"#{int(row.combined_rank)}" if pd.notna(row.combined_rank) else "Belum memenuhi min. game"
        pick_str = f"Pick #{int(row.OVERALL_PICK)}" if pd.notna(row.OVERALL_PICK) else "Pick -"
        peak_str = f"{row.peak_eff_pg:.1f} ({row.peak_season})" if pd.notna(row.peak_eff_pg) else "-"
        status_note = f"{row.status} (karier masih berjalan)" if row.is_active else row.status
        texts.append(
            f"<b>{row.PLAYER_NAME}</b> ({rank_str})<br>"
            f"Draft {int(row.DRAFT_YEAR)} · {pick_str} · {status_note}<br>"
            f"GP: {int(row.GP):,} | Musim: {int(row.seasons_played)}<br>"
            f"PPG: {row.ppg:.1f} | MPG: {row.mpg:.1f} | RPG: {row.rpg:.1f} | APG: {row.apg:.1f}<br>"
            f"TS%: {row.ts_pct:.1f}% | Efisiensi/G: {row.eff_pg:.1f} | Puncak: {peak_str}<br>"
            f"Skor Prestasi: {row.achievement_score:.1f}<br>"
            f"Penghargaan: {row.awards_summary}"
        )
    return texts


def _add_plotly_headshot_images(
    fig: go.Figure,
    photo_df: pd.DataFrame,
    x_col: str,
    y_col: str,
    x_span: float,
    y_span: float,
    box_frac: float = 0.085,
) -> None:
    """Tempel foto/inisial pemain ke fig.layout.images pada koordinat data (xref='x', yref='y')."""
    if photo_df.empty:
        return
    sizex = max(x_span, 1e-6) * box_frac
    sizey = max(y_span, 1e-6) * box_frac
    images = []
    for row in photo_df.itertuples(index=False):
        uri = get_player_avatar_data_uri(
            int(row.PLAYER_ID), str(row.PLAYER_NAME), str(row.draft_era), target_px=128
        )
        images.append(
            dict(
                source=uri,
                xref="x",
                yref="y",
                x=float(getattr(row, x_col)),
                y=float(getattr(row, y_col)),
                sizex=sizex,
                sizey=sizey,
                xanchor="center",
                yanchor="middle",
                sizing="contain",
                layer="above",
            )
        )
    fig.update_layout(images=images)


def create_scatter_plotly(
    df: pd.DataFrame,
    x_col: str = "ppg",
    y_col: str = "mpg",
    top_n_photos: int = 30,
    title: str = "Sebaran Statistik Karier Pemain Draft NBA (1990–2025)",
) -> go.Figure:
    """
    GRAFIK 1 & GRAFIK 3: Scatter plot interaktif Plotly.
    Menampilkan foto (atau fallback inisial) untuk N pemain teratas menurut peringkat
    gabungan, sementara pemain lainnya berupa titik kecil berwarna per era draft.
    """
    fig = go.Figure()
    if df.empty:
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor=BG_COLOR,
            plot_bgcolor=PANEL_COLOR,
            title="Tidak ada pemain yang sesuai dengan filter saat ini.",
        )
        return fig

    plot_df = df.copy()
    plot_df["_sort_rank"] = plot_df["combined_rank"].fillna(1e9)
    plot_df = plot_df.sort_values(["_sort_rank", "career_eff_total"], ascending=[True, False]).reset_index(drop=True)

    n_photos = max(0, min(int(top_n_photos), len(plot_df)))
    photo_df = plot_df.head(n_photos).copy()
    dot_df = plot_df.iloc[n_photos:].copy()

    # Skala ukuran titik berdasarkan total menit karier (MIN)
    min_vals = plot_df["MIN"].astype(float).clip(lower=1.0)
    min_max = max(float(min_vals.max()), 1.0)

    for era in ERA_ORDER:
        sub_dots = dot_df[dot_df["draft_era"] == era]
        if sub_dots.empty:
            continue
        sizes = 6.0 + 16.0 * (sub_dots["MIN"].astype(float).clip(lower=0.0) / min_max)
        fig.add_trace(
            go.Scatter(
                x=sub_dots[x_col],
                y=sub_dots[y_col],
                mode="markers",
                name=era,
                marker=dict(
                    size=sizes,
                    color=ERA_COLORS.get(era, "#A9B7C6"),
                    opacity=0.80,
                    line=dict(width=0.8, color="#0F1419"),
                ),
                hovertext=_build_hover_text(sub_dots),
                hoverinfo="text",
            )
        )

    # Trace transparan/ring di belakang foto agar hover tetap aktif & era tampil di legenda
    for era in ERA_ORDER:
        sub_p = photo_df[photo_df["draft_era"] == era]
        if sub_p.empty:
            continue
        show_leg = dot_df[dot_df["draft_era"] == era].empty
        fig.add_trace(
            go.Scatter(
                x=sub_p[x_col],
                y=sub_p[y_col],
                mode="markers",
                name=era,
                showlegend=show_leg,
                marker=dict(
                    size=18,
                    color=ERA_COLORS.get(era, "#A9B7C6"),
                    opacity=0.35,
                    line=dict(width=1.5, color=ERA_COLORS.get(era, "#F3F6FA")),
                ),
                hovertext=_build_hover_text(sub_p),
                hoverinfo="text",
            )
        )

    x_min, x_max = float(plot_df[x_col].min()), float(plot_df[x_col].max())
    y_min, y_max = float(plot_df[y_col].min()), float(plot_df[y_col].max())
    x_span = max(x_max - x_min, 1.0)
    y_span = max(y_max - y_min, 1.0)

    x_label = X_AXIS_OPTIONS.get(x_col, (x_col, ".1f"))[0]
    y_label = Y_AXIS_OPTIONS.get(y_col, (y_col, ".1f"))[0]

    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor=BG_COLOR,
        plot_bgcolor=PANEL_COLOR,
        height=640,
        margin=dict(l=60, r=30, t=70, b=60),
        title=dict(text=title, font=dict(size=18, color=TEXT_PRIMARY)),
        xaxis=dict(
            title=x_label,
            range=[x_min - 0.08 * x_span, x_max + 0.08 * x_span],
            gridcolor=GRID_COLOR,
            zeroline=False,
        ),
        yaxis=dict(
            title=y_label,
            range=[y_min - 0.09 * y_span, y_max + 0.09 * y_span],
            gridcolor=GRID_COLOR,
            zeroline=False,
        ),
        legend=dict(
            title="Era Draft",
            orientation="h",
            yanchor="bottom",
            y=1.01,
            xanchor="left",
            x=0.0,
        ),
        hovermode="closest",
    )

    _add_plotly_headshot_images(
        fig,
        photo_df,
        x_col=x_col,
        y_col=y_col,
        x_span=x_span * 1.16,
        y_span=y_span * 1.18,
        box_frac=0.082,
    )
    return fig


def select_best_per_draft_year(df: pd.DataFrame, metric_col: str) -> pd.DataFrame:
    """
    Ambil satu pemain terbaik per tahun draft berdasarkan `metric_col`.
    Jika `metric_col == 'combined_rank'`, nilai terkecil (#1) adalah yang terbaik.
    """
    if df.empty or metric_col not in df.columns:
        return pd.DataFrame()
    valid = df[df[metric_col].notna()].copy()
    if valid.empty:
        return pd.DataFrame()

    ascending = BEST_METRIC_OPTIONS[metric_col][2]
    sorted_df = valid.sort_values(
        [metric_col, "career_eff_total", "GP"],
        ascending=[ascending, False, False],
    )
    best = sorted_df.groupby("DRAFT_YEAR", as_index=False).first()
    return best.sort_values("DRAFT_YEAR").reset_index(drop=True)


def create_best_by_draft_plotly(
    best_df: pd.DataFrame,
    metric_col: str = "combined_rank",
) -> go.Figure:
    """GRAFIK 2 (Interaktif Plotly): Pemain terbaik dari tiap angkatan draft 1990–2025."""
    fig = go.Figure()
    if best_df.empty:
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor=BG_COLOR,
            plot_bgcolor=PANEL_COLOR,
            title="Belum ada data angkatan draft yang memenuhi syarat.",
        )
        return fig

    metric_label, metric_fmt, ascending = BEST_METRIC_OPTIONS[metric_col]

    labels = [
        f"{row.PLAYER_NAME.split()[-1]} (#{int(row.OVERALL_PICK)})"
        if pd.notna(row.OVERALL_PICK)
        else row.PLAYER_NAME.split()[-1]
        for row in best_df.itertuples(index=False)
    ]

    fig.add_trace(
        go.Scatter(
            x=best_df["DRAFT_YEAR"],
            y=best_df[metric_col],
            mode="lines+markers+text",
            text=labels,
            textposition="top center",
            textfont=dict(size=10, color=TEXT_SECONDARY),
            line=dict(color="#3A4F66", width=1.5, dash="dot"),
            marker=dict(
                size=16,
                color=[ERA_COLORS.get(e, "#5DADE2") for e in best_df["draft_era"]],
                opacity=0.35,
            ),
            hovertext=_build_hover_text(best_df),
            hoverinfo="text",
            showlegend=False,
        )
    )

    x_min = float(best_df["DRAFT_YEAR"].min()) - 1.2
    x_max = float(best_df["DRAFT_YEAR"].max()) + 1.2
    y_min_raw = float(best_df[metric_col].min())
    y_max_raw = float(best_df[metric_col].max())
    y_span = max(y_max_raw - y_min_raw, 1.0)

    if ascending:
        # Peringkat #1 berada di bagian atas grafik
        y_range = [y_max_raw + 0.14 * y_span, max(0.0, y_min_raw - 0.16 * y_span)]
    else:
        y_range = [y_min_raw - 0.12 * y_span, y_max_raw + 0.18 * y_span]

    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor=BG_COLOR,
        plot_bgcolor=PANEL_COLOR,
        height=640,
        margin=dict(l=65, r=30, t=75, b=60),
        title=dict(
            text=f"Pemain Terbaik Tiap Angkatan Draft berdasarkan {metric_label}",
            font=dict(size=17, color=TEXT_PRIMARY),
        ),
        xaxis=dict(
            title="Tahun Draft",
            range=[x_min, x_max],
            dtick=2,
            gridcolor=GRID_COLOR,
            zeroline=False,
        ),
        yaxis=dict(
            title=metric_label,
            range=y_range,
            gridcolor=GRID_COLOR,
            zeroline=False,
        ),
        hovermode="closest",
    )

    _add_plotly_headshot_images(
        fig,
        best_df,
        x_col="DRAFT_YEAR",
        y_col=metric_col,
        x_span=(x_max - x_min),
        y_span=y_span * 1.30,
        box_frac=0.068,
    )
    return fig


def create_best_by_draft_png(
    best_df: pd.DataFrame,
    metric_col: str = "combined_rank",
    min_games: int = 300,
    output_path: Path | None = None,
) -> plt.Figure:
    """
    GRAFIK 2 (Ekspor PNG 1080x1350 px, rasio 4:5, tema gelap, margin 60 px):
    Menggunakan matplotlib OffsetImage dan AnnotationBbox untuk menampilkan foto
    pemain terbaik dari setiap angkatan draft beserta label nama & nomor pick.
    """
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial", "sans-serif"]
    fig = plt.figure(figsize=(FIG_W_PX / DPI, FIG_H_PX / DPI), dpi=DPI, facecolor=BG_COLOR)

    ax = fig.add_axes([0.115, 0.125, 1.0 - MARGIN_X - 0.115, 0.745])
    ax.set_facecolor(PANEL_COLOR)

    metric_label, _, ascending = BEST_METRIC_OPTIONS[metric_col]
    top_y = 1.0 - MARGIN_Y
    bot_y = MARGIN_Y

    fig.text(
        MARGIN_X,
        top_y,
        "Pemain Terbaik dari Tiap Angkatan Draft NBA (1990–2025)",
        ha="left",
        va="top",
        fontsize=23,
        fontweight="bold",
        color=TEXT_PRIMARY,
    )
    fig.text(
        MARGIN_X,
        top_y - 0.036,
        f"Ukuran: {metric_label} · Minimal {min_games} game karier",
        ha="left",
        va="top",
        fontsize=13.5,
        color=TEXT_SECONDARY,
    )
    fig.text(
        MARGIN_X,
        bot_y,
        (
            "Sumber: NBA.com Stats lewat nba_api (musim reguler) · Nilai peringkat/prestasi bersifat deskriptif.\n"
            "Pemain tanpa foto resmi memakai lingkaran inisial · Pemain aktif masih dapat menambah statistik."
        ),
        ha="left",
        va="bottom",
        fontsize=11,
        color=TEXT_MUTED,
        linespacing=1.4,
    )

    if best_df.empty:
        ax.text(
            0.5,
            0.5,
            "Belum ada data angkatan draft yang memenuhi batas minimal game.",
            transform=ax.transAxes,
            ha="center",
            va="center",
            fontsize=15,
            color=TEXT_SECONDARY,
        )
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_visible(False)
    else:
        xs = best_df["DRAFT_YEAR"].astype(float).values
        ys = best_df[metric_col].astype(float).values

        x_min = min(float(xs.min()), 1990.0) - 1.5
        x_max = max(float(xs.max()), 2025.0) + 1.5
        y_min_raw, y_max_raw = float(ys.min()), float(ys.max())
        y_span = max(y_max_raw - y_min_raw, 1.0)

        ax.set_xlim(x_min, x_max)
        if ascending:
            ax.set_ylim(y_max_raw + 0.16 * y_span, max(0.0, y_min_raw - 0.18 * y_span))
        else:
            ax.set_ylim(y_min_raw - 0.15 * y_span, y_max_raw + 0.18 * y_span)

        ax.plot(xs, ys, color="#3A4F66", linestyle=":", linewidth=1.4, zorder=2)

        for idx, row in best_df.iterrows():
            x = float(row["DRAFT_YEAR"])
            y = float(row[metric_col])
            pil_img = load_player_avatar_pil(
                int(row["PLAYER_ID"]), str(row["PLAYER_NAME"]), str(row["draft_era"]), target_px=96
            )
            arr = np.asarray(pil_img)
            zoom = 38.0 / max(arr.shape[0], arr.shape[1])
            imagebox = OffsetImage(arr, zoom=zoom, interpolation="bilinear")
            ab = AnnotationBbox(
                imagebox,
                (x, y),
                xycoords="data",
                frameon=False,
                pad=0.0,
                zorder=5,
            )
            ax.add_artist(ab)

            last_name = str(row["PLAYER_NAME"]).split()[-1]
            pick_txt = f"#{int(row['OVERALL_PICK'])}" if pd.notna(row["OVERALL_PICK"]) else ""
            label = f"{last_name} ({pick_txt})" if pick_txt else last_name

            # Selang-seling posisi label atas/bawah agar tidak saling menumpuk
            dy = 24 if idx % 2 == 0 else -25
            va = "bottom" if dy > 0 else "top"
            ax.annotate(
                label,
                xy=(x, y),
                xytext=(0, dy),
                textcoords="offset points",
                ha="center",
                va=va,
                fontsize=8.5,
                fontweight="bold",
                color=TEXT_PRIMARY,
                zorder=6,
            )

        ax.grid(True, color=GRID_COLOR, linestyle="--", linewidth=0.8, alpha=0.75, zorder=1)
        ax.set_xlabel("Tahun Draft", fontsize=14, color=TEXT_SECONDARY, labelpad=10)
        ax.set_ylabel(metric_label, fontsize=13, color=TEXT_SECONDARY, labelpad=10)
        ax.tick_params(axis="both", colors=TEXT_SECONDARY, labelsize=11.5)
        years_ticks = list(range(1990, 2026, 5))
        ax.set_xticks(years_ticks)

        for spine_name in ("top", "right"):
            ax.spines[spine_name].set_visible(False)
        for spine_name in ("bottom", "left"):
            ax.spines[spine_name].set_color(GRID_COLOR)

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output_path, dpi=DPI, facecolor=BG_COLOR)

    return fig


def create_class_ranking_plotly(
    class_df: pd.DataFrame,
    metric_col: str = "class_composite_score",
    top_n: int = 12,
) -> go.Figure:
    """Bar horizontal interaktif Plotly peringkat angkatan draft terbaik."""
    fig = go.Figure()
    if class_df.empty:
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor=BG_COLOR,
            plot_bgcolor=PANEL_COLOR,
            title="Belum ada data angkatan draft untuk diperingkat.",
        )
        return fig

    metric_label, metric_fmt = CLASS_METRIC_OPTIONS[metric_col]
    top = (
        class_df.sort_values([metric_col, "total_achievement_score", "all_star_players"], ascending=[False, False, False])
        .head(top_n)
        .iloc[::-1]
        .reset_index(drop=True)
    )

    hovers = []
    for row in top.itertuples(index=False):
        pick_txt = f"#{int(row.best_player_pick)}" if pd.notna(row.best_player_pick) else "-"
        steal_pick = f"#{int(row.best_steal_pick)}" if pd.notna(row.best_steal_pick) else "-"
        hovers.append(
            f"<b>Draft {int(row.DRAFT_YEAR)}</b> ({row.class_maturity})<br>"
            f"Skor Komposit: {row.class_composite_score:.1f} (Star {row.star_power_score:.1f} · "
            f"Depth {row.depth_score:.1f} · Volume {row.volume_score:.1f})<br>"
            f"All-Star Unik: {int(row.all_star_players)} | All-NBA Unik: {int(row.all_nba_players)} | "
            f"10+ Musim: {int(row.players_10plus_seasons)}<br>"
            f"MVP: {int(row.total_mvp)} | Finals MVP: {int(row.total_finals_mvp)} | Cincin: {int(row.total_championships)}<br>"
            f"Pemain Terbaik: {row.best_player_name} ({pick_txt})<br>"
            f"Steal Terbaik (>Pick 5): {row.best_steal_name} ({steal_pick})"
        )

    colors = [
        "#2ECC71" if str(m).startswith("Matang") else "#F5B041"
        for m in top["class_maturity"]
    ]

    fig.add_trace(
        go.Bar(
            x=top[metric_col],
            y=[f"Draft {int(y)}" for y in top["DRAFT_YEAR"]],
            orientation="h",
            marker=dict(color=colors),
            text=[
                f"{format(val, metric_fmt)}  ·  {int(as_cnt)} All-Star · Terbaik: {name.split()[-1]}"
                for val, as_cnt, name in zip(top[metric_col], top["all_star_players"], top["best_player_name"])
            ],
            textposition="outside",
            hovertext=hovers,
            hoverinfo="text",
        )
    )

    max_x = max(float(top[metric_col].max()), 1.0)
    fig.update_layout(
        template="plotly_dark",
        paper_bgcolor=BG_COLOR,
        plot_bgcolor=PANEL_COLOR,
        height=max(420, 48 * len(top) + 130),
        margin=dict(l=90, r=190, t=70, b=55),
        title=dict(
            text=f"Top {len(top)} Angkatan Draft NBA berdasarkan {metric_label}",
            font=dict(size=17, color=TEXT_PRIMARY),
        ),
        xaxis=dict(title=metric_label, range=[0, max_x * 1.38], gridcolor=GRID_COLOR),
        yaxis=dict(title="", gridcolor=GRID_COLOR),
        showlegend=False,
    )
    return fig


def create_class_comparison_plotly(class_df: pd.DataFrame, selected_years: list[int]) -> go.Figure:
    """Bandingkan 3 pilar skor (0–100) untuk beberapa angkatan draft pilihan secara berdampingan."""
    fig = go.Figure()
    sub = class_df[class_df["DRAFT_YEAR"].isin(selected_years)].sort_values("DRAFT_YEAR")
    if sub.empty:
        fig.update_layout(
            template="plotly_dark",
            paper_bgcolor=BG_COLOR,
            plot_bgcolor=PANEL_COLOR,
            title="Pilih minimal satu angkatan draft untuk dibandingkan.",
        )
        return fig

    palette = ["#5DADE2", "#F5B041", "#2ECC71", "#E74C3C", "#AF7AC5"]
    categories = ["Star Power", "Kedalaman (Depth)", "Volume Karier", "Skor Komposit"]

    for i, row in enumerate(sub.itertuples(index=False)):
        vals = [row.star_power_score, row.depth_score, row.volume_score, row.class_composite_score]
        fig.add_trace(
            go.Bar(
                name=f"Draft {int(row.DRAFT_YEAR)}",
                x=categories,
                y=vals,
                marker_color=palette[i % len(palette)],
                text=[f"{v:.1f}" for v in vals],
                textposition="outside",
            )
        )

    fig.update_layout(
        barmode="group",
        template="plotly_dark",
        paper_bgcolor=BG_COLOR,
        plot_bgcolor=PANEL_COLOR,
        height=460,
        margin=dict(l=55, r=30, t=70, b=55),
        title=dict(
            text="Perbandingan Pilar Kualitas Antar Angkatan Draft (Skala 0–100)",
            font=dict(size=17, color=TEXT_PRIMARY),
        ),
        yaxis=dict(title="Skor Relatif (0–100)", range=[0, 115], gridcolor=GRID_COLOR),
        xaxis=dict(title=""),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0.0),
    )
    return fig


def create_class_ranking_png(
    class_df: pd.DataFrame,
    metric_col: str = "class_composite_score",
    top_n: int = 10,
    output_path: Path | None = None,
) -> plt.Figure:
    """
    Ekspor PNG 1080x1350 px (rasio 4:5, tema gelap, margin 60 px) untuk konten IG:
    Top 10 Angkatan Draft NBA Terbaik dengan foto pemain terbaik tiap angkatan di ujung bar.
    """
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial", "sans-serif"]
    fig = plt.figure(figsize=(FIG_W_PX / DPI, FIG_H_PX / DPI), dpi=DPI, facecolor=BG_COLOR)
    ax = fig.add_axes([0.145, 0.13, 1.0 - MARGIN_X - 0.145, 0.735])
    ax.set_facecolor(PANEL_COLOR)

    metric_label, metric_fmt = CLASS_METRIC_OPTIONS[metric_col]
    top_y = 1.0 - MARGIN_Y
    bot_y = MARGIN_Y

    fig.text(
        MARGIN_X,
        top_y,
        "Angkatan Draft NBA Terbaik (1990–2025)",
        ha="left",
        va="top",
        fontsize=24,
        fontweight="bold",
        color=TEXT_PRIMARY,
    )
    fig.text(
        MARGIN_X,
        top_y - 0.036,
        f"Top {min(top_n, len(class_df))} berdasarkan {metric_label}",
        ha="left",
        va="top",
        fontsize=14,
        color=TEXT_SECONDARY,
    )
    fig.text(
        MARGIN_X,
        bot_y,
        (
            "Sumber: NBA.com Stats lewat nba_api (musim reguler) · Skor komposit menggabungkan Star Power, Kedalaman & Volume.\n"
            "Grafik bersifat deskriptif; angkatan > 2016 masih terus mengumpulkan statistik dan penghargaan."
        ),
        ha="left",
        va="bottom",
        fontsize=11,
        color=TEXT_MUTED,
        linespacing=1.4,
    )

    if class_df.empty:
        ax.text(0.5, 0.5, "Belum ada data angkatan draft.", transform=ax.transAxes, ha="center", va="center", color=TEXT_SECONDARY, fontsize=15)
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_visible(False)
    else:
        top = (
            class_df.sort_values([metric_col, "total_achievement_score", "all_star_players"], ascending=[False, False, False])
            .head(top_n)
            .iloc[::-1]
            .reset_index(drop=True)
        )
        n = len(top)
        y_pos = np.arange(n)
        vals = top[metric_col].astype(float).values
        colors = ["#2ECC71" if str(m).startswith("Matang") else "#F5B041" for m in top["class_maturity"]]

        ax.barh(y_pos, vals, height=0.64, color=colors, edgecolor="none", zorder=3)
        max_val = max(float(vals.max()), 1.0)
        ax.set_xlim(0, max_val * 1.48)
        ax.set_ylim(-0.65, n - 0.35)

        avatar_px = int(min(54, max(32, 620 / max(n, 1))))
        for idx, row in top.iterrows():
            val = float(getattr(row, metric_col))
            pil_img = load_player_avatar_pil(
                int(row.best_player_id),
                str(row.best_player_name),
                str(row.best_player_era),
                target_px=96,
            )
            arr = np.asarray(pil_img)
            zoom = avatar_px / max(arr.shape[0], arr.shape[1])
            ab = AnnotationBbox(
                OffsetImage(arr, zoom=zoom, interpolation="bilinear"),
                (0, idx),
                xybox=(-12, 0),
                xycoords="data",
                boxcoords="offset points",
                box_alignment=(1.0, 0.5),
                frameon=False,
                pad=0.0,
                zorder=5,
            )
            ax.add_artist(ab)

            pick_txt = f"#{int(row.best_player_pick)}" if pd.notna(row.best_player_pick) else ""
            last_name = str(row.best_player_name).split()[-1]
            label = (
                f"Draft {int(row.DRAFT_YEAR)} · {format(val, metric_fmt)} "
                f"({int(row.all_star_players)} All-Star · {last_name} {pick_txt})"
            )
            ax.text(
                val + max_val * 0.02,
                idx,
                label,
                ha="left",
                va="center",
                fontsize=12 if n <= 10 else 10.5,
                fontweight="bold",
                color=TEXT_PRIMARY,
                zorder=4,
            )

        ax.grid(axis="x", color=GRID_COLOR, linestyle="--", linewidth=0.9, alpha=0.8, zorder=1)
        ax.set_yticks([])
        ax.set_xlabel(metric_label, fontsize=14, color=TEXT_SECONDARY, labelpad=10)
        ax.tick_params(axis="x", colors=TEXT_SECONDARY, labelsize=12)
        for spine_name in ("top", "right", "left"):
            ax.spines[spine_name].set_visible(False)
        ax.spines["bottom"].set_color(GRID_COLOR)

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output_path, dpi=DPI, facecolor=BG_COLOR)

    return fig
