"""
Coletor customizado — ETAPA 1 da tarefa diária.
Canais: 3d-jobs, motion-design-jobs, remote-jobs, brazil-jobs
Referência: mensagens do dia anterior.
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
    "animator",
    "motion graphics",
]

EXCLUDE_TERMS = [
    "games",
    "game studio",
    "gameplay",
    "gaming",
    "vfx",
    "unreal",
]

# Locais que falam inglês ou português — keeps
ALLOWED_LOCATIONS = [
    "usa", "united states", "us-based", "u.s.", "new york", "los angeles",
    "san francisco", "chicago", "austin", "seattle", "miami", "remote",
    "worldwide", "global", "anywhere",
    "uk", "united kingdom", "england", "london", "manchester", "edinburgh",
    "canada", "toronto", "vancouver", "montreal",
    "australia", "sydney", "melbourne",
    "ireland", "dublin",
    "new zealand", "auckland",
    "brazil", "brasil", "são paulo", "sao paulo", "rio de janeiro",
    "belo horizonte", "curitiba", "florianópolis", "florianopolis",
    "portugal", "lisboa", "lisbon", "porto",
    "south africa", "cape town", "johannesburg",
]

# Locais explicitamente não inglês/português — rejeita se mencionados SEM allowed
NON_EN_PT_LOCATIONS = [
    "germany", "deutschland", "berlin", "munich", "hamburg",
    "france", "paris", "lyon",
    "spain", "españa", "madrid", "barcelona",
    "italy", "italia", "milan", "rome",
    "netherlands", "amsterdam",
    "sweden", "stockholm",
    "norway", "oslo",
    "denmark", "copenhagen",
    "finland", "helsinki",
    "poland", "warsaw",
    "japan", "tokyo", "osaka",
    "china", "beijing", "shanghai",
    "korea", "seoul",
    "india", "bangalore", "mumbai",
    "russia", "moscow",
    "mexico", "ciudad de mexico",
    "argentina", "buenos aires",
    "colombia", "bogota",
    "chile", "santiago",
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
            print(f"    [!] Erro de conexão (tentativa {attempt+1}): {e}")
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
        if resp.status_code not in (200, 201, 204):
            print(f"    [!] HTTP {resp.status_code} em {path}")
            return None
        return resp.json()
    return None


def passes_content_filter(text: str) -> bool:
    lower = text.lower()
    if any(ex in lower for ex in EXCLUDE_TERMS):
        return False
    return any(inc in lower for inc in INCLUDE_TERMS)


def passes_location_filter(text: str) -> bool:
    """Mantém vagas em inglês/português; descarta se mencionar só locais não-EN/PT."""
    lower = text.lower()
    has_allowed  = any(loc in lower for loc in ALLOWED_LOCATIONS)
    has_rejected = any(loc in lower for loc in NON_EN_PT_LOCATIONS)

    if has_allowed:
        return True
    if has_rejected:
        return False
    # Sem menção de local → assume inglês (canal global)
    return True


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
            parts.append(f"{field.get('name','')} {field.get('value','')}")
    return "\n".join(filter(None, parts)).strip()


def extract_link(text: str) -> str:
    urls = re.findall(r"https?://\S+", text)
    for u in urls:
        clean = u.rstrip(").,>|")
        if any(k in clean.lower() for k in [
            "apply", "job", "career", "lever", "greenhouse",
            "ashby", "workable", "breezy", "indeed", "linkedin",
            "notion", "bamboo", "smartrecruiters", "otta", "wellfound",
            "join", "hire", "talent", "work",
        ]):
            return clean
    return urls[0].rstrip(").,>|") if urls else "Link não encontrado"


def build_summary(text: str) -> str:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    lines = [l for l in lines if not re.match(r"^https?://\S+$", l)]
    chosen = lines[:3]
    return " | ".join(chosen)


def extract_job(msg: dict, channel_name: str) -> dict:
    text  = message_text(msg)
    lines = [l.strip() for l in text.splitlines() if l.strip()]

    cargo = lines[0][:120] if lines else "N/D"

    emp_match = re.search(
        r"(?:at|@|with|for)\s+([A-Z][^\n|–\-,]{1,60}?)(?:\s*[|\-–,]|\s*$|\s*\n)",
        text,
    )
    empresa = emp_match.group(1).strip()[:80] if emp_match else "N/D"

    return {
        "cargo":       cargo,
        "empresa":     empresa,
        "apply_link":  extract_link(text),
        "descricao":   build_summary(text)[:400],
        "canal":       channel_name,
        "data_coleta": str(TODAY),
    }


def collect() -> tuple[list[dict], list[dict]]:
    results: list[dict] = []
    errors:  list[dict] = []

    print(f"[→] Validando token ({AUTH_MODE})…")
    me = api_get("/users/@me")
    if not me:
        print("[ERRO] Falha ao validar token.")
        sys.exit(1)
    print(f"[✓] Autenticado como: {me.get('username')} (ID: {me.get('id')})")

    guilds = api_get("/users/@me/guilds") or []
    print(f"[i] Servidores encontrados: {len(guilds)}")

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
    channel_map  = {ch["name"]: ch for ch in channels_raw if ch.get("type") == 0}
    print(f"[i] Canais de texto: {len(channel_map)} — {sorted(channel_map.keys())[:20]}")

    for ch_name in TARGET_CHANNELS:
        ch = channel_map.get(ch_name)
        if ch is None:
            print(f"[!] Canal «{ch_name}» não encontrado — pulando.")
            errors.append({"canal": ch_name, "erro": "Canal não encontrado"})
            continue

        ch_id = ch["id"]
        print(f"[→] #{ch_name} (ID: {ch_id}) — mensagens de {YESTERDAY}…")

        count_read = count_kept = count_loc_filtered = 0
        last_id    = None
        done       = False

        while not done:
            after = last_id if last_id else AFTER_SNOWFLAKE
            params = {"limit": "100", "after": after}

            batch = api_get(f"/channels/{ch_id}/messages", params=params)

            if batch is None:
                print(f"    [!] Sem acesso a #{ch_name} (403).")
                errors.append({"canal": ch_name, "erro": "Sem permissão (403)"})
                break

            if not batch:
                break

            # Sort ascending by id
            batch.sort(key=lambda m: int(m["id"]))

            for msg in batch:
                msg_id = int(msg["id"])

                if msg_id >= int(BEFORE_SNOWFLAKE):
                    done = True
                    break

                if msg_id < int(AFTER_SNOWFLAKE):
                    continue

                if not is_yesterday(msg["id"]):
                    continue

                count_read += 1
                text = message_text(msg)

                if not passes_content_filter(text):
                    continue

                if not passes_location_filter(text):
                    count_loc_filtered += 1
                    continue

                count_kept += 1
                results.append(extract_job(msg, ch_name))

            if len(batch) < 100 or done:
                break

            last_id = batch[-1]["id"]
            time.sleep(0.4)

        print(f"    lidas={count_read}  aceitas={count_kept}  loc_filtradas={count_loc_filtered}")

    return results, errors


def save_json(results: list, errors: list) -> Path:
    payload = {
        "data_referencia": str(YESTERDAY),
        "data_coleta":     str(TODAY),
        "total_vagas":     len(results),
        "vagas":           results,
        "erros":           errors,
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
        lines.append("_Nenhuma vaga relevante encontrada para o período._")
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


if __name__ == "__main__":
    print(f"[i] Referência (ontem): {YESTERDAY}")
    print(f"[i] Coleta (hoje):      {TODAY}")
    print(f"[i] Canais: {TARGET_CHANNELS}")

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
