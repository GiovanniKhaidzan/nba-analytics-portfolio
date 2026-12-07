"""
cases/04_tax_vs_record/charts.py

Fungsi pembuat grafik matplotlib bertema gelap (1080x1350 px, rasio 4:5)
dengan logo tim NBA menggunakan OffsetImage dan AnnotationBbox.

CATATAN:
- Semua angka gaji tim merupakan estimasi dari penjumlahan gaji pokok roster
  (Sportradar), bukan hitungan resmi tagihan luxury tax NBA.
- Angka dapat berubah akibat trade, waive, atau transaksi roster lainnya.
"""
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import numpy as np
import pandas as pd
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
from PIL import Image

_CASE_DIR = Path(__file__).resolve().parent
if str(_CASE_DIR) not in sys.path:
    sys.path.insert(0, str(_CASE_DIR))

from pipeline import LUXURY_TAX_2026_27

ROOT = Path(__file__).resolve().parent.parent.parent
LOGOS_DIR = ROOT / "data" / "raw" / "logos"
OUTPUT_DIR = Path(__file__).resolve().parent / "output"

# Dimensi output 1080x1350 px (rasio 4:5) dengan margin luar 60 px
FIG_W_PX = 1080
FIG_H_PX = 1350
DPI = 100
MARGIN_X = 60 / FIG_W_PX  # ~0.0556
MARGIN_Y = 60 / FIG_H_PX  # ~0.0444

# Palet tema gelap (kontras tinggi, ramah layar HP)
BG_COLOR = "#0F1419"
PANEL_COLOR = "#161E27"
GRID_COLOR = "#263241"
TEXT_PRIMARY = "#F3F6FA"
TEXT_SECONDARY = "#A9B7C6"
TEXT_MUTED = "#7E8E9F"
GREEN_WIN = "#2ECC71"
RED_LOSS = "#E74C3C"
TAX_LINE_COLOR = "#F5B041"
WIN50_LINE_COLOR = "#5DADE2"

TAX_LINE_M = LUXURY_TAX_2026_27 / 1e6  # 200.428 juta USD


def fmt_juta(usd: float, decimals: int = 1, signed: bool = False) -> str:
    """Format nominal USD ke juta dolar dengan koma desimal (contoh: +$20,5 jt)."""
    val = usd / 1e6
    sign = ""
    if signed:
        sign = "+" if val >= 0 else "-"
        val = abs(val)
    elif val < 0:
        sign = "-"
        val = abs(val)
    num_str = f"{val:,.{decimals}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{sign}${num_str} jt"


def _load_logo_array(abbr: str) -> np.ndarray | None:
    """Muat PNG logo tim dari data/raw/logos/{ABBR}.png sebagai array RGBA."""
    logo_path = LOGOS_DIR / f"{str(abbr).upper()}.png"
    if not logo_path.exists():
        return None
    with Image.open(logo_path) as img:
        return np.asarray(img.convert("RGBA"))


def _make_logo_box(
    abbr: str,
    xy: tuple[float, float],
    target_px: int,
    xybox: tuple[float, float] = (0, 0),
    box_alignment: tuple[float, float] = (0.5, 0.5),
    zorder: int = 5,
) -> AnnotationBbox | None:
    arr = _load_logo_array(abbr)
    if arr is None:
        return None
    max_dim = max(arr.shape[0], arr.shape[1])
    zoom = target_px / max_dim
    imagebox = OffsetImage(arr, zoom=zoom, interpolation="bilinear")
    return AnnotationBbox(
        imagebox,
        xy,
        xybox=xybox,
        xycoords="data",
        boxcoords="offset points",
        box_alignment=box_alignment,
        frameon=False,
        pad=0.0,
        zorder=zorder,
    )


def _add_header_and_footer(
    fig: plt.Figure,
    title: str,
    subtitle: str,
    footer_lines: list[str],
) -> None:
    """Pasang judul, subjudul, dan footer di dalam margin 60 px."""
    top_y = 1.0 - MARGIN_Y
    bot_y = MARGIN_Y

    fig.text(
        MARGIN_X,
        top_y,
        title,
        ha="left",
        va="top",
        fontsize=24,
        fontweight="bold",
        color=TEXT_PRIMARY,
    )
    fig.text(
        MARGIN_X,
        top_y - 0.036,
        subtitle,
        ha="left",
        va="top",
        fontsize=14,
        color=TEXT_SECONDARY,
    )

    footer_text = "\n".join(footer_lines)
    fig.text(
        MARGIN_X,
        bot_y,
        footer_text,
        ha="left",
        va="bottom",
        fontsize=11.5,
        color=TEXT_MUTED,
        linespacing=1.4,
    )


def create_tax_ranking_chart(
    df: pd.DataFrame,
    data_date: str,
    output_path: Path | None = None,
) -> plt.Figure:
    """
    GRAFIK 1: Bar horizontal tim dengan estimasi gaji pokok di atas garis luxury tax (> 0).
    Tim paling jauh di atas garis berada paling atas, dilengkapi logo di ujung kiri bar.
    """
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial", "sans-serif"]

    over = df[df["over_line"] > 0].sort_values("over_line", ascending=True).reset_index(drop=True)
    has_manual_tax = "tax_bill_usd" in over.columns and over["tax_bill_usd"].notna().any()

    fig = plt.figure(figsize=(FIG_W_PX / DPI, FIG_H_PX / DPI), dpi=DPI, facecolor=BG_COLOR)

    # Ruang sumbu: memberi jarak untuk header, legenda, dan footer dengan margin 60 px
    ax = fig.add_axes([0.135, 0.135, 1.0 - MARGIN_X - 0.135, 0.725])
    ax.set_facecolor(PANEL_COLOR)

    _add_header_and_footer(
        fig=fig,
        title="Estimasi Gaji di Atas Garis Luxury Tax NBA 2026-27",
        subtitle=(
            f"Data per {data_date} · Jumlah gaji pokok roster (batas luxury tax: "
            f"{fmt_juta(LUXURY_TAX_2026_27, decimals=3)})"
        ),
        footer_lines=[
            "Sumber: Sportradar (gaji roster), NBA.com Stats (klasemen reguler 2026-27)",
            "Catatan: angka merupakan estimasi dari gaji pokok, bukan tagihan resmi pajak, dan dapat berubah karena trade.",
        ],
    )

    # Legenda warna bar di atas area plot
    leg_patches = [
        mpatches.Patch(color=GREEN_WIN, label="Menang > Kalah"),
        mpatches.Patch(color=RED_LOSS, label="Menang ≤ Kalah"),
    ]
    fig.legend(
        handles=leg_patches,
        loc="upper left",
        bbox_to_anchor=(MARGIN_X, 0.905),
        ncol=2,
        frameon=False,
        fontsize=13.5,
        labelcolor=TEXT_PRIMARY,
        handlelength=1.4,
        columnspacing=1.5,
    )

    if over.empty:
        ax.text(
            0.5,
            0.5,
            "Tidak ada tim dengan estimasi gaji pokok di atas garis luxury tax.",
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
        n = len(over)
        y_pos = np.arange(n)
        vals_m = over["over_line"].values / 1e6
        colors = [GREEN_WIN if w > l else RED_LOSS for w, l in zip(over["wins"], over["losses"])]

        ax.barh(y_pos, vals_m, height=0.66, color=colors, edgecolor="none", zorder=3)

        max_val = float(vals_m.max())
        x_pad_right = max(max_val * (0.48 if has_manual_tax else 0.38), 10.0)
        ax.set_xlim(0, max_val + x_pad_right)
        ax.set_ylim(-0.65, n - 0.35)

        logo_px = int(min(54, max(28, 660 / max(n, 1))))
        label_font = 13.5 if n <= 14 else 11.5

        for idx, row in over.iterrows():
            val_m = row["over_line"] / 1e6
            # Logo di ujung kiri setiap bar sebagai pengganti nama tim
            ab = _make_logo_box(
                row["abbr"],
                xy=(0, idx),
                target_px=logo_px,
                xybox=(-12, 0),
                box_alignment=(1.0, 0.5),
            )
            if ab is not None:
                ax.add_artist(ab)
            else:
                ax.text(
                    -max_val * 0.02,
                    idx,
                    row["abbr"],
                    ha="right",
                    va="center",
                    fontsize=label_font,
                    fontweight="bold",
                    color=TEXT_PRIMARY,
                )

            label = f"{fmt_juta(row['over_line'], decimals=1, signed=True)}  ({int(row['wins'])}-{int(row['losses'])})"
            if has_manual_tax and pd.notna(row.get("tax_bill_usd")):
                label += f" · Pajak {fmt_juta(float(row['tax_bill_usd']), decimals=1)}"

            ax.text(
                val_m + max_val * 0.02,
                idx,
                label,
                ha="left",
                va="center",
                fontsize=label_font,
                fontweight="bold",
                color=TEXT_PRIMARY,
                zorder=4,
            )

        ax.axvline(0, color=TAX_LINE_COLOR, linewidth=2.0, zorder=4)
        ax.grid(axis="x", color=GRID_COLOR, linestyle="--", linewidth=0.9, alpha=0.8, zorder=1)
        ax.set_yticks([])
        ax.set_xlabel(
            "Estimasi Selisih di Atas Garis Luxury Tax (Juta USD)",
            fontsize=14,
            color=TEXT_SECONDARY,
            labelpad=10,
        )
        ax.tick_params(axis="x", colors=TEXT_SECONDARY, labelsize=12.5)
        ax.xaxis.set_major_formatter(lambda x, _: f"+${x:,.0f}".replace(",", "."))

        for spine_name in ("top", "right", "left"):
            ax.spines[spine_name].set_visible(False)
        ax.spines["bottom"].set_color(GRID_COLOR)

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output_path, dpi=DPI, facecolor=BG_COLOR)

    return fig


def generate_all_charts() -> tuple[Path, Path]:
    """Bangun dataset gabungan dan simpan kedua grafik PNG ke cases/04_tax_vs_record/output/."""
    from pipeline import build_merged_dataset

    df, info = build_merged_dataset(save=True)
    out1 = OUTPUT_DIR / "tax_ranking.png"
    out2 = OUTPUT_DIR / "tax_vs_wins.png"

    fig1 = create_tax_ranking_chart(df, data_date=info["data_date"], output_path=out1)
    plt.close(fig1)
    fig2 = create_tax_vs_wins_chart(df, data_date=info["data_date"], output_path=out2)
    plt.close(fig2)
    return out1, out2


if __name__ == "__main__":
    p1, p2 = generate_all_charts()
    print(f"Grafik 1 disimpan: {p1}")
    print(f"Grafik 2 disimpan: {p2}")


def create_tax_vs_wins_chart(
    df: pd.DataFrame,
    data_date: str,
    output_path: Path | None = None,
) -> plt.Figure:
    """
    GRAFIK 2: Scatter plot semua 30 tim NBA (Total gaji pokok vs persentase menang),
    memakai logo tim sebagai penanda titik.
    """
    plt.rcParams["font.sans-serif"] = ["DejaVu Sans", "Arial", "sans-serif"]

    fig = plt.figure(figsize=(FIG_W_PX / DPI, FIG_H_PX / DPI), dpi=DPI, facecolor=BG_COLOR)
    ax = fig.add_axes([0.13, 0.145, 1.0 - MARGIN_X - 0.13, 0.72])
    ax.set_facecolor(PANEL_COLOR)

    _add_header_and_footer(
        fig=fig,
        title="Total Gaji Pokok Roster vs Persentase Menang NBA 2026-27",
        subtitle=f"30 tim NBA per {data_date} · Garis acuan: Luxury Tax ($200,428 jt) & 50% menang",
        footer_lines=[
            "Sumber: Sportradar (gaji roster), NBA.com Stats (klasemen reguler 2026-27)",
            "Catatan: grafik bersifat deskriptif; angka adalah estimasi gaji pokok (bukan tagihan resmi) dan bisa berubah karena trade.",
        ],
    )

    x_vals = df["total_salary"].values / 1e6
    y_vals = df["win_pct"].values * 100.0

    # Hitung batas sumbu dengan ruang agar logo di tepi tidak terpotong
    x_min = min(float(x_vals.min()), TAX_LINE_M) - 12.0
    x_max = max(float(x_vals.max()), TAX_LINE_M) + 12.0
    y_min = max(-4.0, min(float(y_vals.min()), 50.0) - 8.0)
    y_max = min(104.0, max(float(y_vals.max()), 50.0) + 8.0)

    ax.set_xlim(x_min, x_max)
    ax.set_ylim(y_min, y_max)

    # Garis vertikal luxury tax & garis horizontal 50% menang
    ax.axvline(
        TAX_LINE_M,
        color=TAX_LINE_COLOR,
        linestyle="--",
        linewidth=2.0,
        zorder=2,
    )
    ax.axhline(
        50.0,
        color=WIN50_LINE_COLOR,
        linestyle="--",
        linewidth=2.0,
        zorder=2,
    )

    ax.text(
        TAX_LINE_M + 1.5,
        y_max - 2.0,
        "Garis Pajak ($200,428 jt)",
        ha="left",
        va="top",
        fontsize=12.5,
        fontweight="bold",
        color=TAX_LINE_COLOR,
        zorder=6,
    )
    ax.text(
        x_min + 2.0,
        51.2,
        "50% Menang",
        ha="left",
        va="bottom",
        fontsize=12.5,
        fontweight="bold",
        color=WIN50_LINE_COLOR,
        zorder=6,
    )

    # Gambar logo tim sebagai penanda titik
    for _, row in df.iterrows():
        x = float(row["total_salary"]) / 1e6
        y = float(row["win_pct"]) * 100.0
        ab = _make_logo_box(row["abbr"], xy=(x, y), target_px=42, zorder=5)
        if ab is not None:
            ax.add_artist(ab)
        else:
            ax.scatter([x], [y], s=90, color=TEXT_PRIMARY, zorder=5)
            ax.text(x, y + 1.5, row["abbr"], ha="center", va="bottom", fontsize=10, color=TEXT_PRIMARY)

    ax.grid(True, color=GRID_COLOR, linestyle=":", linewidth=0.9, alpha=0.8, zorder=1)
    ax.set_xlabel("Total Gaji Pokok Roster (Juta USD)", fontsize=14.5, color=TEXT_SECONDARY, labelpad=10)
    ax.set_ylabel("Persentase Menang (%)", fontsize=14.5, color=TEXT_SECONDARY, labelpad=10)
    ax.tick_params(axis="both", colors=TEXT_SECONDARY, labelsize=12.5)
    ax.xaxis.set_major_formatter(lambda x, _: f"${x:,.0f}".replace(",", "."))
    ax.yaxis.set_major_formatter(lambda y, _: f"{y:.0f}%")

    for spine_name in ("top", "right"):
        ax.spines[spine_name].set_visible(False)
    for spine_name in ("bottom", "left"):
        ax.spines[spine_name].set_color(GRID_COLOR)

    if output_path is not None:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(output_path, dpi=DPI, facecolor=BG_COLOR)

    return fig


def generate_all_charts() -> tuple[Path, Path]:
    """Bangun dataset gabungan dan simpan kedua grafik PNG ke cases/04_tax_vs_record/output/."""
    from pipeline import build_merged_dataset

    df, info = build_merged_dataset(save=True)
    out1 = OUTPUT_DIR / "tax_ranking.png"
    out2 = OUTPUT_DIR / "tax_vs_wins.png"

    fig1 = create_tax_ranking_chart(df, data_date=info["data_date"], output_path=out1)
    plt.close(fig1)
    fig2 = create_tax_vs_wins_chart(df, data_date=info["data_date"], output_path=out2)
    plt.close(fig2)
    return out1, out2


if __name__ == "__main__":
    p1, p2 = generate_all_charts()
    print(f"Grafik 1 disimpan: {p1}")
    print(f"Grafik 2 disimpan: {p2}")
