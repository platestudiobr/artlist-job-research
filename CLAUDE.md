# artlist-job-research — Configuração do Ambiente

## Tokens Discord (variáveis de ambiente já configuradas)

Os tokens estão disponíveis via variáveis de ambiente — não precisam ser redefinidos:

| Variável | Descrição |
|---|---|
| `DISCORD_USER_TOKEN` | Token do usuário `elielgvs` (conta membro do servidor ArtBlast) |
| `DISCORD_BOT_TOKEN` | Token do bot `elielgvsbot` (client ID: 1501555172567027822) |
| `DISCORD_EMAIL` | E-mail da conta Discord |
| `DISCORD_PASSWORD` | Senha da conta Discord |

O script `collect_jobs.py` usa `DISCORD_USER_TOKEN` por padrão (prioridade sobre bot token).
O servidor alvo **ArtBlast | Art Jobs** (ID: `1444268886005645322`) já é acessível com esses tokens.

## Como rodar

```bash
python3 collect_jobs.py
```

Relatórios gerados em `reports/vagas_YYYY-MM-DD.{json,md}`.

## Canais monitorados (task atual)

- `#3d-jobs`
- `#motion-design-jobs`
- `#remote-jobs`
- `#brazil-jobs`

## Filtros ativos

**Inclusão:** motion designer, 3d motion designer, 3d artist, lighting artist, look development, lookdev, motion graphics

**Exclusão:** games, game studio, gameplay, gaming, vfx, unreal, animator

**Localidades:** somente países de língua inglesa ou portuguesa
