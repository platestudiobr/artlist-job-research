# ArtBlast Job Collector — Configuração

## Problema atual

O bot `elielgvsbot` está apenas no servidor **Plate Studio** e precisa ser adicionado ao servidor **ArtBlast | Art Jobs** para coletar as vagas.

---

## Opção A — Adicionar o Bot ao Servidor ArtBlast (recomendado)

1. Peça ao administrador do servidor ArtBlast | Art Jobs para acessar este link e aprovar o bot:

   **Link de convite do bot:**
   ```
   https://discord.com/api/oauth2/authorize?client_id=1501555172567027822&permissions=66560&scope=bot
   ```
   Permissões necessárias: **Ler Mensagens** + **Ler Histórico de Mensagens**

2. Após o bot ser adicionado, rode o coletor:
   ```bash
   python3 collect_jobs.py
   ```

---

## Opção B — Usar o Token de Usuário (sua conta pessoal)

Se você já é membro do servidor ArtBlast, pode usar seu token pessoal do Discord:

### Como obter o token:

**Método 1 — Chrome/Firefox DevTools:**
1. Acesse https://discord.com e faça login
2. Pressione **F12** → aba **Application** (Chrome) ou **Storage** (Firefox)
3. Clique em **Local Storage** → **https://discord.com**
4. Copie o valor da chave **`token`** (sem as aspas)

**Método 2 — Aba Network:**
1. Acesse https://discord.com e faça login
2. Pressione F12 → aba **Network**
3. Faça qualquer ação no Discord (abrir um servidor)
4. Filtre por `discord.com/api`
5. Clique em qualquer requisição → **Headers** → copie o valor de **Authorization**

### Configurar o token:

```bash
export DISCORD_USER_TOKEN="seu_token_aqui"
python3 collect_jobs.py
```

Ou adicione ao ambiente do projeto:
```bash
echo "DISCORD_USER_TOKEN=seu_token_aqui" >> .env
```

---

## Executar o Coletor

```bash
cd /home/user/artlist-job-research
python3 collect_jobs.py
```

Os relatórios são salvos em `reports/`:
- `reports/vagas_YYYY-MM-DD.json` — dados estruturados
- `reports/vagas_YYYY-MM-DD.md`  — relatório legível

---

## Canais monitorados

| Canal | Descrição |
|-------|-----------|
| `#3d-jobs` | Vagas de 3D em geral |
| `#motion-design-jobs` | Vagas de Motion Design |
| `#remote-jobs` | Vagas remotas |
| `#brazil-jobs` | Vagas no Brasil |

## Termos de inclusão

- motion designer, 3d motion designer, 3d artist
- lighting artist, look development, lookdev
- animator, motion graphics

## Termos de exclusão

- games, game studio, gameplay, gaming, vfx, unreal, animator

Nota: "animator" aparece nas duas listas (inclusão e exclusão) por vir assim
especificado no pedido original — na prática isso remove todas as vagas de
animator, já que a exclusão tem prioridade sobre a inclusão.

## Filtro de localidade

Somente vagas em países de língua inglesa ou portuguesa (EUA, Reino Unido,
Canadá, Austrália, Nova Zelândia, Irlanda, África do Sul, Brasil, Portugal,
Angola, Moçambique, Cabo Verde, Guiné-Bissau, Timor-Leste, São Tomé e
Príncipe). Vagas com país identificado fora dessa lista são descartadas.
