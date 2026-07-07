# EditorIA — Contrato de Integração

Guia para os consumidores do serviço **editoria-langgraph**:

- **bizu-hub** (React Router v7 + Hono): telas de aprovação de texto e imagem.
- **n8n**: pickup do payload `ready_to_publish` e publicação nas redes (Meta/LinkedIn/X/TikTok).

**Base URL (produção):** `https://editoria.brunogoulart.com.br`
**Base URL (local):** `http://localhost:8110`

Todos os endpoints ficam sob o prefixo `/content`. Corpo e resposta em JSON (UTF-8).
O estado da sessão vive em Redis com **TTL de 48h** — depois disso o `thread_id` expira e
qualquer chamada retorna `status: "error"` com `error: "Sessão não encontrada ou expirada."`.

---

## Máquina de estados

```
POST /content/start
        │
        ▼
awaiting_text_approval ◄──── POST /content/revise (loop com feedback)
        │
        ▼ POST /content/approve-text
        │
        ├─ image_mode = generate ──► awaiting_image_approval ◄── POST /content/revise-image (loop)
        │                                    │
        │                                    ▼ POST /content/approve-image
        │                                    │
        └─ demais modes ────────────────────►┴──► ready_to_publish
                                                       │
                                                       ▼
                                        GET /content/result/{thread_id}
                                        (polling do bizu-hub / pickup do n8n)
```

Valores possíveis de `status`:

| Status | Significado |
|---|---|
| `drafting` | Geração em andamento (transitório) |
| `awaiting_text_approval` | Draft pronto; aguardando `approve-text` ou `revise` |
| `awaiting_image_approval` | Imagem gerada; aguardando `approve-image` ou `revise-image` |
| `ready_to_publish` | Payload final disponível em `/content/result/{thread_id}` |
| `error` | Falha — ver campo `error` da resposta |

---

## Domínios (valores fechados)

| Campo | Valores |
|---|---|
| `target` | `blog`, `facebook`, `instagram`, `x`, `linkedin`, `tiktok` |
| `image_mode` | `generate`, `describe`, `attach`, `none` |
| `image_provider` | `gpt_image` (openai/gpt-image-1), `nano_banana` (google/gemini-2.5-flash-image) — ambos gerados via OpenRouter Unified Image API |
| `segment` | `restaurante`, `hotel`, `agencia` — qualquer outro valor cai no fallback `generico` |
| `language` | BCP-47 livre; default `pt-BR` |

Aspect ratio default por rede (usado se `aspect_ratio` não vier no request):
blog/facebook/instagram `4:5` · x/linkedin `16:9` · tiktok `9:16`.

> **Limitação conhecida:** o `nano_banana` honra o `aspect_ratio`; o `gpt_image` não expõe
> controle de dimensão via OpenRouter e gera no tamanho default do modelo (o campo
> `aspect_ratio` continua indo no payload final para o consumidor tratar o crop, se preciso).

Modos de imagem:

- `generate` — o serviço constrói um prompt em inglês, gera a imagem no provider escolhido e
  sobe para o Supabase Storage (bucket `content-images`); a URL pública volta na resposta.
  Único modo que passa pela fase `awaiting_image_approval`.
- `describe` — o serviço lê a imagem de `image_url` com LLM multimodal e usa a descrição para
  enriquecer o texto; a URL informada vai direto ao payload final.
- `attach` — apenas vincula `image_url` ao payload final, sem análise.
- `none` — conteúdo sem imagem.

---

## Endpoints

### `GET /content/health`

Diagnóstico: ping no Redis + leitura mínima no Supabase.

```json
{ "ok": true, "problems": [] }
```

`problems` lista as dependências com falha (sem vazar segredos).

---

### `POST /content/start`

Inicia uma sessão e gera o primeiro draft. **1 chamada = 1 rede-alvo** (fan-out para várias
redes é orquestrado pelo chamador, uma chamada por rede).

Request:

```json
{
  "brief": "Post sobre o novo menu degustação de primavera",
  "segment": "restaurante",
  "target": "instagram",
  "language": "pt-BR",
  "brand_voice": "Tom acolhedor, foco em ingredientes locais, nunca usar gírias",
  "image_mode": "generate",
  "image_provider": "nano_banana",
  "image_url": null,
  "aspect_ratio": null
}
```

| Campo | Tipo | Obrigatório | Default |
|---|---|---|---|
| `brief` | string | sim | — |
| `target` | Target | sim | — |
| `segment` | string | não | `"generico"` |
| `language` | string | não | `"pt-BR"` |
| `brand_voice` | string | não | `""` |
| `image_mode` | ImageMode | não | `"none"` |
| `image_provider` | ImageProvider | não | env `IMAGE_PROVIDER` do serviço |
| `image_url` | string | se `describe`/`attach` | `null` |
| `aspect_ratio` | string | não | default da rede |

Response (`ContentDraftResponse`):

```json
{
  "thread_id": "3f2a9c…",
  "status": "awaiting_text_approval",
  "draft": "🌱 Primavera chegou no prato…",
  "image_context": "",
  "error": ""
}
```

`image_context` vem preenchido quando `image_mode=describe` (descrição gerada da imagem).
Guarde o `thread_id` — ele identifica a sessão em todas as chamadas seguintes.

---

### `POST /content/revise`

Regenera o texto com feedback humano. Pode ser chamado quantas vezes for preciso enquanto
`awaiting_text_approval`.

Request: `{ "thread_id": "…", "feedback": "Menos emojis e cite o horário de funcionamento" }`

Response: mesma forma do `/start` (`ContentDraftResponse`, novo `draft`).

---

### `POST /content/approve-text`

Aprova o texto. O formato da resposta **depende do `image_mode`** da sessão:

Request: `{ "thread_id": "…" }`

- Se `image_mode=generate` → gera a imagem e responde `ContentImageResponse`:

```json
{
  "thread_id": "3f2a9c…",
  "status": "awaiting_image_approval",
  "image_prompt": "Overhead shot of a spring tasting menu…",
  "image_url": "https://<supabase>/storage/v1/object/public/content-images/…png",
  "error": ""
}
```

- Senão (`describe`/`attach`/`none`) → finaliza direto e responde `ContentFinalResponse`
  (ver `approve-image` abaixo), com `status: "ready_to_publish"`.

---

### `POST /content/revise-image`

Regenera prompt + imagem com feedback. Só faz sentido em `awaiting_image_approval`.

Request: `{ "thread_id": "…", "feedback": "Quero luz natural e mesa de madeira" }`

Response: `ContentImageResponse` (novo `image_prompt` + `image_url`).

---

### `POST /content/approve-image`

Aprova a imagem e finaliza a sessão.

Request: `{ "thread_id": "…" }`

Response (`ContentFinalResponse`):

```json
{
  "thread_id": "3f2a9c…",
  "status": "ready_to_publish",
  "payload": {
    "thread_id": "3f2a9c…",
    "target": "instagram",
    "segment": "restaurante",
    "language": "pt-BR",
    "content": "🌱 Primavera chegou no prato…",
    "image_url": "https://<supabase>/storage/…png",
    "image_mode": "generate",
    "aspect_ratio": "4:5"
  },
  "error": ""
}
```

---

### `GET /content/result/{thread_id}`

Consulta o estado atual da sessão. É o endpoint de **polling** do bizu-hub e de **pickup** do
n8n (só considerar o `payload` quando `status = "ready_to_publish"`).

Response: `ContentFinalResponse` — `payload` vem `{}` enquanto a sessão não finalizou.

---

## Tratamento de erros

Os endpoints **não usam códigos HTTP de erro para falhas de negócio** — retornam `200` com
`status: "error"` e a mensagem em `error`:

```json
{ "thread_id": "…", "status": "error", "payload": {}, "error": "Sessão não encontrada ou expirada." }
```

Erros técnicos internos retornam a mensagem genérica
`"Houve um problema técnico. Tente novamente em instantes."` (detalhes só nos logs do serviço).
Erros de validação de schema (campo faltando, enum inválido) retornam `422` padrão FastAPI.

## Recomendações aos consumidores

- **bizu-hub**: tratar `revise`/`revise-image` como loops livres; desabilitar botões durante a
  chamada (geração de texto leva segundos; imagem pode levar dezenas de segundos). Sessões
  expiram em 48h — se `error` de sessão expirada, reiniciar o fluxo com novo `/start`.
- **n8n**: hoje o pickup é por polling em `/content/result/{thread_id}`; webhook de callback no
  `ready_to_publish` está no backlog. Publicação social usa `payload.content` + `payload.image_url`.
- Especificações por rede (limites de caracteres, tom, hashtags) vivem em `app/constants.py`
  (`NETWORK_SPECS`) e já são aplicadas na geração — o consumidor não precisa reimpor limites.
