# MIGRATION PROMPT — extrair `langgraph-content-agents` para o repositório `editoria`

> **Como usar:** crie o repositório novo **`editoria`**, copie a pasta
> `langgraph-content-agents/` do Diretoria-APP para a raiz dele, abra o Claude Code no repositório
> novo e cole o prompt abaixo (da linha "---PROMPT---" em diante) como primeira mensagem.

---PROMPT---

## Contexto

Você está no repositório **editoria** — produto **EditorIA** ("a editoria do seu negócio, tocada
por IA"; mesmo DNA de marca do DiretorIA): um serviço LangGraph/FastAPI de geração de conteúdo
para blog e redes sociais, recém-extraído do repositório Diretoria-APP (pasta
`langgraph-content-agents`). O código na raiz deste repo é um scaffold funcional completo e é a
fonte de verdade da arquitetura. Ele foi modelado a partir de um serviço irmão que roda
perfeitamente em produção (`dlang.bru.ia.br`, Docker Swarm + Portainer + Traefik, rede `bru`).

**Este serviço vai rodar no mesmo Swarm em `https://editoria.brunogoulart.com.br/` (porta
interna 8110).** DNS: A record `editoria.brunogoulart.com.br` → IP da VPS (Traefik/Let's
Encrypt cuidam do certificado).

## Decisões de arquitetura já tomadas (NÃO reabrir sem necessidade)

1. **3 agentes, 1 grafo LangGraph** (`app/graphs/content_graph.py`):
   - `blog_agent` — artigo Markdown 1.000–1.500 palavras; regras editoriais rígidas no prompt
     master (H2 a cada 150–300 palavras, parágrafos 2–4 linhas, pirâmide invertida,
     intro/conclusão autossuficientes, ajuste por público CEO/dev/recrutador).
   - `social_agent` — **rede-alvo é parâmetro de entrada**, nunca agentes separados por rede.
     Redes suportadas (fechado): facebook, instagram, x, linkedin, tiktok. Specs (char limit,
     tom, hashtags, aspect ratio) em `app/constants.py`, injetadas no prompt como `<rede_alvo>`.
   - `image_agent` — 3 modos: `generate` (constrói prompt em inglês → gera imagem → sobe para
     Supabase Storage bucket `content-images`), `describe` (LLM multimodal lê a imagem da URL e
     enriquece o brief), `attach` (só vincula a URL ao payload final).
2. **Providers de imagem (fechado):** `gpt_image` (`openai/gpt-image-1`) e `nano_banana`
   (`google/gemini-2.5-flash-image`), **ambos obrigatoriamente via OpenRouter Unified Image
   API** (`POST /api/v1/images`, mesma `OPENROUTER_API_KEY` do texto — decisão 07/07/2026;
   `OPENAI_API_KEY` e `GEMINI_API_KEY` foram eliminadas). **Midjourney foi descartado** — não
   tem API oficial. Switch via env `IMAGE_PROVIDER` ou campo `image_provider` do request.
   Limitação: `gpt-image-1` não expõe controle de dimensão via OpenRouter (gera no tamanho
   default); `nano_banana` honra o `aspect_ratio`.
3. **Human-in-the-loop por fases via REST** (estado da sessão em Redis, TTL 48h):
   `start → awaiting_text_approval → approve-text → awaiting_image_approval → approve-image →
   ready_to_publish`, com `revise` e `revise-image` para regenerar com feedback.
4. **Prompts em XML, 3 camadas, armazenados no Supabase** (tabela `content_prompts`, migration em
   `supabase/migrations/20260707120000_content_prompts.sql`):
   - `master` — regras do motor, imutáveis (blog_master, social_master, image_master)
   - `persona` — por segmento comercial (restaurante, hotel, agencia; `generico` é fallback)
   - `brand_voice` — string por cliente, chega no request em runtime
   O serviço lê via service role com cache de 5 min (`fetch_prompt` em
   `app/nodes/content_nodes.py`). RLS habilitado sem policies = acesso só via service role.
5. **LLM de texto via OpenRouter** (`app/llm_config.py`), modelo default
   `anthropic/claude-sonnet-4.6`.
6. **Divisão de responsabilidades no ecossistema:**
   - **Telas de aprovação: app React (bizu-hub)** — React Router v7 Framework Mode (`ssr: true`),
     Hono API em `src/api/app.ts` montado por `src/server.ts`, Drizzle/Postgres, Supabase apenas
     auxiliar (Auth, Storage, Functions, Realtime), dashboard client-only. O bizu-hub consome
     este serviço **via HTTP** (`https://editoria.brunogoulart.com.br/content/...`) — os dois ficam em
     repositórios independentes.
   - **Publicação no blog: bizu-hub** grava direto no Postgres via Drizzle (o blog vive lá).
   - **Publicação nas redes sociais: n8n** — recebe o payload `ready_to_publish` e publica via
     APIs Meta/LinkedIn/X/TikTok (credenciais, retry e agendamento são o forte do n8n).

## Tarefas para inicializar este repositório

1. `git init` + primeiro commit do scaffold. Remover qualquer `__pycache__/` remanescente e criar
   `.gitignore` (Python + `.env*` exceto `.env.local.example`).
2. Validar que o serviço sobe local: `pip install -r requirements-local.txt`,
   copiar `.env.local.example` → `.env.local`, preencher chaves, rodar
   `uvicorn local_content_api:app --port 8110` e testar `GET /content/health`.
3. Aplicar a migration `supabase/migrations/20260707120000_content_prompts.sql` no projeto
   Supabase escolhido para este produto (perguntar ao usuário qual projeto; NÃO aplicar no
   Supabase do DiretorIA sem confirmação).
4. Criar CI GitHub Actions: build da imagem e push para GHCR
   (`ghcr.io/<owner>/editoria-langgraph`), espelhando o padrão do serviço irmão.
5. Deploy: build/push da imagem, stack no Portainer com `docker-stack.yml`
   (host `editoria.brunogoulart.com.br`, rede externa `bru`, porta 8110). Variáveis obrigatórias:
   `EDITORIA_IMAGE`, `OPENROUTER_API_KEY`, `IMAGE_PROVIDER`, `REDIS_URL`, `SUPABASE_URL`,
   `SUPABASE_SERVICE_ROLE_KEY`.
6. Testar o fluxo completo via curl/HTTPie: start (blog e social), revise, approve-text com
   `image_mode=generate` nos dois providers, revise-image, approve-image, result.
7. Criar documentação de contrato de integração (`docs/INTEGRATION.md`) para o bizu-hub e o n8n:
   endpoints, payloads de request/response (espelhar `app/state/content_state.py`), estados
   possíveis e exemplos. O time do bizu-hub vai usar isso para construir as telas de aprovação.

## Contrato de integração (resumo para o INTEGRATION.md)

| Endpoint | Body | Retorna |
|---|---|---|
| `POST /content/start` | `brief, segment, target, language, brand_voice, image_mode, image_provider?, image_url?, aspect_ratio?` | `thread_id, status, draft, image_context` |
| `POST /content/revise` | `thread_id, feedback` | novo `draft` |
| `POST /content/approve-text` | `thread_id` | se `generate`: `image_prompt, image_url`; senão payload final |
| `POST /content/revise-image` | `thread_id, feedback` | novo `image_prompt, image_url` |
| `POST /content/approve-image` | `thread_id` | payload final `ready_to_publish` |
| `GET /content/result/{thread_id}` | — | `status` + payload final |

Payload final: `{thread_id, target, segment, language, content, image_url, image_mode, aspect_ratio}`.

## Regras de trabalho

- Interação com o dono do produto sempre em **PT-BR** (datas dd/mm/aaaa, timezone
  America/Sao_Paulo); ISO só para tools/DB.
- Prompts de agentes sempre em **XML** e sempre versionados na tabela `content_prompts`
  (INSERT com `version+1`, nunca UPDATE do raw_xml antigo).
- Escopo fechado: só blog + as 5 redes listadas; só os 2 providers de imagem. Não adicionar
  redes/providers sem decisão explícita do dono.
- Antes de mudanças estruturais, propor plano e aguardar aprovação.
- Se este repo adotar arquivos de contexto vivo (ex.: `AI_CONTEXT.md`), atualizá-los a cada
  mudança de arquitetura/rotas/deploy — mesma disciplina do bizu-hub.

## Evolução prevista (backlog inicial, não implementar sem pedir)

- Callback/webhook para o n8n no `ready_to_publish` (hoje é polling em `/content/result`).
- Camada `brand` persistida na tabela (hoje `brand_voice` vem no request).
- Fan-out: um brief → múltiplas redes em uma chamada (hoje: 1 chamada por rede, orquestrada
  pelo chamador).
- Autenticação por API key nos endpoints (hoje protegido apenas por rede/obscuridade — tratar
  antes de expor publicamente).
