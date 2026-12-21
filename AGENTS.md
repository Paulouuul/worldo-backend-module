# Worldo — Backend Python (FastAPI)

Módulo de backend da rede social Worldo. O app Next.js (`worldo-social-network`, que tem o próprio
`AGENTS.md`) chama esta API para: carrinho de compras (Redis), criação de molduras cosméticas
(cobrança em moedas + upload ao Cloudflare R2), edição de perfil (avatar/capa no R2) e criação e
exclusão de posts e comentários (mídias compactadas e enviadas ao R2).

Idioma do projeto: **português** (comentários, docstrings, mensagens de erro e commits).

## Ambiente

- Python **3.15** (`.python-version`). Ambiente virtual em `venv/`:
  `uv venv --python 3.15 venv && uv pip install --python venv/bin/python -r requirements.txt`.
- Executar: `venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload`.
- Configuração lida do `.env` com prefixo `WORLDO_` (`app/core/config.py`). Redis via
  `docker compose up -d`; PostgreSQL é o mesmo banco do Next.js.
- Todas as dependências têm versão fixa no `requirements.txt`. Versões mantidas abaixo da mais nova
  têm um comentário explicando qual dependência impede a atualização (ex.: `bcrypt` pelo `passlib`,
  `python-dateutil` pelo `botocore`).
- Vídeos são compactados com o `ffmpeg` que vem no pacote `imageio-ffmpeg`
  (`imageio_ffmpeg.get_ffmpeg_exe()`); não é preciso instalar o ffmpeg no sistema.
- Estrutura das pastas no R2: `cloud_flare_bucket_structure.txt` no repositório do Next.js. Ao
  criar uma pasta nova, atualize esse arquivo.

## Verificação antes de concluir

```bash
venv/bin/python -m compileall -q app            # sintaxe
venv/bin/python -W error -c "import app.main"   # importa tudo sem avisos de depreciação
```

- Teste as rotas alteradas com a API rodando (o JWT de teste pode ser gerado com `python-jose` e o
  `WORLDO_JWT_SECRET`). Prefira entradas que sejam recusadas antes de gravar no banco/R2.
- `test_cart_repository.py` e `test_redis.py` são scripts manuais (`python <arquivo>`).
- Scripts avulsos rodam com `PYTHONPATH=. venv/bin/python <arquivo>` (senão o módulo `app` não é
  encontrado).
- Teste em uma instância nova (`venv/bin/uvicorn app.main:app --port 8001`): o servidor já em
  execução pode estar com código ou `.env` antigos. Testes por HTTP não deixam dados: apague o
  que criou (banco e R2) e confira as contagens no fim.
- Rotas de criação respondem 201; o caso de uso devolve o status real e o roteador o repassa.

## Estrutura

```
app/
  main.py                 Cria o FastAPI (lifespan com pool do PostgreSQL, CORS, routers, /health)
  api/router.py           Router raiz: rotas protegidas por JWT sob WORLDO_API_PREFIX
  api/routes/<domínio>/   Um router.py por domínio e uma pasta <ação>_use_case/use_case.py por ação
  auth/                   Validação do JWT emitido pelo Next.js (dependencies) e UserInfo (schemas)
  core/                   config, database (asyncpg), redis_client, r2 (boto3), constants
  entities/               Entidades Pydantic sobre interfaces/entity_interface.py (carrinho e as
                          tabelas do Prisma: post, comment, post_media, users, molduras, anúncios)
  interfaces/             EntityInterface/PrismaEntityInterface (ids cuid) e RepositoryInterface
  repositories/           Persistência: carrinho no Redis e um repositório por tabela do PostgreSQL
  services/               Regras reutilizáveis (carrinho, posts)
  utils/                  response (respostas padronizadas), image_utils (conversão para WebP),
                          video_utils (MP4 via ffmpeg), media_processing (mídias de posts e
                          comentários: validação, compactação e envio ao R2)
```

Pastas e arquivos em `snake_case`; classes em `PascalCase`.

## Como implementar uma rota

1. **Router** (`api/routes/<domínio>/router.py`): declara a rota, recebe o usuário com
   `Depends(get_current_user)`, monta a requisição e chama o caso de uso. Converte o resultado com
   `success_response(...)` ou `error_response(mensagem, status)` (`app/utils/response.py`).
2. **Caso de uso** (`<ação>_use_case/use_case.py`): uma classe `<Ação>Request` com os parâmetros e
   uma classe `<Ação>UseCase` com `async def execute(...) -> tuple[dict, int]` que retorna
   `(resposta, status HTTP)`. Erros de validação → 400; erros inesperados são registrados no log e
   retornam 500 sem detalhes internos.
3. **Entidade e repositório**: o caso de uso não escreve SQL. Cria a entidade (`PostEntity(...)`,
   que gera id cuid e datas) e chama o repositório da tabela (`insert`, `insert_many`,
   `find_by_id`, `update`, `soft_delete` e consultas próprias como `adjust_comments_count`).
   Campos das entidades são `snake_case` e viram colunas camelCase do Prisma; as linhas lidas
   voltam como dict com os nomes das colunas. Regras compartilhadas ficam em `services/`; o
   acesso a Redis, em `repositories/`.
4. Operações que gravam em mais de uma tabela usam `async with db.transaction() as conn` e passam
   `conn` a cada repositório (sem `conn`, cada chamada usa uma conexão própria e não participa da
   transação). Uploads ao R2 feitos antes de uma falha devem ser removidos (padrão `_rollback` nos
   casos de uso).
5. Registre o router do domínio em `app/api/router.py` (ou no router do domínio pai).

## Constantes

- Valores compartilhados entre módulos ficam em `app/core/constants.py` (`MB`, tipos de imagem
  aceitos, `WEBP_MIME_TYPE`). Valores de um único caso de uso são constantes da classe
  (ex.: `MAX_FRAME_SIZE`, `IMAGE_SIZE`, `WEBP_QUALITY`). Não repita números nem listas.
- Limites também validados no frontend (tamanho de upload, nome, username, bio…) existem no Next.js
  em `constants/uploads.ts` e `constants/validation.ts`; ao mudar aqui, mude lá.
- Limites do carrinho: `RedisCartService.MAX_ITEMS_PER_CART` e `MAX_QUANTITY_PER_ITEM`.
- Posts e comentários: texto, quantidade e tamanho de mídias e duração de vídeo em
  `app/core/constants.py` (equivalentes em `constants/posts.ts` e `constants/uploads.ts` do
  Next.js).

## Pydantic

- Pydantic 2: configure modelos com `model_config = ConfigDict(...)` (não use `class Config` nem
  `json_encoders`, que estão depreciados). Para aceitar nome do campo e alias use
  `validate_by_name=True, validate_by_alias=True`.

## Autenticação

- O Next.js assina o JWT com `WORLDO_JWT_SECRET`; `get_current_user` exige as claims `sub`/`id` e
  `email`. Nome e username caem no prefixo do email quando ausentes. O token não traz dados de
  perfil: busque no banco o que precisar.

## Comentários

- Primeira linha de todo arquivo: `# caminho/do/arquivo.py`, seguida de `# descrição` (rotas e casos
  de uso: incluir método e caminho, ex.: `DELETE /cosmetics/marketplace/cart/remove/{item_id}`).
- Toda função, método e classe tem docstring `"""..."""` em português descrevendo o que faz
  **hoje**. Docstrings de rota começam com método e caminho.
- Nada de comentários históricos ("antes fazia X", "CORRIGIDO", "← NOVO"), emojis, passos
  numerados (`# 1.`) ou separadores (`# ====`). Ao citar um limite, referencie a constante.
- Ao mudar código, atualize as docstrings e comentários afetados.

## Commits

- Mensagens em português, no formato `tipo(escopo): descrição` (`feat`, `fix`, `refactor`, `docs`…),
  um commit por funcionalidade ou correção.
- **Nunca** adicione `Co-Authored-By` nem outras linhas de co-autoria ou atribuição (como
  "Generated with Claude Code") em commits ou descrições de PR. A autoria é só do usuário.
- Antes de commitar, rode `git status` e `git diff --cached`. Adicione com caminhos explícitos
  (`git add -- <arquivos>`), nunca com `-A`/`.`, e não inclua `.env` nem arquivos de teste soltos.
- Reescrever histórico, `push --force-with-lease`, apagar posts/objetos do R2 e outras operações
  destrutivas só com pedido explícito. Antes de reescrever, crie uma branch de backup.

## Segredos e dados sensíveis

- Nunca exiba valores de `.env`, tokens ou senhas em saídas. Para conferir um `.env`, liste só os
  nomes das variáveis (`grep -o '^[A-Z_]*=' .env`). Se um segredo vazar, avise o usuário.
- Mudanças no `.env` só valem com o servidor reiniciado (o `--reload`/HMR não relê o arquivo).
- Ao testar, suba uma instância própria em outra porta e pare apenas os processos que você
  iniciou, por id. Não pare o servidor em execução do usuário.

## Caminhos no R2

- Ao mudar onde os arquivos ficam, migre os existentes: copie, confira tamanho e tipo, atualize
  as URLs no banco e só então apague os antigos. Reindexe o Elasticsearch (ele guarda URLs) e
  atualize `cloud_flare_bucket_structure.txt`.
- Documente formatos e unidades (ex.: segundos × milissegundos) depois de ler o código que os gera.
- Ao renomear ou mover algo, atualize todas as referências (inclusive tabelas do `AGENTS.md`) e
  remova o que ficou sem uso.
