<div align="center">

# ✍️ EditorIA

**A editoria do seu negócio, tocada por IA.**

Blog e redes sociais com qualidade editorial — e aprovação humana em cada etapa.

[![CI](https://github.com/brunopelatieri/editoria/actions/workflows/docker-image.yml/badge.svg)](https://github.com/brunopelatieri/editoria/actions/workflows/docker-image.yml)
![Python](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?logo=langchain&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-DC382D?logo=redis&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-3FCF8E?logo=supabase&logoColor=white)
![Docker Swarm](https://img.shields.io/badge/Docker_Swarm-2496ED?logo=docker&logoColor=white)

</div>

---

## 💡 O problema

Pequenos negócios sabem que precisam publicar conteúdo — mas não têm redator, social media
nem tempo. As ferramentas de IA genéricas geram texto raso, fora do tom da marca e sem
controle de qualidade: ninguém quer um post errado publicado em nome da empresa.

**EditorIA** é o motor de conteúdo que resolve isso: gera artigos de blog e posts por rede
social com regras editoriais de redação profissional, na voz de cada marca — e **nada é
publicado sem um humano aprovar**.

## ⚙️ Como funciona

Um único grafo [LangGraph](https://langchain-ai.github.io/langgraph/) orquestra 3 agentes,
com o humano no circuito entre cada fase (estado da sessão em Redis, TTL 48h):

```mermaid
flowchart LR
    A[📝 brief] --> B[texto gerado]
    B -->|revise ↺| B
    B -->|aprovar texto| C{gerar imagem?}
    C -->|sim| D[🎨 imagem gerada]
    D -->|revise ↺| D
    D -->|aprovar imagem| E[✅ ready_to_publish]
    C -->|não| E
    E --> F[bizu-hub publica no blog]
    E --> G[n8n publica nas redes]
```

| Agente | O que faz |
|---|---|
| `blog_agent` | Artigo Markdown de 1.000–1.500 palavras com regras editoriais rígidas: H2 a cada 150–300 palavras, pirâmide invertida, parágrafos curtos, escaneabilidade para leitor CEO/dev/recrutador |
| `social_agent` | Copy sob medida por rede — Facebook, Instagram, X, LinkedIn e TikTok. A rede é **parâmetro**, não código duplicado: limites, tom e hashtags de cada uma são injetados no prompt |
| `image_agent` | Gera imagem do post (via OpenRouter → `gpt-image-1` ou `gemini-2.5-flash-image`), descreve imagem enviada pelo cliente ou apenas anexa uma URL |

## 🧠 Decisões de engenharia

- **Human-in-the-loop sem framework mágico** — o grafo é stateless entre chamadas: cada
  endpoint REST carrega o estado do Redis, roteia pela fase e persiste de volta. Aprovação
  humana acontece *entre* invocações, o que torna o fluxo auditável e retomável por qualquer
  cliente HTTP.
- **Prompts como dados, versionados** — 3 camadas em XML (`master` do motor + `persona` do
  segmento + `brand_voice` do cliente) armazenadas no Supabase com versionamento
  *append-only*: prompt nunca é sobrescrito, sempre é uma versão nova. Rollback é um UPDATE
  de flag.
- **Um provedor, uma chave** — todo LLM (texto, visão e imagem) passa pelo
  [OpenRouter](https://openrouter.ai), incluindo a geração de imagem via Unified Image API.
  Trocar de modelo é config, não deploy.
- **Contrato REST à prova de consumidor** — erros de negócio retornam `200` com
  `status:"error"` e mensagem segura; detalhe técnico só nos logs. Consumidores nunca quebram
  por exceção vazada.
- **Escopo fechado por design** — 5 redes, 2 providers de imagem, 1 grafo. Feature nova é
  decisão de produto, não pull request espontâneo.

## 🧬 Sistema de prompts

Os prompts são **dados, não código**: vivem na tabela `content_prompts` do Supabase
(acesso exclusivo via service role — RLS habilitado sem policies), escritos em **XML** e
compostos em runtime em 3 camadas:

```
┌─────────────────────────────────────────────┐
│ 1. master     — regras do motor (por agente)│  imutável, igual p/ todos os clientes
├─────────────────────────────────────────────┤
│ 2. persona    — tom do segmento comercial   │  restaurante | hotel | agencia | generico
├─────────────────────────────────────────────┤
│ 3. brand_voice — voz do cliente             │  chega no request, em runtime
└─────────────────────────────────────────────┘
        ↓ build_system_prompt() concatena e injeta <idioma_saida>
```

### Camada 1 — masters (um por agente)

| Prompt | Regras que impõe |
|---|---|
| `blog_master` | Artigo de 1.000–1.500 palavras (sweet spot para leitura de 5–8 min); um H2 a cada 150–300 palavras — quem lê só os títulos entende o argumento; parágrafos de 2–4 linhas, uma ideia por parágrafo; **pirâmide invertida** (conclusão e número principal no início); intro e conclusão autossuficientes; ajuste por público (CEO/investidor quer número cedo; dev aceita texto longo se houver código ou tabela; recrutador lê só intro + conclusão); saída em Markdown puro, sem preâmbulo |
| `social_master` | Respeito **rigoroso** ao `char_limit` da rede (280 duro no X); `char_ideal` como alvo, não o teto; hashtags na quantidade da spec, minúsculas, sem spam; tom da rede combinado com persona e brand_voice; gancho na primeira linha; 1 CTA único; para TikTok, roteiro (gancho 3s → desenvolvimento → CTA) além da legenda |
| `image_master` | Transforma o texto aprovado em **um** prompt de imagem em inglês: assunto, composição, iluminação, paleta e estilo; coerente com a mensagem central (não literal); **proibido** texto, letras, logos e marcas d'água; sem rostos identificáveis nem marcas registradas; composição respeitando o `aspect_ratio`; estética brand-safe |

### Camada 2 — personas (uma por segmento)

| Segmento | Tom | Evita |
|---|---|---|
| `restaurante` | Acolhedor e sensorial — comida como experiência (aroma, textura, ponto, sazonalidade) | "Melhor da cidade", preço como argumento principal |
| `hotel` | Aspiracional — vende a estadia, não o quarto (vista, café da manhã, pôr do sol, spa) | Lista fria de amenidades, tom de OTA/agregador |
| `agencia` | Autoridade com prova — cases com números, antes/depois, processo | Buzzwords sem substância, autopromoção sem prova |
| `generico` | Profissional, claro, segue só o brief — **fallback** para segmento sem persona | Clichês de marketing, promessas absolutas |

### Camada 3 — brand_voice

String livre por cliente, enviada no campo `brand_voice` de cada request e envolvida em
`<brand_voice>` na composição. Não é persistida (a camada `brand` na tabela está no roadmap).

### Versionamento e operação

- **Append-only**: evoluir um prompt é `INSERT` com `version + 1` — o `raw_xml` antigo
  nunca é alterado. A view `content_prompts_latest` resolve a versão ativa mais recente;
  rollback é desativar a versão nova.
- **Cache**: o serviço lê os prompts com cache em memória de 5 min (`fetch_prompt`) —
  mudança na tabela entra em produção em até 5 min, sem deploy.
- **Seeds**: os 7 prompts (3 masters + 4 personas) nascem com a migration
  [`supabase/migrations/20260707120000_content_prompts.sql`](supabase/migrations/20260707120000_content_prompts.sql).

```sql
-- exemplo: nova versão do blog_master (nunca UPDATE no raw_xml antigo)
insert into content_prompts (scope, prompt_key, segment, raw_xml, version, notes)
values ('master', 'blog_master', null, $XML$ <prompt ...> $XML$, 2, 'ajuste na regra X');
```

## 🌐 Ecossistema

O EditorIA é o motor; publicação e telas vivem em serviços dedicados:

```mermaid
flowchart TD
    H[bizu-hub · React Router 7] -->|REST| E[EditorIA · FastAPI + LangGraph]
    E --> R[(Redis · sessões)]
    E --> S[(Supabase · prompts + imagens)]
    E -->|LLM + imagens| O[OpenRouter]
    H -->|publica blog| P[(Postgres)]
    N[n8n] -->|pickup ready_to_publish| E
    N -->|publica| M[Meta · LinkedIn · X · TikTok]
```

O contrato completo de integração (endpoints, payloads, máquina de estados) está em
[`docs/INTEGRATION.md`](docs/INTEGRATION.md).

## 🛠️ Stack

| Camada | Tecnologia |
|---|---|
| API | FastAPI + Uvicorn |
| Orquestração de agentes | LangGraph |
| LLM (texto, visão e imagem) | OpenRouter — default `anthropic/claude-sonnet-4.6`; imagens via Unified Image API |
| Estado de sessão | Redis (TTL 48h) |
| Prompts + Storage | Supabase (Postgres com RLS + Storage) |
| Deploy | Docker Swarm + Traefik + Portainer, imagem via GitHub Actions → GHCR |

## 🚀 Rodar local

```bash
pip install -r requirements-local.txt
cp .env.local.example .env.local   # preencher OPENROUTER_API_KEY, SUPABASE_*, REDIS_URL
uvicorn local_content_api:app --port 8110 --reload

curl http://localhost:8110/content/health
```

Ou com Docker: `docker compose up --build`.

<details>
<summary><b>Exemplo: gerar um post de Instagram com imagem</b></summary>

```bash
# 1. iniciar sessão → volta thread_id + draft
curl -X POST localhost:8110/content/start -H 'Content-Type: application/json' -d '{
  "brief": "Post sobre o novo menu degustação de primavera",
  "segment": "restaurante",
  "target": "instagram",
  "brand_voice": "Tom acolhedor, foco em ingredientes locais",
  "image_mode": "generate"
}'

# 2. aprovar o texto → gera a imagem
curl -X POST localhost:8110/content/approve-text -d '{"thread_id": "<id>"}'

# 3. aprovar a imagem → payload final pronto para publicar
curl -X POST localhost:8110/content/approve-image -d '{"thread_id": "<id>"}'
```

</details>

## 📦 Deploy

Produção em `https://editoria.brunogoulart.com.br` (Docker Swarm, rede `bru`, porta interna
8110; Traefik emite o certificado). Stack no Portainer com [`docker-stack.yml`](docker-stack.yml);
imagem publicada no GHCR pelo CI a cada push na `main`.

**Runbook completo** (DNS → migration Supabase → registry → stack → verificação →
atualização/rollback → troubleshooting): [`docs/DEPLOY.md`](docs/DEPLOY.md).

## 🗺️ Roadmap

- [ ] Webhook de callback para o n8n no `ready_to_publish` (hoje: polling)
- [ ] Camada `brand` persistida (hoje `brand_voice` vem por request)
- [ ] Fan-out: um brief → múltiplas redes em uma chamada
- [ ] Autenticação por API key nos endpoints

## 👤 Autor

**Bruno Goulart** — construindo agentes de IA que tocam a operação de pequenos negócios.

[![Bio](https://img.shields.io/badge/🌐_Bio-bio.brunogoulart.com.br-0D9488)](https://bio.brunogoulart.com.br/)
[![GitHub](https://img.shields.io/badge/GitHub-brunopelatieri-181717?logo=github)](https://github.com/brunopelatieri)
[![Email](https://img.shields.io/badge/Email-brunopelatieri%40gmail.com-EA4335?logo=gmail&logoColor=white)](mailto:brunopelatieri@gmail.com)
