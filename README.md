# EditorIA

> **A editoria do seu negócio, tocada por IA.** Blog + redes sociais com aprovação humana em cada etapa.

Serviço LangGraph (FastAPI) de geração de conteúdo para **blog + redes sociais** com aprovação humana entre fases. Modelado a partir de `langgraph-diretoria-agents` (produção em `dlang.bru.ia.br`); este serviço roda no mesmo Docker Swarm/Portainer em **`editoria.brunogoulart.com.br`** (porta interna 8110).

> DNS: criar A record `editoria.brunogoulart.com.br` → IP da VPS; o Traefik emite o certificado (Let's Encrypt) automaticamente.

> **Este diretório é temporário no repositório Diretoria-APP.** Ele será extraído para o repositório independente **`editoria`** — veja `MIGRATION_PROMPT.md`.

## Arquitetura

**3 agentes, 1 grafo:**

| Agente | Função |
|---|---|
| `blog_agent` | Artigo Markdown 1.000–1.500 palavras, regras editoriais rígidas (H2 a cada 150–300 palavras, pirâmide invertida, intro/conclusão autossuficientes) |
| `social_agent` | Copy por rede — **rede-alvo é parâmetro** (facebook, instagram, x, linkedin, tiktok), specs em `app/constants.py` injetadas no prompt |
| `image_agent` | 3 modos: `generate` (prompt → GPT Image ou Nano Banana → Supabase Storage), `describe` (lê imagem da URL e enriquece o brief), `attach` (só vincula a URL) |

**Fluxo (fases disparadas por endpoint, estado em Redis):**

```
POST /content/start        → [describe_image] → blog_agent | social_agent → awaiting_text_approval
POST /content/revise       → regenera o texto com feedback humano
POST /content/approve-text → se image_mode=generate: build_image_prompt → generate_image → awaiting_image_approval
                             senão: finalize → ready_to_publish
POST /content/revise-image → regenera prompt+imagem com feedback
POST /content/approve-image→ finalize → ready_to_publish
GET  /content/result/{id}  → estado atual (polling React / pickup n8n)
GET  /content/health       → Redis + Supabase
```

**Prompts (XML, 3 camadas)** na tabela Supabase `content_prompts` (migration em `supabase/migrations/`):
- `master` — regras do motor, nunca mudam (blog_master, social_master, image_master)
- `persona` — por segmento (restaurante, hotel, agencia, generico como fallback)
- `brand_voice` — vem no request, por cliente

**Imagem:** toda geração passa **obrigatoriamente pelo OpenRouter** (Unified Image API, `POST /api/v1/images`), com a mesma `OPENROUTER_API_KEY` do texto. Switch via `IMAGE_PROVIDER` (`gpt_image` → `openai/gpt-image-1` | `nano_banana` → `google/gemini-2.5-flash-image`) ou por request. Midjourney foi descartado (sem API oficial). Aspect ratios por rede: blog/instagram/facebook 4:5, linkedin/x 16:9, tiktok 9:16 — honrados pelo `nano_banana`; o `gpt-image-1` não expõe controle de dimensão via OpenRouter e gera no tamanho default do modelo.

## Rodar local

```bash
pip install -r requirements-local.txt
cp .env.local.example .env.local   # preencher chaves
uvicorn local_content_api:app --port 8110 --reload
```

Ou com Docker: `docker compose up --build`

## Deploy (Swarm / Portainer)

```bash
docker build -t seuusuario/editoria-langgraph:latest .
docker push seuusuario/editoria-langgraph:latest
```

No Portainer, stack com `docker-stack.yml`; variáveis: `EDITORIA_IMAGE`, `OPENROUTER_API_KEY`, `IMAGE_PROVIDER`, `REDIS_URL`, `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY`.

Antes do primeiro deploy: aplicar `supabase/migrations/20260707120000_content_prompts.sql` no projeto Supabase (cria tabela, view, bucket `content-images` e seeds dos prompts).

## Integração no ecossistema

- **Aprovação (telas):** app React (bizu-hub) — chama `/content/start`, exibe draft, `/content/approve-text`, exibe imagem, `/content/approve-image`.
- **Publicação social:** n8n — recebe payload `ready_to_publish` (webhook ou polling em `/content/result/{id}`) e publica via APIs Meta/LinkedIn/X/TikTok.
- **Publicação blog:** app React grava direto no Postgres (Drizzle).
