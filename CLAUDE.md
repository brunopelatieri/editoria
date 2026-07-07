# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## O que é

**EditorIA** — serviço LangGraph/FastAPI de geração de conteúdo (blog + redes sociais) com
aprovação humana entre fases. Extraído do Diretoria-APP; roda no mesmo Docker Swarm do serviço
irmão (`dlang.bru.ia.br`) em `https://editoria.brunogoulart.com.br` (porta interna 8110, rede
`bru`, Traefik/Portainer). O contrato REST para os consumidores (bizu-hub e n8n) está em
`docs/INTEGRATION.md`; o histórico de decisões de bootstrap em `MIGRATION_PROMPT.md`.

## Regras de trabalho (do dono do produto)

- Interação sempre em **PT-BR** (datas dd/mm/aaaa, timezone America/Sao_Paulo); ISO só para tools/DB.
- **Escopo fechado**: só blog + facebook/instagram/x/linkedin/tiktok; só os providers de imagem
  `gpt_image` e `nano_banana`. Não adicionar redes/providers sem decisão explícita do dono.
- Prompts de agentes sempre em **XML**, versionados na tabela `content_prompts` do Supabase
  (INSERT com `version+1`, **nunca** UPDATE do `raw_xml` antigo).
- Antes de mudanças estruturais: propor plano e aguardar aprovação.
- Atualizar os arquivos de contexto (este, README, `docs/INTEGRATION.md`) a cada mudança de
  arquitetura/rotas/deploy.

## Comandos

```bash
# desenvolvimento local (venv em .venv, Python 3.13)
./.venv/Scripts/python.exe -m pip install -r requirements-local.txt
./.venv/Scripts/python.exe -m uvicorn local_content_api:app --port 8110   # --reload p/ dev
curl http://localhost:8110/content/health   # diagnostica Redis + Supabase

# docker local
docker compose up --build
```

Não há suite de testes nem linter configurados. CI (`.github/workflows/docker-image.yml`) builda
e publica `ghcr.io/<owner>/editoria-langgraph` em push na `main`.

## Arquitetura (o que não é óbvio lendo um arquivo só)

**1 grafo LangGraph, 3 agentes, fases disparadas por endpoints REST.** O grafo
(`app/graphs/content_graph.py`) é *stateless entre chamadas*: cada endpoint carrega o estado do
Redis (`load_content_state`), seta `state["phase"]` (`draft`/`revise`/`image`/`finalize`),
invoca o grafo — que roteia pela fase em `route_entry` (`app/nodes/content_nodes.py`) — e salva
o resultado de volta (TTL 48h). O human-in-the-loop acontece *entre* invocações, não dentro do
grafo (sem interrupts do LangGraph).

**Fluxo de status:** `drafting → awaiting_text_approval → (approve-text) →
awaiting_image_approval (só se image_mode=generate) → (approve-image) → ready_to_publish`.
Endpoints em `app/routes/content.py`; erros de negócio retornam HTTP 200 com `status:"error"`
(nunca 4xx/5xx — os consumidores dependem disso).

**Prompts em 3 camadas, montados em runtime** (`build_system_prompt`): `master` (regras do
motor, por agente) + `persona` (por `segment`; fallback `generico`) + `brand_voice` (vem no
request). Master e persona vivem na tabela Supabase `content_prompts` (acesso só via service
role; RLS sem policies), lidos por `fetch_prompt` com cache em memória de 5 min. A view
`content_prompts_latest` resolve a versão ativa mais recente. Migration + seeds em
`supabase/migrations/`.

**Todo LLM passa pelo OpenRouter com uma única chave** (`OPENROUTER_API_KEY`):
- Texto e visão (modo `describe`): `app/llm_config.py`, default `anthropic/claude-sonnet-4.6`.
- Imagem (decisão 07/07/2026): `app/providers/image_providers.py` chama a Unified Image API
  (`POST /api/v1/images`). `gpt_image` → `openai/gpt-image-1`, `nano_banana` →
  `google/gemini-2.5-flash-image`. Só o nano_banana honra `aspect_ratio` (gpt-image-1 não expõe
  controle de dimensão via OpenRouter; enviar param não suportado dá 400, por isso o campo é
  condicional). Imagens geradas sobem para o bucket público `content-images` do Supabase Storage.

**Specs por rede** (limites, tom, hashtags, aspect ratio default) em `app/constants.py`
(`NETWORK_SPECS`), injetadas no prompt do `social_agent` como `<rede_alvo>` — a rede-alvo é
parâmetro, nunca agente separado.

## Deploy

Stack Swarm via Portainer com `docker-stack.yml`. Variáveis: `EDITORIA_IMAGE`,
`OPENROUTER_API_KEY`, `IMAGE_PROVIDER`, `REDIS_URL`, `SUPABASE_URL`,
`SUPABASE_SERVICE_ROLE_KEY`. Antes do primeiro deploy, aplicar a migration
`supabase/migrations/20260707120000_content_prompts.sql` no projeto Supabase do produto
(cria tabela, view, bucket e seeds dos prompts).

## Backlog aprovado (não implementar sem pedir)

Webhook para o n8n no `ready_to_publish` (hoje: polling) · camada `brand` persistida ·
fan-out multi-rede em uma chamada · autenticação por API key nos endpoints.
