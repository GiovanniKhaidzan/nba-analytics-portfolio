"""
utils/fetch_salaries.py

Mengambil daftar pemain dan gaji pokok (salary) untuk 30 tim NBA
dari Sportradar NBA API v8 (League Hierarchy + Team Profile), lalu
menyimpannya ke data/raw/player_salaries_current.csv.

Mendukung file .env dengan format `SPORTRADAR_API_KEY=...` (atau
`SPORTRADAR_KEY`, `NBA_API_KEY`, `API_KEY`), maupun satu baris API key mentah.

Jalankan dari root project:
    python utils/fetch_salaries.py            # gunakan cache bila file sudah ada
    python utils/fetch_salaries.py --refresh  # hapus cache dan ambil ulang semua tim
"""
import argparse
import io
import json
import os
import shutil
import time
from pathlib import Path

import pandas as pd
import requests
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
CACHE_DIR = RAW_DIR / "_cache_salaries"
OUT_FILE = RAW_DIR / "player_salaries_current.csv"
ENV_FILE = ROOT / ".env"

RETRIES = 3
REQUEST_DELAY = 1.5
TIMEOUT = 30

COLS = [
    "nba_id",
    "player",
    "team",
    "team_alias",
    "position",
    "experience",
    "status",
    "salary",
    "sr_player_id",
]

BASE_URL = "https://api.sportradar.com/nba/{access}/v8/en"


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _read_env_file(path: Path) -> tuple[dict[str, str], str | None]:
    """Baca pasangan KEY=VALUE dari .env serta deteksi baris key tunggal tanpa '='."""
    if not path.exists():
        return {}, None
    kv_lines: list[str] = []
    raw_key: str | None = None
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            kv_lines.append(line)
        elif raw_key is None:
            raw_key = line
    parsed = dotenv_values(stream=io.StringIO("\n".join(kv_lines))) if kv_lines else {}
    return {k: v for k, v in parsed.items() if v is not None}, raw_key


def load_api_key() -> tuple[str, str | None]:
    """Baca Sportradar API key dan opsional access level dari environment atau .env."""
    env_vars, raw_key = _read_env_file(ENV_FILE)
    access = os.getenv("SPORTRADAR_ACCESS_LEVEL") or env_vars.get("SPORTRADAR_ACCESS_LEVEL")
    access_clean = str(access).strip() if access else None

    for var_name in ("SPORTRADAR_API_KEY", "SPORTRADAR_KEY", "NBA_API_KEY", "API_KEY"):
        val = os.getenv(var_name) or env_vars.get(var_name)
        if val and str(val).strip():
            return str(val).strip(), access_clean

    if raw_key:
        return raw_key, access_clean

    raise RuntimeError(
        f"API key Sportradar tidak ditemukan. Isi {ENV_FILE} dengan "
        "`SPORTRADAR_API_KEY=your_key`."
    )


def request_json(url: str, api_key: str, label: str) -> dict:
    """Ambil JSON dari Sportradar dengan retry 3 kali dan jeda backoff."""
    headers = {"x-api-key": api_key, "accept": "application/json"}
    for attempt in range(1, RETRIES + 1):
        try:
            resp = requests.get(url, headers=headers, timeout=TIMEOUT)
            if resp.status_code == 429:
                wait_s = max(REQUEST_DELAY * attempt * 2, 3.0)
                log(f"   ⚠ {label} kena rate limit (429), tunggu {wait_s:.1f} dtk ...")
                time.sleep(wait_s)
                continue
            resp.raise_for_status()
            return resp.json()
        except Exception as e:
            log(f"   ⚠ {label} gagal (percobaan {attempt}/{RETRIES}): {type(e).__name__}: {e}")
            if attempt == RETRIES:
                raise
            time.sleep(REQUEST_DELAY * attempt)
    raise RuntimeError(f"Gagal mengambil {label}")


def detect_access_level(api_key: str, preferred: str | None) -> tuple[str, dict]:
    """Coba access level (`trial` / `production`) dan kembalikan hierarchy league."""
    candidates = [preferred] if preferred else ["trial", "production"]
    last_err = None
    for access in candidates:
        url = f"{BASE_URL.format(access=access)}/league/hierarchy.json"
        log(f"Mengecek endpoint Sportradar ({access}) ...")
        try:
            data = request_json(url, api_key, f"league hierarchy ({access})")
            time.sleep(REQUEST_DELAY)
            return access, data
        except Exception as e:
            last_err = e
    raise RuntimeError(
        "Tidak dapat mengakses Sportradar NBA API (trial maupun production). "
        f"Error terakhir: {last_err}"
    ) from last_err


def extract_teams(hierarchy: dict) -> list[dict]:
    """Ekstrak daftar 30 tim NBA dari JSON league/hierarchy."""
    teams = []
    for conf in hierarchy.get("conferences", []):
        for div in conf.get("divisions", []):
            for t in div.get("teams", []):
                teams.append({
                    "id": t["id"],
                    "alias": t.get("alias", ""),
                    "name": f"{t.get('market', '')} {t.get('name', '')}".strip(),
                })
    return sorted(teams, key=lambda x: x["alias"])


def extract_nba_id(player_obj: dict) -> str | None:
    """Ambil NBA ID dari references (scope='NBA') atau fallback ke field reference."""
    for ref in player_obj.get("references", []) or []:
        if str(ref.get("scope", "")).upper() == "NBA" and ref.get("source_id"):
            return str(ref["source_id"]).strip()
    ref_val = player_obj.get("reference")
    return str(ref_val).strip() if ref_val is not None else None


def parse_team_players(profile: dict) -> list[dict]:
    """Ubah payload JSON team profile menjadi daftar baris pemain."""
    team_name = f"{profile.get('market', '')} {profile.get('name', '')}".strip()
    team_alias = str(profile.get("alias", "")).strip()
    rows = []
    for p in profile.get("players", []) or []:
        rows.append({
            "nba_id": extract_nba_id(p),
            "player": p.get("full_name"),
            "team": team_name,
            "team_alias": team_alias,
            "position": p.get("position") or p.get("primary_position"),
            "experience": p.get("experience"),
            "status": p.get("status"),
            "salary": p.get("salary"),
            "sr_player_id": p.get("id") or p.get("sr_id"),
        })
    return rows


def fetch_all_salaries(access_override: str | None = None) -> pd.DataFrame:
    api_key, env_access = load_api_key()
    access, hierarchy = detect_access_level(api_key, access_override or env_access)
    teams = extract_teams(hierarchy)

    if not teams:
        raise RuntimeError("Daftar tim dari Sportradar league/hierarchy kosong.")

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    all_rows = []
    total = len(teams)
    log(f"=== Mengambil profil & gaji {total} tim dari Sportradar ({access}) ===")

    for i, t in enumerate(teams, start=1):
        alias = t["alias"] or t["id"]
        cache_file = CACHE_DIR / f"{alias}.json"

        if cache_file.exists():
            profile = json.loads(cache_file.read_text(encoding="utf-8"))
            log(f"[{i}/{total}] ⏭ {alias} ({t['name']}): dari cache")
        else:
            url = f"{BASE_URL.format(access=access)}/teams/{t['id']}/profile.json"
            log(f"[{i}/{total}] Mengambil {alias} ({t['name']}) ...")
            profile = request_json(url, api_key, f"{alias} ({t['name']})")
            cache_file.write_text(json.dumps(profile), encoding="utf-8")
            time.sleep(REQUEST_DELAY)

        rows = parse_team_players(profile)
        all_rows.extend(rows)
        has_sal = sum(1 for r in rows if r["salary"] is not None)
        log(f"   ✓ {len(rows)} pemain ({has_sal} punya data salary)")

    df = pd.DataFrame(all_rows, columns=COLS)
    return df


def main() -> None:
    parser = argparse.ArgumentParser(description="Ambil data gaji pemain NBA dari Sportradar.")
    parser.add_argument(
        "--refresh", "--force", action="store_true", dest="refresh",
        help="hapus cache dan ambil ulang semua tim",
    )
    parser.add_argument(
        "--access", choices=["trial", "production"], default=None,
        help="paksa access level Sportradar (default: deteksi otomatis)",
    )
    args = parser.parse_args()

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if args.refresh and CACHE_DIR.exists():
        shutil.rmtree(CACHE_DIR)
        log("🗑 Cache gaji dihapus")

    if OUT_FILE.exists() and not args.refresh:
        cached = pd.read_csv(OUT_FILE)
        log(f"⏭ {OUT_FILE} sudah ada ({len(cached)} baris), gunakan --refresh untuk ambil ulang.")
        return

    df = fetch_all_salaries(access_override=args.access)
    df.to_csv(OUT_FILE, index=False)
    log(f"💾 Disimpan: {OUT_FILE} ({len(df)} baris, {len(df.columns)} kolom)")


if __name__ == "__main__":
    main()
