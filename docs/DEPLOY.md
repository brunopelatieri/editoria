# EditorIA — Runbook de Deploy (Docker Swarm / Portainer)

Passo a passo completo para colocar o serviço em produção em
`https://editoria.brunogoulart.com.br`. Assume a infraestrutura já existente na VPS:
Docker Swarm ativo, Traefik (entrypoint `websecure`, certresolver `le`), rede overlay
externa `bru` e Portainer.

## 0. Pré-requisitos (fora deste repo)

| Item | Detalhe |
|---|---|
| DNS | A record `editoria.brunogoulart.com.br` → IP da VPS. O Traefik emite o certificado Let's Encrypt automaticamente no primeiro acesso — sem DNS resolvendo, o cert não sai |
| Redis | Acessível de dentro da rede `bru` (ex.: serviço `redis` do Swarm → `redis://redis:6379/0`). O serviço não sobe funcional sem ele |
| Projeto Supabase | Definido e com a migration aplicada (passo 1) |

## 1. Supabase (uma vez, antes do primeiro deploy)

Aplicar `supabase/migrations/20260707120000_content_prompts.sql` no projeto do produto
(SQL Editor do dashboard ou `supabase db push`). A migration cria:

- tabela `content_prompts` (RLS habilitado, sem policies → acesso só via service role);
- view `content_prompts_latest` (resolve a versão ativa mais recente);
- bucket público `content-images` no Storage;
- seeds dos prompts master (`blog_master`, `social_master`, `image_master`) e personas.

Verificação: `select prompt_key, segment, version from content_prompts_latest;` deve
retornar os masters + personas. Anotar `SUPABASE_URL` e `SUPABASE_SERVICE_ROLE_KEY`
(Settings → API).

## 2. Imagem no GHCR

O push na `main` dispara o CI (`.github/workflows/docker-image.yml`), que publica
`ghcr.io/brunopelatieri/editoria-langgraph:latest` (e `sha-<commit>` para rollback).

Build manual, se precisar:

```bash
docker build -t ghcr.io/brunopelatieri/editoria-langgraph:latest .
echo $GHCR_PAT | docker login ghcr.io -u brunopelatieri --password-stdin
docker push ghcr.io/brunopelatieri/editoria-langgraph:latest
```

**Se o package for privado** (default no primeiro push): em Portainer → *Registries* →
*Add registry* → Custom → `ghcr.io`, usuário `brunopelatieri`, senha = Personal Access
Token (classic) com escopo `read:packages`. Alternativa: tornar o package público em
GitHub → Packages → editoria-langgraph → Package settings → Change visibility.

## 3. Stack no Portainer

*Stacks* → *Add stack* → nome `editoria` → colar o conteúdo de `docker-stack.yml` →
preencher as *Environment variables*:

| Variável | Valor | Origem |
|---|---|---|
| `EDITORIA_IMAGE` | `ghcr.io/brunopelatieri/editoria-langgraph:latest` | passo 2 |
| `OPENROUTER_API_KEY` | `sk-or-...` | openrouter.ai → Keys (paga texto **e** imagem) |
| `IMAGE_PROVIDER` | `nano_banana` (ou `gpt_image`) | default de provider de imagem |
| `REDIS_URL` | `redis://redis:6379/0` | hostname do serviço Redis na rede `bru` |
| `SUPABASE_URL` | `https://<ref>.supabase.co` | Supabase → Settings → API |
| `SUPABASE_SERVICE_ROLE_KEY` | `eyJ...` | Supabase → Settings → API (service_role, **não** anon) |
| `LANGSMITH_API_KEY` / `LANGSMITH_TRACING` | opcional | observabilidade |

*Deploy the stack*. O Traefik detecta os labels e passa a rotear o host — não há
publicação de porta no host (a 8110 é só interna à rede `bru`).

## 4. Verificação

```bash
curl https://editoria.brunogoulart.com.br/content/health
# esperado: {"ok":true,"problems":[]}

# smoke test do fluxo (sem imagem):
curl -X POST https://editoria.brunogoulart.com.br/content/start \
  -H 'Content-Type: application/json' \
  -d '{"brief":"teste de deploy","target":"x","image_mode":"none"}'
```

> **Importante:** o `HEALTHCHECK` do Dockerfile exige `"ok":true` do `/content/health`.
> Se Redis ou Supabase estiverem inacessíveis/mal configurados, o container fica
> *unhealthy* e o Swarm reinicia em loop (`restart_policy: on-failure`) — o sintoma é
> 502 no Traefik e réplica 0/1. Diagnóstico: logs do serviço no Portainer ou
> `docker service logs editoria_editoria-langgraph`.

## 5. Atualizar em produção

Push na `main` → CI publica nova `:latest` → no Portainer: *Stacks* → `editoria` →
*Update the stack* com **Re-pull image and redeploy** marcado. Via CLI:

```bash
docker service update --with-registry-auth \
  --image ghcr.io/brunopelatieri/editoria-langgraph:latest editoria_editoria-langgraph
```

Rollback: apontar `EDITORIA_IMAGE` para a tag `sha-<commit>` anterior e redeploy.

## 6. Troubleshooting rápido

| Sintoma | Causa provável |
|---|---|
| Cert não emite / erro TLS | DNS não propagou, ou rate limit do Let's Encrypt (aguardar) |
| 502 Bad Gateway | Réplica unhealthy (ver box do passo 4) ou serviço fora da rede `bru` |
| `health.problems: ["redis: ..."]` | `REDIS_URL` errado ou Redis fora da rede `bru` |
| `health.problems: ["supabase: ..."]` | URL/key errados, ou migration não aplicada (tabela inexistente) |
| Imagem não baixa no deploy | Package privado sem registry configurado no Portainer (passo 2) |
| `/content/start` retorna `status:"error"` | Ver logs — em geral `OPENROUTER_API_KEY` inválida ou prompt master ausente (seeds não rodaram) |
