"""
ArtBlast | Art Jobs — Coletor de vagas via Discord REST API.

Abordagem REST-only: sem WebSocket, sem dependência de discord.py.
Funciona em ambientes com acesso restrito a discord.com/api/*.

Autenticação (ordem de prioridade):
  1. DISCORD_USER_TOKEN  — user token da conta que está no servidor
  2. DISCORD_BOT_TOKEN   — bot token (requer bot no servidor)

Como obter o DISCORD_USER_TOKEN:
  1. Abra https://discord.com no Chrome e faça login
  2. Pressione F12 → aba Application → Local Storage → https://discord.com
  3. Copie o valor da chave "token" (sem as aspas)
  Ou: F12 → Network → filtre por "discord.com/api" → inspecione
      o header "Authorization" de qualquer requisição.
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
BOT_TOKEN = os.environ.get("DISCORD_BOT_TOKEN", "").strip()
TOKEN_FILE = Path("/home/user/artlist-job-research/.discord_token")

if USER_TOKEN:
    AUTH_HEADER = USER_TOKEN
    AUTH_MODE = "user"
elif TOKEN_FILE.exists():
    saved = TOKEN_FILE.read_text().strip()
    if saved:
        AUTH_HEADER = saved
        AUTH_MODE = "user (arquivo)"
    else:
        AUTH_HEADER = f"Bot {BOT_TOKEN}"
        AUTH_MODE = "bot"
elif BOT_TOKEN:
    AUTH_HEADER = f"Bot {BOT_TOKEN}"
    AUTH_MODE = "bot"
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
    "animator",
    "motion graphics",
]

EXCLUDE_TERMS = ["games", "game studio", "gameplay", "gaming", "vfx", "unreal", "animator"]

# Countries whose primary spoken language is English or Portuguese.
# Job posts explicitly tagged with any other country are dropped even if
# the text otherwise passes the include-term filter (allowlist, not
# denylist — the universe of "other" countries is too large to enumerate).
EN_PT_COUNTRIES = [
    "united states", "usa", "u.s.a", "united kingdom", "u.k.", "england",
    "scotland", "wales", "northern ireland", "canada", "australia",
    "new zealand", "ireland", "south africa",
    "brazil", "brasil", "portugal", "angola", "mozambique", "moçambique",
    "cape verde", "cabo verde", "guinea-bissau", "guiné-bissau",
    "east timor", "timor-leste", "são tomé", "sao tome",
]

# Common non-English/Portuguese-speaking countries seen in job feeds.
# Used only to positively detect a disqualifying location; anything not
# on either list is left unfiltered (can't tell, so don't drop it).
OTHER_COUNTRIES = [
    "belarus", "morocco", "mexico", "germany", "france", "spain", "italy",
    "netherlands", "poland", "sweden", "norway", "denmark", "finland",
    "russia", "china", "japan", "south korea", "turkey", "argentina",
    "chile", "colombia", "israel", "ukraine", "czech republic", "austria",
    "belgium", "switzerland", "india", "pakistan", "indonesia", "vietnam",
    "thailand", "philippines", "egypt", "united arab emirates", "saudi arabia",
    "nigeria", "kenya", "ghana", "romania", "hungary", "greece", "serbia",
    "croatia", "bulgaria", "slovakia", "slovenia", "lithuania", "latvia",
    "estonia", "iceland", "malaysia", "singapore", "taiwan", "hong kong",
]


def location_allowed(text: str) -> bool:
    lower = text.lower()
    if any(c in lower for c in OTHER_COUNTRIES):
        return False
    return True

TODAY = datetime.now(timezone.utc).date()
YESTERDAY = TODAY - timedelta(days=1)

OUTPUT_DIR = Path("/home/user/artlist-job-research/reports")
OUTPUT_DIR.mkdir(exist_ok=True)

# Snowflake timestamps for message history filtering
# Discord snowflake = (timestamp_ms - DISCORD_EPOCH) << 22
DISCORD_EPOCH = 1420070400000

def date_to_snowflake(d: "datetime") -> int:
    ms = int(d.timestamp() * 1000)
    return (ms - DISCORD_EPOCH) << 22

YESTERDAY_START = datetime(YESTERDAY.year, YESTERDAY.month, YESTERDAY.day, 0, 0, 0, tzinfo=timezone.utc)
TODAY_START     = datetime(TODAY.year,     TODAY.month,     TODAY.day,     0, 0, 0, tzinfo=timezone.utc)

AFTER_SNOWFLAKE  = str(date_to_snowflake(YESTERDAY_START))
BEFORE_SNOWFLAKE = str(date_to_snowflake(TODAY_START))


# ── REST client ────────────────────────────────────────────────────────────────

SESSION = cffi.Session()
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
        resp = SESSION.get(url, headers=HEADERS, params=params, timeout=30)
        if resp.status_code == 429:
            retry_after = float(resp.json().get("retry_after", 1.0))
            print(f"    [!] Rate limited. Aguardando {retry_after:.1f}s…")
            time.sleep(retry_after + 0.2)
            continue
        if resp.status_code == 401:
            print(f"[ERRO] Token inválido (401). Verifique DISCORD_USER_TOKEN.", file=sys.stderr)
            sys.exit(1)
        if resp.status_code == 403:
            return None  # no permission
        resp.raise_for_status()
        return resp.json()
    return None


# ── filters ────────────────────────────────────────────────────────────────────

def passes_filter(text: str) -> bool:
    lower = text.lower()
    if any(ex in lower for ex in EXCLUDE_TERMS):
        return False
    if not any(inc in lower for inc in INCLUDE_TERMS):
        return False
    if not location_allowed(text):
        return False
    return True


def is_yesterday(snowflake_id: str) -> bool:
    ts_ms = (int(snowflake_id) >> 22) + DISCORD_EPOCH
    dt = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc)
    return dt.date() == YESTERDAY


# ── extraction ─────────────────────────────────────────────────────────────────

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


def build_summary(lines: list[str]) -> str:
    # lines[0] is the "Title at Company" header; the next line(s) typically
    # hold "flag Country • work-type • salary • level" style metadata.
    parts: list[str] = []
    for line in lines[1:3]:
        if re.match(r"^apply\b", line, re.IGNORECASE) or line == "---":
            continue
        parts += [p.strip() for p in re.split(r"•", line) if p.strip()]
    parts = [p for p in parts if "first to apply" not in p.lower()]
    return " | ".join(parts[:3])


def extract_job(msg: dict, channel_name: str) -> dict:
    text = message_text(msg)
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    header = lines[0] if lines else ""

    # Strip a leading emoji/symbol (e.g. "👤 ") before the title.
    segment = re.sub(r"^[^\w]+", "", header).strip()

    if " at " in segment:
        cargo, empresa = segment.rsplit(" at ", 1)
        cargo = cargo.strip()[:120] or "N/D"
        empresa = empresa.strip()[:80] or "N/D"
    else:
        cargo = segment[:120] or "N/D"
        empresa = "N/D"

    return {
        "cargo": cargo,
        "empresa": empresa,
        "apply_link": extract_link(text),
        "descricao": build_summary(lines)[:400] or "N/D",
        "canal": channel_name,
        "data_coleta": str(TODAY),
    }


# ── main collection ────────────────────────────────────────────────────────────

def collect() -> tuple[list[dict], list[dict]]:
    results: list[dict] = []
    errors: list[dict] = []

    # 1. Identify the user / validate token
    print(f"[→] Validando token ({AUTH_MODE})…")
    me = api_get("/users/@me")
    if me is None:
        print("[ERRO] Falha ao validar token.")
        sys.exit(1)
    print(f"[✓] Autenticado como: {me.get('username')}#{me.get('discriminator')} (ID: {me.get('id')})")

    # 2. List guilds the user/bot is in
    guilds = api_get("/users/@me/guilds") or []
    print(f"[i] Total de servidores: {len(guilds)}")

    target_guild = None
    for g in guilds:
        if any(kw in g["name"].lower() for kw in TARGET_GUILD_NAMES_KW):
            target_guild = g
            break

    if target_guild is None:
        names = [g["name"] for g in guilds]
        print(f"[!] Servidor ArtBlast não encontrado entre: {names[:15]}")
        errors.append({
            "erro": "Servidor ArtBlast não encontrado",
            "servidores_disponiveis": names[:20],
        })
        return results, errors

    guild_id = target_guild["id"]
    print(f"[✓] Servidor: «{target_guild['name']}» (ID: {guild_id})")

    # 3. Get channels
    channels_raw = api_get(f"/guilds/{guild_id}/channels") or []
    channel_map = {ch["name"]: ch for ch in channels_raw if ch.get("type") == 0}  # type 0 = text
    print(f"[i] Canais de texto encontrados: {len(channel_map)}")

    # 4. Read messages for each target channel
    for ch_name in TARGET_CHANNELS:
        ch = channel_map.get(ch_name)
        if ch is None:
            print(f"[!] Canal «{ch_name}» não encontrado — pulando.")
            errors.append({"canal": ch_name, "erro": "Canal não encontrado"})
            continue

        ch_id = ch["id"]
        print(f"[→] #{ch_name} (ID: {ch_id}) — mensagens de {YESTERDAY}…")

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

            # Discord returns newest-first; filter to yesterday only
            batch_yesterday = [
                m for m in batch
                if is_yesterday(m["id"]) and int(m["id"]) < int(BEFORE_SNOWFLAKE)
            ]

            # If oldest message in batch is already before yesterday, stop
            oldest_in_batch = min(int(m["id"]) for m in batch)
            if oldest_in_batch < int(AFTER_SNOWFLAKE):
                # We've gone before our window — process what's in window and stop
                batch = [m for m in batch if int(m["id"]) >= int(AFTER_SNOWFLAKE)]
                for msg in batch:
                    count_read += 1
                    text = message_text(msg)
                    if passes_filter(text):
                        count_kept += 1
                        results.append(extract_job(msg, ch_name))
                break

            for msg in batch:
                count_read += 1
                text = message_text(msg)
                if passes_filter(text):
                    count_kept += 1
                    results.append(extract_job(msg, ch_name))

            if len(batch) < 100:
                break

            last_id = max(m["id"] for m in batch)
            time.sleep(0.3)  # gentle rate-limit buffer

        print(f"    lidas={count_read}  aceitas={count_kept}")

    return results, errors


# ── report ─────────────────────────────────────────────────────────────────────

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


def save_markdown(results: list, errors: list) -> Path:
    lines = [
        f"# Vagas ArtBlast | Art Jobs — {YESTERDAY}",
        "",
        f"**Data de coleta:** {TODAY}  ",
        f"**Total de vagas relevantes:** {len(results)}",
        "",
    ]

    if not results:
        lines.append("_Nenhuma vaga relevante encontrada._")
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


# ── entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print(f"[i] Data de referência (ontem): {YESTERDAY}")
    print(f"[i] Data de coleta (hoje):      {TODAY}")

    results, errors = collect()

    json_path = save_json(results, errors)
    md_path   = save_markdown(results, errors)

    print(f"\n[✓] JSON   → {json_path}")
    print(f"[✓] Report → {md_path}")
    print(f"\n{'═' * 60}")
    print(f"  RESULTADO: {len(results)} vaga(s) coletada(s)")
    print(f"{'═' * 60}")

    for job in results:
        print(f"\n  [{job['canal']}] {job['cargo']} @ {job['empresa']}")
        print(f"    ↳ {job['apply_link']}")
