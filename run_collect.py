"""
Coleta de vagas ArtBlast — parâmetros desta sessão (2026-06-18).
Canais: 3d-jobs, motion-design-jobs, remote-jobs, brazil-jobs
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from curl_cffi import requests as cffi

# ── auth ──────────────────────────────────────────────────────────────────────
USER_TOKEN = os.environ.get("DISCORD_USER_TOKEN", "").strip()
BOT_TOKEN  = os.environ.get("DISCORD_BOT_TOKEN", "").strip()

if USER_TOKEN:
    AUTH_HEADER = USER_TOKEN
    AUTH_MODE   = "user"
elif BOT_TOKEN:
    AUTH_HEADER = f"Bot {BOT_TOKEN}"
    AUTH_MODE   = "bot"
else:
    print("[ERRO] Defina DISCORD_USER_TOKEN ou DISCORD_BOT_TOKEN.", file=sys.stderr)
    sys.exit(1)

# ── config ────────────────────────────────────────────────────────────────────
DISCORD_API = "https://discord.com/api/v10"

TARGET_GUILD_NAMES_KW = ["artblast", "art jobs", "artlist"]

TARGET_CHANNELS = [
    "3d-jobs",
    "motion-design-jobs",
    "remote-jobs",
    "brazil-jobs",
]

INCLUDE_TERMS = [
    "motion designer",
    "3d motion designer",
    "3d artist",
    "lighting artist",
    "look development",
    "lookdev",
    "motion graphics",
]

# Exclusão obrigatória (inclui: games, vfx, unreal, animator)
EXCLUDE_TERMS = [
    "games",
    "game studio",
    "gameplay",
    "gaming",
    "vfx",
    "unreal",
    "animator",
]

# Localidades aceitas — inglês e português
ALLOWED_LOCATION_KW = [
    "remote", "remoto", "anywhere",
    "united states", "usa", "us-based", "u.s.",
    "united kingdom", "uk", "london", "manchester",
    "canada", "toronto", "vancouver",
    "australia", "sydney", "melbourne",
    "new zealand",
    "ireland", "dublin",
    "brazil", "brasil", "são paulo", "sao paulo", "rio de janeiro",
    "portugal", "lisboa", "lisbon", "porto",
]

TODAY     = datetime.now(timezone.utc).date()
YESTERDAY = TODAY - timedelta(days=1)

OUTPUT_DIR = Path("/home/user/artlist-job-research/reports")
OUTPUT_DIR.mkdir(exist_ok=True)

DISCORD_EPOCH = 1420070400000

def date_to_snowflake(d: datetime) -> int:
    ms = int(d.timestamp() * 1000)
    return (ms - DISCORD_EPOCH) << 22

YESTERDAY_START = datetime(YESTERDAY.year, YESTERDAY.month, YESTERDAY.day, 0, 0, 0, tzinfo=timezone.utc)
TODAY_START     = datetime(TODAY.year,     TODAY.month,     TODAY.day,     0, 0, 0, tzinfo=timezone.utc)
AFTER_SNOWFLAKE  = str(date_to_snowflake(YESTERDAY_START))
BEFORE_SNOWFLAKE = str(date_to_snowflake(TODAY_START))

SESSION = cffi.Session(impersonate="chrome120")
HEADERS = {
    "Authorization": AUTH_HEADER,
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}


def api_get(path: str, params: dict | None = None, retries: int = 3) -> Any:
    url = DISCORD_API + path
    for attempt in range(retries):
        try:
            resp = SESSION.get(url, headers=HEADERS, params=params, timeout=30, verify=False)
        except Exception as e:
            print(f"    [!] Erro de rede ({attempt+1}/{retries}): {e}")
            time.sleep(2 ** attempt)
            continue
        if resp.status_code == 429:
            retry_after = float(resp.json().get("retry_after", 1.0))
            print(f"    [!] Rate limited. Aguardando {retry_after:.1f}s…")
            time.sleep(retry_after + 0.2)
            continue
        if resp.status_code == 401:
            print(f"[ERRO] Token inválido (401).", file=sys.stderr)
            sys.exit(1)
        if resp.status_code == 403:
            return None
        resp.raise_for_status()
        return resp.json()
    return None


def passes_filter(text: str) -> bool:
    lower = text.lower()
    if any(ex in lower for ex in EXCLUDE_TERMS):
        return False
    return any(inc in lower for inc in INCLUDE_TERMS)


def passes_location(text: str) -> bool:
    """Return True if the job is for an English- or Portuguese-speaking location."""
    lower = text.lower()
    return any(kw in lower for kw in ALLOWED_LOCATION_KW)


def is_yesterday(snowflake_id: str) -> bool:
    ts_ms = (int(snowflake_id) >> 22) + DISCORD_EPOCH
    dt = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc)
    return dt.date() == YESTERDAY


def message_text(msg: dict) -> str:
    parts = [msg.get("content", "")]
    for embed in msg.get("embeds", []):
        if embed.get("title"):
            parts.append(embed["title"])
        if embed.get("description"):
            parts.append(embed["description"])
        for field in embed.get("fields", []):
            parts.append(f"{field.get('name','')}: {field.get('value','')}")
    return "\n".join(filter(None, parts)).strip()


def extract_link(text: str) -> str:
    urls = re.findall(r"https?://\S+", text)
    for u in urls:
        clean = u.rstrip(").,>")
        if any(k in clean.lower() for k in [
            "apply", "job", "career", "lever", "greenhouse",
            "ashby", "workable", "breezy", "indeed", "linkedin",
            "notion", "bamboo", "smartrecruiters", "otta", "wellfound",
        ]):
            return clean
    return urls[0].rstrip(").,>") if urls else "Link não encontrado"


def build_summary(text: str) -> str:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    lines = [l for l in lines if not re.match(r"^https?://\S+$", l)]
    return " | ".join(lines[:3])


def extract_job(msg: dict, channel_name: str) -> dict:
    text = message_text(msg)
    first_lines = [l.strip() for l in text.splitlines() if l.strip()]

    cargo = first_lines[0][:120] if first_lines else "N/D"

    empresa_match = re.search(
        r"(?:at|@|with|for)\s+([A-Z][^\n|–\-,]{1,60}?)(?:\s*[|\-–,]|\s*$|\s*\n)",
        text,
    )
    empresa = empresa_match.group(1).strip()[:80] if empresa_match else "N/D"

    return {
        "cargo": cargo,
        "empresa": empresa,
        "apply_link": extract_link(text),
        "descricao": build_summary(text)[:400],
        "canal": channel_name,
        "data_coleta": str(TODAY),
    }


def fetch_channel_messages(ch_id: str, ch_name: str) -> tuple[list[dict], list[dict]]:
    results, errors = [], []
    count_read = count_kept = 0
    last_id = None

    while True:
        params: dict[str, str] = {"limit": "100", "after": AFTER_SNOWFLAKE}
        if last_id:
            params["after"] = last_id

        batch = api_get(f"/channels/{ch_id}/messages", params=params)

        if batch is None:
            print(f"    [!] Sem acesso a #{ch_name} (403).")
            errors.append({"canal": ch_name, "erro": "Sem permissão (403)"})
            break

        if not batch:
            break

        oldest_in_batch = min(int(m["id"]) for m in batch)
        if oldest_in_batch < int(AFTER_SNOWFLAKE):
            batch = [m for m in batch if int(m["id"]) >= int(AFTER_SNOWFLAKE)]

        for msg in batch:
            if not is_yesterday(msg["id"]):
                continue
            count_read += 1
            text = message_text(msg)
            if passes_filter(text) and passes_location(text):
                count_kept += 1
                results.append(extract_job(msg, ch_name))

        if oldest_in_batch < int(AFTER_SNOWFLAKE) or len(batch) < 100:
            break

        last_id = max(m["id"] for m in batch)
        time.sleep(0.3)

    print(f"    lidas={count_read}  aceitas={count_kept}")
    return results, errors


def collect() -> tuple[list[dict], list[dict]]:
    results: list[dict] = []
    errors: list[dict] = []

    print(f"[→] Validando token ({AUTH_MODE})…")
    me = api_get("/users/@me")
    if me is None:
        print("[ERRO] Falha ao validar token.")
        sys.exit(1)
    print(f"[✓] Autenticado como: {me.get('username')} (ID: {me.get('id')})")

    guilds = api_get("/users/@me/guilds") or []
    print(f"[i] Total de servidores: {len(guilds)}")

    target_guild = None
    for g in guilds:
        if any(kw in g["name"].lower() for kw in TARGET_GUILD_NAMES_KW):
            target_guild = g
            break

    if target_guild is None:
        names = [g["name"] for g in guilds]
        print(f"[!] Servidor ArtBlast não encontrado. Servidores: {names[:20]}")
        errors.append({"erro": "Servidor ArtBlast não encontrado", "servidores": names[:20]})
        return results, errors

    guild_id = target_guild["id"]
    print(f"[✓] Servidor: «{target_guild['name']}» (ID: {guild_id})")

    channels_raw = api_get(f"/guilds/{guild_id}/channels") or []
    channel_map = {ch["name"]: ch for ch in channels_raw if ch.get("type") == 0}
    print(f"[i] Canais de texto encontrados: {len(channel_map)}")
    print(f"[i] Canais disponíveis: {sorted(channel_map.keys())}")

    for ch_name in TARGET_CHANNELS:
        ch = channel_map.get(ch_name)
        if ch is None:
            print(f"[!] Canal «{ch_name}» não encontrado — pulando.")
            errors.append({"canal": ch_name, "erro": "Canal não encontrado"})
            continue

        ch_id = ch["id"]
        print(f"[→] #{ch_name} (ID: {ch_id}) — mensagens de {YESTERDAY}…")

        r, e = fetch_channel_messages(ch_id, ch_name)
        results.extend(r)
        errors.extend(e)

    return results, errors


def save_markdown(results: list, errors: list) -> Path:
    lines = [
        f"# Vagas ArtBlast | Art Jobs — {YESTERDAY}",
        "",
        f"**Data de coleta:** {TODAY}  ",
        f"**Total de vagas relevantes:** {len(results)}",
        "",
    ]

    if not results:
        lines.append("_Nenhuma vaga relevante encontrada para os filtros aplicados._")
    else:
        by_channel: dict[str, list] = {}
        for job in results:
            by_channel.setdefault(job["canal"], []).append(job)

        for ch, jobs in by_channel.items():
            lines += [f"## #{ch}  ({len(jobs)} vaga(s))", ""]
            for i, job in enumerate(jobs, 1):
                lines += [
                    f"### {i}. {job['cargo']}",
                    f"**Empresa:** {job['empresa']}  ",
                    f"**Candidatura:** <{job['apply_link']}>  ",
                    f"**Descrição:** {job['descricao']}  ",
                    f"**Canal:** #{job['canal']}  ",
                    f"**Coletado em:** {job['data_coleta']}  ",
                    "",
                ]

    if errors:
        lines += ["---", "## Avisos / Erros", ""]
        for e in errors:
            lines.append(f"- {json.dumps(e, ensure_ascii=False)}")

    path = OUTPUT_DIR / f"vagas_{YESTERDAY}.md"
    path.write_text("\n".join(lines))
    return path


def save_json(results: list, errors: list) -> Path:
    payload = {
        "data_referencia": str(YESTERDAY),
        "data_coleta": str(TODAY),
        "total_vagas": len(results),
        "vagas": results,
        "erros": errors,
    }
    path = OUTPUT_DIR / f"vagas_{YESTERDAY}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    return path


if __name__ == "__main__":
    print(f"[i] Data de referência (ontem): {YESTERDAY}")
    print(f"[i] Data de coleta (hoje):      {TODAY}")
    print(f"[i] Canais alvo: {TARGET_CHANNELS}")
    print(f"[i] Termos de inclusão: {INCLUDE_TERMS}")
    print(f"[i] Termos de exclusão: {EXCLUDE_TERMS}")
    print()

    results, errors = collect()

    json_path = save_json(results, errors)
    md_path   = save_markdown(results, errors)

    print(f"\n[✓] JSON   → {json_path}")
    print(f"[✓] Report → {md_path}")
    print(f"\n{'═'*60}")
    print(f"  RESULTADO: {len(results)} vaga(s) coletada(s)")
    print(f"{'═'*60}")
    for job in results:
        print(f"\n  [{job['canal']}] {job['cargo']} @ {job['empresa']}")
        print(f"    ↳ {job['apply_link']}")
