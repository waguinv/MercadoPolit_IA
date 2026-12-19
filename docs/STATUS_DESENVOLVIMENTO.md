# Status de desenvolvimento

## Etapa 1 — Fundação: CONCLUÍDA PARCIALMENTE (backend verificado em SQLite)

### Verificado por execução (sandbox, Python 3.12, SQLite)
- `ruff check .` → sem erros.
- `pytest -q` → **23 passed** (login, tokens inválidos/expirados/forjados, usuário inativo,
  isolamento entre organizações, escopo por loja, permissões por papel, conflitos, auditoria
  append-only, remoção de segredos da auditoria, validação de configuração).
- Migração `0001`: `alembic upgrade head`, `downgrade base`, `upgrade head` e `alembic check` OK **em SQLite**.
- Smoke test real: migração + `scripts/create_admin.py` + uvicorn + login/me/criar loja via HTTP; sem token → 401.

### Escrito mas NÃO executado/verificado
- `docker-compose.yml` e `backend/Dockerfile` (sem Docker no sandbox).
- Migração e testes contra **PostgreSQL** (só no CI do GitHub Actions, que ainda não rodou).
- Workflow `.github/workflows/ci.yml` (nunca executado).
- Redis/Celery: ainda não usados.

### Decisões
- `User` tem `organization_id` + `role` + `store_id` opcional (restringe a uma loja). `Membership`/`Permission` separados ficam para quando um usuário precisar de várias lojas.
- Enum de papel gravado como VARCHAR (`native_enum=False`) para evitar migrações de tipo no Postgres.
- Recurso de outro tenant responde 404 (não 403) para não revelar existência.
- Auditoria append-only garantida no nível ORM (coberta por teste); trigger no banco fica para a Etapa 9.

### Pendências / riscos conhecidos
- Sem rate limiting/bloqueio de tentativas de login (Etapa 9). Sem refresh token/logout/revogação.
- Sem frontend (React/Vite/PWA), Redis/Celery ou Playwright.
- Sem endpoints para desativar usuário/loja nem trocar senha.
- Isolamento de tenant depende de filtros explícitos nos serviços; considerar RLS no PostgreSQL.
- Testes em SQLite podem divergir do PostgreSQL (concorrência, constraints).

## Etapa 2 — Cadastros e leitura do ERP via adaptador/mock: CONCLUÍDA (verificada em SQLite)

### Verificado por execução (sandbox, Python 3.12, SQLite)
- `ruff check .` sem erros; `pytest -q` → **52 passed** na época (hoje a suíte tem 93; ver Etapa 2b).
- Migração `0002`: upgrade, `alembic check`, downgrade para `0001` e novo upgrade OK **em SQLite**.
- Teste de mutação manual: removendo o filtro de organização em `/products` e removendo a validação
  dos dados do ERP, os testes falharam como esperado (código restaurado depois).
- Smoke HTTP real: sync do catálogo (3 unidades, 5 produtos), busca por nome e leitura de saldo (mock).

### O que foi entregue
- Modelos `UnitReference`, `ProductReference` (espelho do ERP; sem cadastro manual, evitando duplicidade) e `StockLocation`.
- Porta `ErpAdapter` **somente leitura** (`list_units`, `list_products`, `get_stock_balance`), `MockErpAdapter`, fábrica por `ERP_ADAPTER`. Teste de contrato reutilizável para o futuro adaptador SysOrdem; teste garante que a porta não tem métodos de escrita.
- `POST /api/v1/catalog/sync` (admin): valida dados do ERP antes de gravar, tudo-ou-nada, idempotente, desativa (nunca apaga) o que sumiu, auditado (sucesso e falha).
- `GET /units`, `GET /products` (busca, código de barras, paginação, `%`/`_` literais), `GET /products/{id}`.
- `GET /products/{id}/stock`: saldo lido do ERP, sem cache nem escrita; local exige `external_code`.
- Locais por loja: `GET/POST /stores/{id}/locations`, `PATCH /locations/{id}` (admin), respeitando tenant e restrição por loja.
- Erros do ERP mapeados: indisponível 503, timeout 504, demais 502 (inclusive quando levantados na fábrica).
- `ERP_ADAPTER=sysordem` responde 503 de propósito: **não há adaptador SysOrdem real**.

### Escrito mas NÃO verificado
- Tudo que depende de PostgreSQL, Docker e do CI (como na Etapa 1). Nenhuma chamada ao SysOrdem real foi feita ou simulada com base em contrato confirmado.

### Decisões e riscos
- O mock devolve o mesmo catálogo para todas as organizações; no SysOrdem real haverá credenciais por organização (a definir).
- Sincronização é síncrona na requisição; para catálogos grandes deve virar tarefa (Celery) com `IntegrationJob`.
- O sync assume que o ERP devolve a lista COMPLETA; paginação parcial exige que o adaptador real levante erro (documentado na porta).
- Não há UI para mapear local ↔ código ERP além do PATCH.
- Custos de produto não são importados (fonte ainda não confirmada).

## Etapa 2b — Adaptador SysOrdem real (somente leitura) + conexão por organização: CONCLUÍDA (verificada com HTTP simulado)

Motivo: o cliente enviou o `swagger.json` oficial. Ele mudou premissas (token por empresa, rate limit, ausência
de idempotência, módulo de inventário nativo). Detalhes e perguntas de homologação: `docs/SYSORDEM_CONTRATOS.md`.

### Verificado por execução (sandbox, SQLite, transporte HTTP simulado — NENHUMA chamada real ao SysOrdem)
- `ruff check .` sem erros; `pytest -q` → **93 passed**.
- Migração `0003` (`erp_connections`): upgrade, `alembic check`, downgrade e upgrade OK **em SQLite**.
- Mutação manual de 3 propriedades críticas (conexão de outra organização, validação de id no caminho da URL,
  token exposto na resposta): os testes falharam em todas; código restaurado.

### Entregue
- `SysordemErpAdapter` (`app/integrations/sysordem/adapter.py`): só `GET`; header `Authentication {token}`;
  paginação por `hasNext`; 429 com espera/retry só para leitura; timeout/rede/401/404/5xx/JSON inválido mapeados;
  sem redirecionamentos; token fora de mensagens de erro; ids validados como inteiros; `Decimal(str(double))`;
  saldo ausente/inválido = erro (nunca zero).
- Porta ampliada (somente leitura): `check_connection`, `list_stock_locations`; saldo devolve `reserved_quantity`
  e `last_changed_at`; unidade do saldo vem do espelho local.
- `ErpConnection`: token por organização **cifrado (Fernet)**, nunca devolvido nem auditado.
  `PUT/GET/DELETE /api/v1/erp/connection`, `POST /api/v1/erp/connection/test`, `GET /api/v1/erp/stock-locations`.
- `ERP_ADAPTER=sysordem`: cada organização usa o próprio token; sem conexão ativa → 503. URL base só do ambiente.
- Sync: produto sem unidade/com unidade desconhecida é **ignorado e reportado** (`products_skipped`), sem derrubar o sync nem desativar o já espelhado.
- Erros: 429 (limite do ERP), 502 (credencial rejeitada), 422 (pedido inválido), 503, 504.
- `.env.example`: removidos `SYSORDEM_CLIENT_ID/SECRET` (inexistentes nessa API); adicionados `SECRETS_ENCRYPTION_KEY` etc.

### NÃO verificado
- Nenhuma chamada ao SysOrdem real (sem token, sem homologação). Formatos reais de resposta, limite de `limit`,
  fuso de `dataHora`, comportamento sob 429 real: só conferidos contra o Swagger, não contra o servidor.
- PostgreSQL/Docker/CI (pendente desde a Etapa 1). Um token de teste pode ser cadastrado só por um admin via API,
  nunca pelo chat.

### Riscos / pendências
- Sync grande é lento por causa do rate limit e roda dentro da requisição → precisa de tarefa em segundo plano.
- `SECRETS_ENCRYPTION_KEY`: perder/trocar invalida tokens cifrados; sem rotação de chave implementada.
- Sem rate limiter próprio compartilhado entre processos (o limite é por token; vários workers podem estourá-lo).
- Repositório GitHub indicado (`waguinv/MercadoPolit_IA`) está **vazio e público**; nada foi enviado (sem credenciais aqui).

## Etapa 3 — Inventário colaborativo (backend, sem escrita no ERP): CONCLUÍDA (verificada em SQLite)

### Verificado por execução (Windows, Python 3.13, SQLite, ERP simulado — NENHUMA chamada real ao SysOrdem)
- `ruff check .` sem erros; `pytest -q` → **155 passed** (62 novos em `tests/test_inventory.py`).
- Migração `0004`: `upgrade head`, `alembic check`, `downgrade 0003`, novo `upgrade` e `check` OK **em SQLite**.
- Mutação manual de 8 regras críticas (organização, loja, contagens conflitantes, contagem cega, unidade errada
  na decisão, `client_key`, encerrar com pendência, margem do horário do ERP): os testes detectaram **todas**; código restaurado.

### Entregue
- Modelos: `InventorySession`, `InventoryAssignment`, `InventoryItem`, `InventoryCount`, `InventoryRecount`,
  `InventoryErpCheck`. Contagem, reconferência e leitura do ERP são **append-only** no ORM.
- Rotas em `/api/v1/inventory-sessions`: criar/listar/detalhar, `submit-review`, `close`, `cancel`, `assignments`,
  `counts`, `my-counts`, `pending-recounts`, `items`, `items/{id}`, `recounts`, `items/{id}/resolve`, `items/{id}/erp-check`.
- Estados da sessão: `open` → `in_review` → `closed`; `open`/`in_review` → `cancelled`.
  Estados do item: `counted`, `needs_review`, `recount_requested`, `resolved`.
- Vão para revisão: `count_conflict`, `duplicate_count`, `unit_mismatch`, `fraction_not_allowed`,
  `count_after_resolution`, `erp_difference`, `erp_movement_after_count`, `erp_movement_unverifiable`.

### Decisões
- **`closed` significa contagem aprovada, não saldo aplicado.** Nada é enviado ao ERP nesta etapa.
- **Contagem cega:** operador não vê saldo do ERP nem contagens alheias nas rotas de inventário. Vê só as próprias
  (`my-counts`) e as reconferências pendentes, sem quantidades.
- **Nunca soma nem faz média.** A decisão escolhe uma contagem real da rodada atual, com justificativa; não aceita número digitado.
- **Produto não contado não vira item** e não significa saldo zero.
- **Salvar a contagem não depende do ERP** (limite de 20 req/min). O ERP só é lido por item, sob demanda do gestor.
- `client_key` é obrigatória: reenvio após falha de rede devolve o registro original (200), sem duplicar. A chave é por usuário.
- Unidade errada é **salva e sinalizada**, nunca convertida; essa contagem não pode ser aceita, só reconferida.
- O ERP não informa o fuso de `dataHora`. Horário sem fuso é tratado com **margem de 5h** (Brasil até UTC-5): pode
  sinalizar movimento que ocorreu antes da contagem, mas não deve deixar passar um posterior. Sem horário = `erp_movement_unverifiable`.
- Uma sessão ativa por local/setor; sessão do local inteiro bloqueia a de qualquer setor desse local.
- `InventoryDiscrepancy` do modelo conceitual não virou tabela: a divergência é representada por `review_reasons` + histórico.

### Escrito mas NÃO verificado
- Docker (pendente desde a Etapa 1). As travas e a migração em PostgreSQL já foram verificadas: ver "Testes em PostgreSQL".

### Riscos / pendências
- **Sem frontend:** o inventário só é utilizável pela API; nenhum operador consegue usá-lo no celular ainda.
- **Aplicação no ERP não existe.** Depende das perguntas 3 e 4 da seção 5 de `docs/SYSORDEM_CONTRATOS.md`.
- O mesmo produto em dois setores de um local gera dois itens em duas sessões. Como somar na aplicação ao ERP ainda precisa de
  regra de negócio; a contagem por setor não fecha isso sozinha.
- `GET /products/{id}/stock` continua aberto a operadores, o que **enfraquece a contagem cega**. Restringir é decisão de negócio.
- A leitura do ERP é opcional: uma sessão pode ser encerrada sem nenhum `erp-check`. A releitura será obrigatória na aplicação.
- Gestor pode decidir sobre a própria contagem (a segregação da especificação vale só para consumo interno); fica na auditoria.
- A margem de 5h deve sinalizar muitos itens em horário de loja até o fuso ser confirmado em homologação.

## Etapa 3b — Frontend PWA do inventário: CONCLUÍDA (verificada no navegador, backend em SQLite, ERP simulado)

### Verificado por execução
- `npm test` → **13 passed**; `npm run build` (com `tsc --noEmit`) sem erros; `ruff` e `pytest` do backend passando.
- Fluxo real no navegador, em tela de celular (375×812), contra o backend local:
  - Gerente: login, criar sessão, contar, consultar saldo no ERP simulado, aceitar contagem com justificativa, enviar para revisão e encerrar.
  - Operadora: login pelo formulário, sem aba de revisão (API responde 403), busca por código de barras indo direto à quantidade,
    fração recusada em unidade UN, reconferência pedida pelo gerente aparecendo e sendo feita (rodada 2).
  - Duas contagens diferentes do mesmo produto foram para revisão, sem soma.
  - Backend desligado: contagem guardada no aparelho, mantida após recarregar a página e enviada ao religar, **sem duplicar**.
  - Login expirado com contagem pendente: nada perdido; depois de entrar de novo, a pessoa volta à mesma tela e a contagem é enviada.
  - Servidor web desligado (porta confirmada livre): a interface abre pelo service worker com os dados salvos.

### Entregue
- `frontend/`: React + TypeScript + Vite, PWA (manifesto e `public/sw.js`, que nunca guarda respostas da API), interface em português do Brasil.
- Fila de contagens por usuário (`src/lib/countQueue.ts`): grava antes de enviar, reenvia com a mesma `client_key`; recusa definitiva
  fica visível, e só a própria pessoa pode descartar.
- Backend: `GET /inventory-sessions/{id}/assignable-users`, nome de quem contou na revisão e `product_name`/`unit_id` para a tela de contagem.
- `scripts/dev_local.py` (dados fictícios, só SQLite) e job de frontend no CI.

### NÃO verificado
- Aparelho físico, instalação do PWA e câmera. O CI continua sem rodar. Não há testes Playwright no repositório: o roteiro acima foi executado uma vez, à mão.
- Tela de computador: só a lista de sessões foi aberta nessa largura, sem conferir a aparência.
- Timeout de 15s em rede que trava: implementado depois do roteiro, sem teste de rede lenta.

### Riscos / pendências
- Login e telas de configuração foram resolvidos depois: ver "Login e configuração".
- Sem leitura de código de barras pela câmera; só digitação ou leitor físico que digita.
- Sem rede, a busca só encontra produtos já consultados naquele aparelho (até 500). O catálogo não é baixado para uso offline.
- Dados salvos no aparelho (contagens pendentes e cópias de consultas) continuam nele ao sair do login; o aparelho compartilhado separa por usuário, mas não cifra.
- HTTP na rede local não ativa o service worker: o PWA exige HTTPS em produção.

## Identidade visual SysOrdem (padrão dos apps)

Fonte: repositório `waguinv/sysordem-dashbord`, commit `7c1f7ea`. Vale para todos os módulos do MercadoPilot.
- **Copiados sem alteração:** `frontend/src/tokens.css`, logos em `frontend/src/assets/brand/`, favicon e ícones em `frontend/public/`.
  Para mudar a marca, atualize no projeto de origem e copie de novo; não invente cores aqui.
- **Reproduzidos em `frontend/src/styles.css`:** cabeçalho, login, cartões, botões, abas, campos, etiquetas e animação de carregando.
- **Regras seguidas, como citadas no código de origem:** Arial; símbolo abaixo de 180 px e logo vertical acima disso; versão reversa em fundo escuro; logo sem
  distorção nem efeitos. O Manual da Marca (`Kit-SysOrdem-2026`) não está no repositório e **não foi consultado**.
- **Decisões:** nome do app "SysOrdem MercadoPilot" (curto: "MercadoPilot"); o tema escuro foi removido, pois o padrão não tem.
- **Não copiado:** barra de navegação inferior (com um único módulo seria decorativa; entra com a Etapa 4) e gráficos.
- Conferido em tela de celular: login, lista de sessões, revisão e item. Tela de computador e ícone do app instalado não foram conferidos.

## Etapa 4 — Recebimento manual (sem escrita no ERP): CONCLUÍDA (verificada em SQLite)

### Verificado por execução (sandbox, Python 3.13, SQLite)
- `ruff check .` sem erros; `pytest -q` → **138 passed** (122 anteriores + 16 do recebimento).
- Teste de mutação manual de 8 regras críticas (aceito+rejeitado=recebido, vencido aceito, filtro de organização,
  edição fora do rascunho, cancelar finalizado, cálculo de falta, produto+lote duplicado, finalizar sem itens).
  Resultado: 7 foram pegas de primeira; a 8ª (finalizar sem itens) **sobreviveu** porque o teste só conferia o
  status 422 (a lista vazia cai em outra regra com o mesmo status). O teste foi reforçado para conferir a mensagem
  e a mutação passou a ser pega. Código restaurado byte a byte.
- Migração `0005` gerada com autogenerate (inclui 2 índices únicos parciais: chave de acesso e
  fornecedor+série+número, ambos ignorando recebimentos cancelados).

### Fluxo
`POST /receivings` (rascunho) → `POST /{id}/items` (várias vezes; `PATCH`/`DELETE` enquanto rascunho) →
`POST /{id}/finalize {partial}` (gerente) ou `POST /{id}/cancel` (gerente). Leitura: `GET /receivings[/{id}]`.

### Regras implementadas (testadas)
- Sem pedido obrigatório; fornecedor em texto livre + CPF/CNPJ opcional (11/14 dígitos); chave de acesso opcional
  validada (44 dígitos + DV módulo 11). **Não há importação de XML** (API de entrada por XML não confirmada).
- NF-e duplicada (mesma chave) e mesmo fornecedor+série+número são recusados (409) enquanto o recebimento
  anterior não estiver cancelado.
- Item: recebido, aceito, rejeitado (motivo: avaria, item incorreto, vencido, qualidade, outro), lote, validade,
  quantidade esperada opcional. **Aceito + rejeitado = recebido**; rejeição exige motivo; **produto vencido não
  pode ser aceito**; unidade sem fração rejeita fração; no máximo 3 casas decimais.
- **Falta e excesso são calculados** (esperado × recebido), nunca digitados.
- Parcial: `partial=true` na finalização marca as faltas como pendentes (o registro das quantidades esperadas
  permanece); `partial=false` fecha as faltas como definitivas.
- Só rascunho é editável. Finalizado **não é cancelado nem excluído** (cancelar exigiria movimento compensatório,
  que depende do ERP). Criação e itens idempotentes por `client_request_id` (reuso com dados diferentes = 409).
- Papéis: admin/gerente/operador registram; só admin/gerente finalizam e cancelam; auditor só lê.
- Tenant e loja aplicados no servidor (404 fora do escopo). Auditoria de criação, itens, finalização, cancelamento.
- **Nenhuma escrita no ERP**: `erp_application_status = "not_applied"`.

### NÃO verificado / limitações
- PostgreSQL (índices parciais, trava `FOR UPDATE`, concorrência) só foi exercitado em SQLite.
- **Finalizar não atualiza o estoque do ERP.** Não existe contrato confirmado de entrada de mercadoria
  (o `POST /api/documento/v1` aceita PA/PV/OC/CN sem efeito documentado). Hoje o recebimento é um registro de
  conferência auditável; levar a entrada ao ERP exige homologação (ver `docs/SYSORDEM_CONTRATOS.md`).
- Não há anexos/fotos de avaria, importação de XML, vínculo com pedido de compra, custo, nem cadastro de
  fornecedor (o ERP tem `/api/pessoa`, ainda não espelhado). As telas vieram depois: ver "Telas do recebimento".
- `received_at` aceita data informada pelo cliente (usada na regra de validade); sem limite de retroatividade.
- Item com quantidade recebida zero é permitido (registra falta), mas finalizar exige ao menos um item recebido.

## Junção de duas linhas de trabalho (2026-11-03)

Duas sessões implementaram a Etapa 3 em paralelo. Por decisão do dono do projeto, ficou o **inventário da linha local**, que
é o usado pelo frontend. Da outra linha vieram a Etapa 4 (recebimento), o `CLAUDE.md` e `list_location_balances` na porta do ERP.

- **Saiu da árvore:** o outro inventário (saldo de referência na abertura, divergências e propostas de ajuste). Continua no histórico
  do Git, no commit `301cb6a`, se alguma ideia for aproveitada. Os números de teste citados na Etapa 4 (138) são dessa outra suíte.
- `list_location_balances` só é usada pelos testes hoje; foi mantida para a futura leitura de saldos por local.
- **O recebimento ainda não tem telas**: só API.

### Verificado por execução depois da junção (Windows, Python 3.13, SQLite, ERP simulado)
- `ruff check .` sem erros; `pytest -q` → **176 passed**; `npm test` → **13 passed**; `npm run build` sem erros.
- Migrações: uma única sequência (`0001`…`0005`); `upgrade head`, `check`, `downgrade 0003`, novo `upgrade` e `check` OK em SQLite.
- No navegador, contra o backend juntado: contagem e consulta ao ERP simulado pela interface. Recebimento pela API: criar, incluir item
  (10 recebidos, 9 aceitos, 1 rejeitado por avaria) e finalizar, resultando em `finalized` e `erp_application_status = not_applied`.
- A mutação manual de regras não foi repetida depois da junção; o código das duas partes não mudou.

## Testes em PostgreSQL

Esta máquina não tem PostgreSQL: a verificação acontece no CI do GitHub (PostgreSQL 16). Agora o CI roda a suíte duas vezes,
em SQLite e em PostgreSQL. Para rodar em outro lugar, defina `TEST_DATABASE_URL`; o banco precisa ter `test` no nome, porque as tabelas são apagadas.

### Verificado por execução
- **CI passou** (execução 41699221434): suíte completa e 14 corridas reais entre conexões em `tests/test_concurrency_postgres.py`.
  O número total de testes não foi conferido, porque os registros do CI exigem login. Localmente, em SQLite: 176 passam e as 14 corridas são ignoradas.
- **Prova de que os testes detectam o problema:** com as 5 travas removidas numa branch temporária (execução 41699263937, branch apagada),
  **8 das 14 corridas falharam**, entre elas: contagem divergente aceita em silêncio como saldo, contagem gravada depois do cancelamento,
  item incluído depois da finalização, 6 sessões simultâneas no mesmo local e 4 finalizações do mesmo recebimento.
- Na primeira versão, 3 corridas passavam mesmo sem travas. Foram reescritas para cobrir o caso em que só a trava protege.

### Defeito encontrado e corrigido
- **Recebimento:** dois envios simultâneos com o mesmo `client_request_id` faziam um deles receber 409 "nota já registrada", em vez do registro
  original. Agora devolve o original. Só apareceu em PostgreSQL.

### NÃO verificado
- As corridas chamam os serviços diretamente, com 10 rodadas cada: passar reduz o risco, mas não prova ausência de corrida. Não testam a API sob carga real.
- `erp-check` concorrente, edição e remoção concorrentes de itens do recebimento e Docker não têm teste.

## Login e configuração

### Entregue
- **Login contínuo:** token de acesso de 30 min, só na memória, renovado sem a pessoa notar. O de renovação (14 dias sem uso, `REFRESH_TOKEN_EXPIRE_DAYS`) fica em cookie
  `HttpOnly` + `SameSite=Strict` (`Secure` fora de desenvolvimento), com só o hash no banco (`refresh_tokens`, migração `0006`). Nenhum token fica no `localStorage`.
- **Rotação com detecção de roubo:** cada uso troca o token; reuso depois de 60 s revoga o login inteiro e é auditado. Até 60 s é tolerado, para rede instável e duas abas.
- `POST /auth/refresh`, `/auth/logout`, `/auth/change-password`; `PATCH /users/{id}` (ativar/desativar, redefinir senha). Trocar senha ou desativar encerra os aparelhos; o admin não desativa a si mesmo.
- **Telas:** Configuração (só admin): conexão do ERP, catálogo, lojas e locais com mapeamento ao ERP, usuários. Minha conta: trocar a própria senha. Menu inferior do padrão SysOrdem.

### Verificado por execução
- Backend em SQLite: `ruff` limpo, **194 passed** e 15 corridas ignoradas (só rodam no CI). Frontend: **20 passed**, build sem erros. Migração `0006` sobe, desce e sobe.
- No navegador, em tela de celular, com ERP simulado, a partir de uma **organização nova e vazia** criada por `scripts/create_admin.py`: testar conexão, sincronizar catálogo, criar loja,
  local mapeado e operadora, recarregar a página continuando logado, criar sessão, sair (renovação passa a responder 401), entrar como operadora (sem menu de Configuração, rota redireciona), contar e trocar senha.
- `document.cookie` vazio e nenhum token no `localStorage`.

### NÃO verificado
- **Vencimento real de 30 min no navegador:** a renovação automática foi testada em testes unitários do frontend e ao recarregar a página, sem esperar o token expirar.
- Formulário de token do ERP real (`ERP_ADAPTER=sysordem`) não foi usado na interface. Desativar usuário, redefinir senha e editar local têm teste de API, mas não foram clicados na tela.
- O cookie `Secure` exige HTTPS; nunca rodou atrás de HTTPS.
- Reuso de token só detecta roubo se o token antigo for usado depois da troca.

### Riscos / pendências
- Limite de tentativas de login foi resolvido depois: ver "Limite de tentativas de login".
- Depois de trocar a senha ou desativar, o token de acesso antigo pode valer até 30 min. Em desativação o servidor já recusa na hora; em troca de senha, não.
- **Primeiro administrador** ainda nasce por `scripts/create_admin.py`: criar uma empresa nova não tem tela.
- Sem recuperação de senha por e-mail: quem esquece depende do admin; o último admin depende do script.
- Tela não permite editar nome, papel ou loja de um usuário já criado.

## Limite de tentativas de login

Tabela `login_throttles` (migração `0007`), com a chave em hash; a tentativa é reservada sob trava **antes** de conferir a senha. Janela fixa de 15 min, com limites configuráveis:

| Limite | Máximo | Motivo |
|---|---|---|
| Conta + IP | 5 | quem erra não atrapalha a mesma pessoa em outro lugar |
| Conta | 20 | ataque distribuído contra uma pessoa |
| IP | 50 falhas | muitas contas a partir de um lugar; acertos não contam, pois uma loja inteira pode sair pelo mesmo IP |

Trocar a própria senha também tem limite (5 erros). Bloqueado responde 429 com `Retry-After`, sem conferir a senha e sem escrever na auditoria; atingir o limite é auditado uma vez.
Quem já está logado não cai: a renovação não passa pelo limite.

### Verificado por execução
- Em SQLite: `ruff` limpo, **210 passed** e 16 corridas ignoradas. Migração `0007` sobe, desce e sobe.
- **CI passou** com as 16 corridas em PostgreSQL (execução 41705578224). Lote de 20 logins simultâneos: exatamente 5 senhas conferidas em cada uma das 10 rodadas.
- **Prova:** sem a trava (execução 41705633644, branch apagada), as **20 tentativas foram conferidas**, com limite de 5.
- No navegador, com o backend local: 5 erros mostram "Credenciais inválidas"; a sexta tentativa e a senha certa em seguida mostram "Muitas tentativas. Aguarde 15 minuto(s)"; outra conta entra normalmente.

### NÃO verificado
- Atrás de proxy real (IP encaminhado). Desbloqueio após 15 min foi testado alterando o horário no banco, sem esperar. O bloqueio na troca de senha só tem teste de API.

### Decisões e riscos
- **Implantação atrás de proxy:** o uvicorn precisa de `--forwarded-allow-ips=<ip do proxy>`. Sem isso, todos parecem um só IP, e 50 falhas de qualquer pessoa bloqueiam **todo mundo**. Conferir antes da produção.
- **Bloqueio proposital:** com 20 tentativas por 15 min, alguém pode impedir um novo login de uma pessoa. É o preço do limite por conta; quem já está logado segue trabalhando.
- O administrador não tem botão para liberar um bloqueio: redefinir a senha não o limpa, e é preciso esperar a janela.
- Ataque de muitos IPs contra muitas contas, com poucas tentativas em cada, não é barrado aqui; isso exige proteção na borda (proxy/CDN).
- Sem CAPTCHA nem exigência de senha forte além do tamanho mínimo.

## Telas do recebimento

Lista, novo recebimento, lançamento e edição de itens, finalização e cancelamento, em `frontend/src/features/receiving/`, com as regras em `frontend/src/lib/receiving.ts`. Os itens da API passaram a trazer `product_name`. Sem migração nova.

### Verificado por execução (Windows, SQLite, ERP simulado, tamanho de celular)
- `ruff check .` limpo; `pytest -q` com 211 aprovados e 16 corridas ignoradas (sem PostgreSQL local); `alembic upgrade head` e `alembic check` sem pendência; `npm test` com 39 aprovados; `npm run build` limpo.
- **No navegador, como operador:** chave de acesso inválida recusada; criação; busca por nome e por código de barras; aceito calculado na hora; fração recusada em unidade `UN`; item com falta; edição que zera a rejeição; produto vencido recusado como aceito e aceito como rejeitado; sem botões de finalizar e cancelar.
- **Como gerente:** finalização só libera depois de escolher o destino das faltas; entrega parcial registrada; finalizado sem botões de edição; nota repetida recusada pelo servidor com mensagem em português; cancelamento com motivo curto recusado e com motivo válido aceito.
- **Como auditor:** vê o rascunho e os itens, sem nenhum botão de alteração.
- **Queda do servidor:** ao salvar um item com o backend desligado, a tela avisa e mantém o que foi digitado; salvar de novo, com o backend ligado, criou um único item.
- **Prova:** 14 quebras de propósito em `receiving.ts`, `format.ts` e no nome do produto foram pegas pelos testes. Antes disso, uma quebra no dígito verificador (resto 0 ou 1) passou despercebida, porque o teste repetia o cálculo; ele passou a usar chaves fixas geradas pela regra do backend, e duas das 14 confirmam esse ponto.

### Verificado no servidor real (2026-11-04)
- **Celular do dono do projeto:** informado por ele como "Funcionou tudo", para a lista pedida: aba Recebimento visível; recebimento com rejeição e falta; finalização com o resultado correto. Resultado relatado, com CSP de produção e PostgreSQL.
- **CI:** execução 41803250512 aprovada, com as corridas em PostgreSQL.

### NÃO verificado
- Edição e remoção de item, cancelamento, recusa de nota repetida e visão do auditor no servidor real: foram percorridas só no ambiente local.
- As telas não têm teste automatizado de interface; só as regras em `lib/` têm. O percurso acima foi manual.

### Limitações e riscos
- **O recebimento exige conexão.** Ao contrário da contagem, não há fila no aparelho: sem rede, a tela avisa e nada é salvo.
- `FinalizeIn.note` existe na API, mas o serviço não grava. Por isso a tela não oferece esse campo.
- Lote e validade não podem ser editados pela API: é preciso remover o item e lançar de novo, e a tela avisa.

## Fuso da loja e validade à noite

**Defeito corrigido:** a validade era comparada com o dia em UTC. No Brasil, à noite, produto que vencia naquele dia era recusado como vencido. Agora o dia do recebimento é o dia no fuso da loja (`stores.timezone`, migração `0008`).

- Lista fechada com os 4 fusos do Brasil. Lojas existentes e novas começam em **Brasília (UTC−3)**, valor assumido: ajustar em Configuração se a loja estiver em outro fuso. Só administrador altera, com auditoria.
- `received_at` com fuso passa a ser gravado em UTC, e `GET /receivings/{id}` devolve `received_on`, que a tela usa para conferir a validade. O fuso do aparelho não influi.
- Mudar o fuso vale para as próximas conferências, inclusive em rascunhos abertos; itens já gravados não são recalculados. Nova dependência: `tzdata`, porque a imagem do Docker e o Windows podem não trazer a base de fusos.

### Verificado por execução (Windows, SQLite)
- `ruff check .` limpo; `pytest -q` com 216 aprovados e 16 corridas ignoradas (sem PostgreSQL local); `alembic upgrade head`, `check`, `downgrade -1` e `upgrade head` sem pendência; `npm test` com 39 aprovados; `npm run build` limpo.
- **Testes:** 23h30 em Brasília (já outro dia em UTC) aceita o produto que vence no dia e recusa o vencido na véspera; o mesmo instante dá resultados diferentes em Noronha e no Acre; a edição de item segue a mesma regra; permissões, loja de outra organização (404), fuso inválido (422) e auditoria.
- **Prova:** 6 quebras de propósito foram pegas, inclusive a volta do defeito original.
- **No navegador:** a troca do fuso em Configuração continua valendo depois de recarregar a página.

### NÃO verificado
- **Conferência real à noite (a partir das 21h em Brasília):** o relato de implantação chegou por volta das 11h30 de Brasília, quando o defeito original não aparece. Em horário diurno, o comportamento antigo e o novo dão o mesmo resultado.
- A versão no servidor não foi conferida por esta sessão: de fora, sem login, só se vê que o site responde 200, a API responde 401 e `central` responde 200.
- O número de testes do CI não foi conferido, porque os registros exigem login.

### Informado pelo dono do projeto (2026-11-04)
- Implantação no servidor provisório: "Funcionou tudo", em resposta ao comando de implantação e à conferência pedida. Sem detalhe de quais itens foram vistos.

### Verificado no CI (execução 41843806730, commit `34f606a`)
- Jobs `backend`, `frontend` e `ensaio-implantacao` aprovados. O envio de `3c9272f` não gerou execução, durante uma instabilidade do GitHub; `34f606a` só acrescenta documentação ao mesmo código.

## Domínio de produção

`gestor.sysordemsistemas.com.br`, informado pelo dono do projeto. **Implantado em 2026-11-04 no servidor provisório, com ERP simulado**, pelo dono do projeto, que executou os comandos de `docs/IMPLANTACAO.md`. O servidor não foi acessado por esta sessão.

### Verificado no servidor real (2026-11-04)
- **Teste de fumaça:** informado pelo dono do projeto como "Tudo certo", depois de corrigir o e-mail do comando. A primeira execução, vista em captura de tela, falhou só nas 7 verificações que dependem do login, porque usou o texto de exemplo no lugar do e-mail.
- **Consultado de fora, sem login:** HTTP redireciona para HTTPS; certificado Let's Encrypt válido até 2027-02-02; CSP, HSTS e demais cabeçalhos presentes; API responde 401 sem login; `central.sysordemsistemas.com.br` responde 200.
- **Navegador do painel:** tela de login sem erros no console e service worker ativo sob a CSP, com o cache `mp-shell-v2` criado.
- **Celular do dono do projeto:** informado por ele como "Funcionou tudo", para a lista pedida: abrir sem aviso; entrar, criar loja e local, sincronizar o catálogo e contar; contagem em modo avião enviada ao voltar a internet; instalar o app. Resultado relatado, sem registro de aparelho ou navegador.

### Entregue
`infra/deploy/` (compose de produção, verificação somente leitura do servidor, implantação, backup, teste de fumaça, instalação do site) e `infra/nginx/` (site e cabeçalhos de segurança). Começa com ERP simulado.

### Verificado por execução, no job `ensaio-implantacao` do CI (execução 41738519497)
- Implantação completa com nginx, Docker e PostgreSQL, com um site vizinho no mesmo nginx: o arquivo dele não mudou e ele continuou no ar.
- Interface, link direto, cabeçalhos, cache, documentação da API fechada, banco sem porta publicada, backend só em `127.0.0.1`, primeiro admin, login, cookie `Secure`, renovação.
- Limite de login atrás do proxy: IP falsificado não escapa, outro IP real não é bloqueado.
- Segunda implantação preserva os dados e faz backup; o backup restaura em um banco separado; instalar o site de novo é recusado.
- **Prova:** com o IP real sem chegar ao backend (execução 41739288734) e com o cliente podendo falsificar o IP (execução 41739304666), o ensaio falhou nas verificações certas.
- No navegador, com os mesmos cabeçalhos: login, menu, logos e Configuração sem violação de CSP.

### NÃO verificado
- **Roteiro completo com a equipe:** só o dono do projeto testou, em um celular. Vários usuários contando ao mesmo tempo, outros aparelhos e o restante de `docs/ROTEIRO_TESTE_CELULAR.md` não foram relatados.
- **Renovação do certificado:** o `certbot.timer` está ativo, mas a renovação não foi ensaiada.
- **Backup agendado:** o `crontab` descrito em `docs/IMPLANTACAO.md` não foi confirmado; sem ele, o backup só roda em nova implantação sobre banco já migrado.
- **Revisão com a CSP:** login, Configuração e contagem foram usados com a CSP ativa; a tela de revisão não foi citada no teste.

### Riscos
- O servidor é **provisório, para protótipos**, com 1 CPU compartilhada: não usar com dados reais.
- O redirecionamento em HTTP, criado pelo certbot, revela a versão do nginx (`Server: nginx/1.28.3`). O site em HTTPS não revela. Baixa gravidade.
- `requirements.txt` usa versões mínimas (`>=`): implantações em datas diferentes podem instalar versões diferentes. Fixar antes de usar dados reais.
- Backups ficam no mesmo servidor até alguém copiá-los para fora. Trocar `POSTGRES_PASSWORD` depois da instalação exige alterar também dentro do banco.
- Sem monitoramento nem alerta de queda.

O servidor também **atende outras aplicações**: nunca rodar `docker system prune` nem `docker volume prune` nele.

## Teste em celular real: PARCIAL
O dono do projeto testou em um celular pelo domínio publicado (ver "Domínio de produção"). Falta o roteiro completo com a equipe. O registro abaixo é do modo pela rede local, anterior à implantação.

`npm run celular` serve o frontend por HTTPS autoassinado na rede local (porta 5174); o backend continua só em `127.0.0.1`, atrás do proxy. Roteiro em `docs/ROTEIRO_TESTE_CELULAR.md`.

- **Verificado neste computador:** página responde 200 por HTTPS em `192.168.1.10:5174`; a API passa pelo proxy (401 sem login); login de teste em `localhost` responde 200 com cookie `HttpOnly`; o backend não responde pelo IP da rede.
- **Não testável neste modo:** service worker, abrir sem internet e instalar o app exigem certificado válido. Por isso, são testados em `https://gestor.sysordemsistemas.com.br`.

## Roteiro da equipe: ADAPTADO ao Cristal (2026-12-07), ainda não executado

**Decisão do dono do projeto (2026-11-04):** a equipe só faria este teste com o sistema integrado ao Cristal Supermercado. A integração foi ligada pelo dono, e o roteiro foi reescrito para os dados reais.

`docs/ROTEIRO_EQUIPE.html`, com 37 passos e o resultado esperado em cada um, partindo da tela Início: preparo da Configuração, contar estoque, receber mercadoria, consumo interno, perdas, devolução, auditor e limpeza do que foi treino.
Também está publicado como página privada: https://claude.ai/artifact/95DqacSub9hpJzuz1NuTcb (é preciso compartilhar para a equipe abrir). A página anterior, do ERP simulado, não está mais acessível.
- **Sem dados inventados:** o roteiro não lista produtos nem saldos. A equipe escolhe na loja um produto a quilo, um com código de barras, um de uso interno e um avariado, e anota o local e a prateleira. Os nomes ficam só no aparelho e aparecem nos passos.
- **Operações reais:** usa uma entrega e, se houver, uma devolução de verdade. O que for só treino é cancelado com o motivo "Treino da equipe". O aviso inicial lembra que nada é escrito no SysOrdem e que os lançamentos de lá continuam.
- **Passo 15** compara o saldo consultado com o que o SysOrdem mostra no computador: é a primeira conferência do saldo real por uma pessoa da loja.
- **Conferido:** os textos e botões citados, pela leitura do código atual; a página abre no navegador, e os nomes digitados aparecem nos passos.
- **NÃO verificado:** a execução pela equipe; o total da sincronização no servidor (o passo 1 pede para anotar); se o local do Cristal aparece na lista de locais do ERP; o modo avião e o bloqueio de tela nesta versão.
- **Retirado:** a parte "Validade à noite", que dependia de nota e fornecedor fictícios.
- `docs/ROTEIRO_TESTE_CELULAR.md` continua sendo o teste pela rede local, com dados fictícios; só os caminhos foram ajustados à tela Início.

## Conexão prática por API: PRONTA, ainda não usada com o SysOrdem real

Passo a passo em `docs/INTEGRACOES.md`. Na tela de Configuração, o admin cola o token e clica em **Testar e conectar**. Novos sistemas entram como conectores em `app/integrations/registry.py`. `ERP_ADAPTER` agora aceita `mock` ou `real` (antes, `sysordem`). `scripts/dev_local.py --erp-real` lê o ERP real no computador, com banco separado. Migração `0009`: `organizations.catalog_source`.

- **Verificado por execução:** `ruff` limpo; `pytest -q` com 227 aprovados e 16 ignorados (as corridas de PostgreSQL rodam no CI); frontend com 39 testes e build; migração com upgrade, check, downgrade e upgrade em SQLite.
- **Ensaio na tela, em tamanho de celular, com o adaptador real contra um servidor HTTP falso:** token errado recusado sem salvar; token certo conectado, com a lista de leituras; catálogo sincronizado. O servidor falso recebeu só GET, e o log do backend não mostrou o token.
- **Regras quebradas de propósito, com testes falhando em todas:** salvar token recusado; conectar sobre catálogo de outra origem; simulado sobrescrever catálogo real; não registrar a origem; conectar em modo simulado; aceitar sistema desconhecido.
- **Correção:** a espera após 429 ia até 18 s, menos que a reposição de 1 minuto do SysOrdem, e faria sincronizações maiores falharem. Agora vai até 90 s.
- **CI aprovado** no commit `012cee6` (execução 41931847425), que roda PostgreSQL e o ensaio de implantação.
- **NÃO verificado:** nenhuma chamada ao SysOrdem real; sincronização de catálogo grande; a versão nova não foi implantada no servidor. O proxy dá 620 s, o que cabe cerca de 200 páginas (20 mil produtos com 100 por página), e a chamada ainda roda dentro da requisição.
- **Risco aceito por enquanto:** substituir o token pelo de outra empresa não é detectado.

### Primeiro contato com o SysOrdem real (2026-11-04, no computador do dono, informado por print)
- **Funcionou:** token aceito; Unidades com 25 encontradas; Locais de estoque com 1 encontrado.
- **Falhou:** a primeira sincronização do catálogo terminou em "O ERP não respondeu a tempo". O limite era de 15 s por requisição. Nada ficou salvo pela metade, porque a sincronização é tudo ou nada.
- **Mudança:** listagens agora esperam até 60 s por página (`SYSORDEM_LIST_TIMEOUT_SECONDS`) e repetem até 2 vezes, porque repetir leitura é seguro. O terminal do backend mostra o tempo de cada página, sem o token.
- **Resultado depois da mudança (print do dono):** sincronização concluída com 14.886 produtos novos, 25 unidades novas, nenhum desativado e nenhum aviso de produto ignorado.
- **NÃO verificado:** o tempo total e o tempo por página; se o total bate com o SysOrdem; segunda sincronização (deve dar tudo "sem mudança"); leitura de saldo real; a mesma sincronização no servidor, com o limite de 620 s do proxy. Se o tempo ficar perto do limite, a sincronização terá de rodar em segundo plano.

### Primeira leitura real de saldo (2026-11-05, no computador do dono, informado por print)
- **Funcionou:** contagem de 30 UN de CERVEJA HEINEKEN LATA 269ML; leitura de 0 UN, com último movimento em 21/10/2026 14:37; diferença de 30; item em "Precisa de revisão", com o motivo "Diferente do saldo no ERP".
- **NÃO verificado:** se esse 0 é o saldo mostrado pelo SysOrdem; produto por KG; produto sem saldo no local.

## Versão 1.0.0: FECHADA, ainda não implantada
**Decisão do dono do projeto (2026-11-05):** fechar a versão, colocar em produção e corrigir o que aparecer na operação. A loja pertence ao mesmo dono do sistema. Isso cobre a leitura do SysOrdem real no servidor provisório. Escrita no ERP continua proibida. A implantação é feita pelo dono, porque esta sessão não acessa o servidor.

- **Mudanças:** versões diretas fixadas em `requirements.txt`; `infra/deploy/ativar_erp_real.sh`; ensaio do modo real no CI; guia "Colocar o Cristal em produção".
- **Verificado por execução:** `ruff` limpo; `pytest -q` com 232 aprovados e 16 ignorados; 39 testes do frontend e build; o script novo em arquivo temporário, gerando chave Fernet válida, mantendo a chave ao repetir e acrescentando as linhas quando faltam.
- **CI aprovado** no commit `53c00db` (execução 41997750860): backend e frontend, e o ensaio da implantação com PostgreSQL e nginx, ligando `ERP_ADAPTER=real` pelo script novo. O ensaio não chama o SysOrdem.
- **Limite das versões fixadas:** só as dependências diretas; as indiretas ainda podem variar entre implantações.
- **NÃO verificado:** implantação com o SysOrdem real no servidor; sincronização com o limite de 512 MB do contêiner e com PostgreSQL; tempo total da sincronização; se 14.886 bate com o SysOrdem; segunda sincronização; os saldos citados acima; roteiro com a equipe.
- **Riscos aceitos pelo dono:** servidor provisório com 1 CPU compartilhada, sem alerta de queda, e backup na mesma máquina até ser copiado para fora.

### Depois da v1.0.0: redefinir senha pelo servidor
No primeiro login em produção, o dono recebeu "Credenciais inválidas". A causa não foi confirmada, e não havia como redefinir a senha sem entrar no sistema. `scripts/redefinir_senha.py` resolve isso só com `git pull`, sem recompilar, porque a pasta `scripts` é montada no contêiner.

- **Verificado por execução:** `pytest -q` com 235 aprovados e 16 ignorados; duas regras quebradas de propósito (não gravar a senha, não encerrar os logins), com teste falhando em cada uma; o comando rodado em SQLite temporário, com e-mail existente, desconhecido e senha curta.
- **NÃO verificado:** o comando no servidor, com PostgreSQL; a digitação da senha pelo prompt (o ensaio usou `NOVA_SENHA`).

- **CI aprovado** no commit `1722948` (execução 42013008807).
- **Em produção (2026-11-07, print do dono):** o login funcionou, mas o comando de redefinir senha não teve o resultado relatado.

### Depois da v1.0.0: tela sem local de estoque
O dono relatou ter ficado preso em produção: ao clicar em Nova sessão sem local cadastrado, a tela mostrava só "Peça a um administrador", sem Voltar e sem caminho para o cadastro.

- **Correção:** inventário e recebimento mostram **Voltar** e, para o administrador, **Ir para Configuração**, com a seção 3 indicada.
- **Verificado por execução:** 39 testes e build do frontend. Na tela, com uma organização fictícia sem locais no ambiente local, o aviso aparece, Voltar fecha o formulário e o outro botão abre a Configuração, sem erro no console.
- **NÃO verificado:** a tela de recebimento no navegador (usa o mesmo componente); o visual em celular.

### Atualização automática no servidor
**Decisão do dono do projeto (2026-11-07):** as alterações devem entrar no servidor sozinhas. A partir da instalação, push no `main` com CI aprovado vai para produção.

- `infra/deploy/atualizar_automatico.sh` e `instalar_atualizacao_automatica.sh`, com agendamento do systemd a cada 10 minutos. O servidor consulta a API pública do GitHub; nenhuma chave do servidor fica no GitHub.
- **Verificado por execução, com repositório e API do GitHub simulados:** sem commit novo, nada acontece; CI pendente, reprovado, sem execução ou GitHub fora do ar não implantam; CI aprovado avança e implanta, inclusive quando o próprio script muda no commit; falha na implantação não é repetida; servidor com commit próprio é recusado.
- **Defeito no servidor real (2026-11-07):** o agendamento rodava a cada 10 minutos sem implantar, porque comparava o GitHub com o código baixado, e o `git pull` da instalação já o tinha atualizado. Corrigido em `eb85fab`: compara com o `commit` do `versao.json` no ar e não repete uma versão que falhou. O ensaio passou a cobrir esse caso.
- **Verificado no servidor real:** o instalador criou o agendamento (print do dono, `systemctl list-timers`); o `eb85fab` entrou no ar sozinho depois do CI aprovado, conferido de fora pelo `/versao.json`.
- **NÃO verificado:** o limite de 60 consultas por hora da API do GitHub sem login (o script consulta só quando há commit novo); a implantação durante o expediente; o aviso de versão dentro do app instalado no celular.
- **Risco aceito:** versão aprovada no CI entra em produção sem conferência manual, em qualquer horário.

### Aviso de versão no app
**Pedido do dono (2026-11-07):** ser avisado de cada atualização enquanto o app estiver em desenvolvimento.

- `implantar.sh` publica `/versao.json`, com o commit, a data e os títulos dos commits desde a versão anterior implantada no servidor.
- O app mostra "App atualizado para a versão X", com a lista do que mudou, até a pessoa clicar em Entendi (guardado no aparelho). Com o app aberto, confere a cada 5 minutos e ao voltar para a aba. Se houver versão mais nova, mostra **Atualizar agora**, que recarrega a página.
- **Verificado por execução:** 43 testes e build do frontend. A geração do `versao.json` foi conferida com versão anterior, sem anterior e com anterior desconhecida. Na tela local: aviso com a lista, Entendi some e não volta ao recarregar, versão nova detectada com o app aberto, Atualizar agora mostra a versão nova, e o layout foi visto em tamanho de celular.
- **NÃO verificado:** no servidor real, onde o primeiro `versao.json` só aparece na próxima implantação; dentro do app instalado no celular.
- **Limite:** os títulos dos commits aparecem para quem usa o app. Enquanto durar o desenvolvimento, os commits precisam ser escritos para o dono ler.

### Códigos de tela e selo de suporte
**Decisão do dono (2026-11-07):** adotar em todas as aplicações SysOrdem o padrão de suporte com código de tela
`APP-MOD-NN` (documento "Padrão de suporte SysOrdem"). Sigla do MercadoPilot: `MPI`. Este é o passo 1 no
MercadoPilot: só tela, sem chamados e sem Central.

- `frontend/src/lib/telas.ts`: catálogo (ACE-01, INV-01..03, REC-01..02, CTA-01, CFG-01), tela do endereço atual
  e o texto para o suporte (rota modelo, nunca o id do registro; sem token, senha ou dado de produto).
- Selo no rodapé de todas as telas logadas, que copia esse texto (com cópia alternativa quando o navegador
  bloqueia a área de transferência). Tela de erro inesperado com "Tela MPI-… · código do erro <8 hex>"; o console
  registra só o código, a tela e o tipo do erro, nunca a mensagem.
- **Verificado por execução:** 52 testes e build do frontend. Quebrados de propósito e acusados pelos testes:
  rota nova sem código, código repetido e endereço real (com id) no texto do suporte. No navegador, com o sistema
  local e dados fictícios: o selo mostra o código certo em INV-01, INV-02, REC-01, REC-02, CTA-01 e CFG-01; o
  texto copiado foi conferido; com um erro forçado temporariamente na tela da conta, a tela de erro aparece, copia
  o texto com o código do erro e o console não mostra a mensagem do erro; o layout foi visto em tamanho de celular.
- **NÃO verificado:** INV-03 no navegador (coberto pelo teste); a cópia no celular real e no app instalado;
  a versão no selo (localmente não há `/versao.json`, aparece "v—").
- **Próximos passos do padrão:** "Preciso de ajuda" e "Meus chamados" no MercadoPilot e o envio à Central,
  depois que a Central receber chamados (Etapa 1 do padrão, no repositório `SysOrdem-Central`).

## Etapa 5.1: consumo interno (Central de Movimentações): FEITA, sem escrita no ERP
Primeira parte da Etapa 5, escolhida por ser a de regras mais completas na arquitetura (7.4). Perdas, devoluções e transferências ficam para as próximas partes.

- **O que faz:** menu **Consumo** (telas `MPI-CON-01` e `MPI-CON-02`). Registro de um produto por lançamento, com local, departamento, finalidade, quantidade na unidade do produto, consumidor e observação. Todo consumo nasce **aguardando aprovação**; o gerente ou o admin aprova, rejeita com motivo ou pede correção; quem registrou corrige e reenvia; quem registrou ou um gerente cancela.
- **Configuração, seção 5:** departamentos com modo **centralizado** (só o responsável registra) ou **autoatendimento** (o funcionário registra o próprio consumo), finalidades, lista sugerida da arquitetura e **segregação** (ligada por padrão: quem registrou ou consumiu não aprova).
- **Consumidor, registrador e aprovador** gravados separadamente; auditoria de cada passo. Migração `0010`.
- **Nada vai para o ERP:** `erp_status` fica `not_sent` e a tela de aprovado avisa que o estoque do ERP não é baixado. A integração depende de homologação do contrato de consumo interno.
- **Decisões tomadas por falta de definição na arquitetura** (o dono pode mudar): um produto por lançamento; sem rascunho (o registro já vai para aprovação); a segregação vale para aprovar, não para rejeitar ou pedir correção; o modo é por departamento e vale para a organização inteira, não por loja; sem anexos de evidência.
- **Verificado por execução:** `ruff` limpo; `pytest -q` com 253 aprovados e 16 ignorados (18 novos do consumo); migração com upgrade, check, downgrade e upgrade em SQLite; frontend com 55 testes e build. Quebradas de propósito e acusadas pelos testes: segregação sem o consumidor, sem segregação, operador em departamento centralizado, operador registrando para outra pessoa, operador vendo consumos de outros, consulta sem tenant, decisão fora de "aguardando aprovação" e correção por quem não registrou.
- **Na tela, com o sistema local e dados fictícios:** admin criou a lista sugerida e pôs o Refeitório em autoatendimento; a operadora só viu o Refeitório, registrou 0,5 KG de banana, e o gerente aprovou; no tamanho de celular, o gerente registrou um consumo dele mesmo e não viu o botão Aprovar, com o aviso de segregação; quantidade fracionada em UN foi recusada.
- **NÃO verificado:** a migração `0010` em PostgreSQL fora do CI; rejeitar, pedir correção, corrigir e cancelar pela tela (cobertos pelos testes da API); uso pela equipe no Cristal; relatórios (Etapa 7).

## Etapa 5.2: perdas e avarias: FEITA, sem escrita no ERP
**Decisão do dono (2026-11-08):** toda perda passa pela aprovação do gerente.

- **O que faz:** o menu passou a se chamar **Movimentos**, com as abas Consumo e Perdas (telas `MPI-PER-01` e `MPI-PER-02`). Registro por local, produto, quantidade, motivo (embalagem danificada, deterioração, vencimento, quebra/acidente, contaminação, perda operacional, outros), lote e validade opcionais e observação, obrigatória em Outros. Mesmo fluxo do consumo: aprovar, rejeitar, pedir correção, corrigir e cancelar. Migração `0011`.
- **Nada vai para o ERP:** `erp_status` fica `not_sent`; a perda é um registro classificado, não ajuste de inventário.
- **Decisões tomadas por falta de definição:** quem registra é o responsável; a segregação usa a mesma chave do consumo interno; operador registra perdas em qualquer local da própria loja; sem anexo de evidência (foto), porque ainda não há armazenamento de arquivos.
- **Verificado por execução:** `ruff` limpo; `pytest -q` com 265 aprovados e 16 ignorados (12 novos de perdas); migração com upgrade, check, downgrade e upgrade em SQLite; frontend com 57 testes e build. Quebradas de propósito e acusadas pelos testes: sem segregação, sem tenant, operador vendo tudo, decisão fora de "aguardando", correção por outra pessoa, Outros sem observação e perda já nascendo aprovada.
- **Na tela, em tamanho de celular, com dados fictícios:** Outros sem observação bloqueado; gerente registrou e não pôde aprovar; admin pediu correção; gerente corrigiu e reenviou; admin aprovou e cancelou; Voltar e troca de abas funcionaram.
- **NÃO verificado:** uso pela equipe no Cristal; evidência por foto; baixa no ERP, que depende de homologação.

## Etapa 5.3: devoluções e trocas com fornecedor: FEITA, sem escrita no ERP
- **O que faz:** aba **Devoluções** em Movimentos (telas `MPI-DEV-01` e `MPI-DEV-02`). Registro por local, produto, quantidade, fornecedor, motivo, modalidade (troca, crédito ou devolução sem reposição), recebimento ou NF de origem, lote, validade e previsões de coleta e reposição. Aprovação igual à de perdas. Migração `0012`.
- **Eventos distintos:** aprovar não tira a mercadoria; o gerente registra a **coleta** (saída). Sem reposição, a coleta conclui. Na troca, cada **reposição** aponta um recebimento finalizado, de outra nota, da mesma loja e do mesmo fornecedor, com o produto aceito; aceita reposição parcial e conclui ao completar. No crédito, ou em troca que não será completada, o gerente encerra com justificativa. Depois da coleta não há cancelamento.
- **Contra duplicidade:** a soma das devoluções não passa do recebido na nota de origem, e a soma das reposições não passa do aceito na nota usada nem do devolvido.
- **Nada vai para o ERP e nenhum documento fiscal é emitido:** `erp_status` fica `not_sent`.
- **Decisões tomadas por falta de definição (o dono pode mudar):** só gerente ou admin registra coleta e reposição; um produto por devolução; a segregação usa a mesma chave do consumo e das perdas; fornecedor é texto ou vem da nota de origem, sem cadastro próprio; sem anexo de evidência (foto), porque ainda não há armazenamento de arquivos.
- **Verificado por execução:** `ruff` limpo; `pytest -q` com 287 aprovados e 16 ignorados (22 novos); migração com upgrade, check, downgrade e upgrade em SQLite; frontend com testes e build. 20 regras quebradas de propósito e acusadas pelos testes (duas só depois de reforçar os testes).
- **Na tela, em tamanho de celular, com dados fictícios** (comandos enviados à página, porque a janela estava oculta; a aparência visual não foi vista em imagem): admin registrou e não pôde aprovar; gerente aprovou e registrou a coleta; sem nota disponível apareceu o caminho "Ir para Recebimentos"; com nota finalizada, reposição parcial de 0,5 de 2 KG, restando 1,5.
- **NÃO verificado:** a migração `0012` em PostgreSQL fora do CI; pedir correção, corrigir, encerrar com crédito e devolução sem reposição pela tela (cobertos pelos testes da API); uso pela equipe no Cristal; evidência por foto; movimento no ERP, que depende de homologação.

## Interface simplificada para quem não é da informática (2026-12-07, branch `redesign-interface-simples`)
**Pedido do dono:** o app estava confuso para a equipe, que é leiga em informática.

- **Tela Início nova (`MPI-INI-01`, em `/`):** saudação com o nome da pessoa e cinco atalhos grandes, com ícone, cor e frase do dia a dia:
  Contar estoque, Receber mercadoria, Consumo interno, Perdas e avarias e Devolver ao fornecedor. A lista de contagens saiu de `/` e foi para
  `/inventario`, mantendo o código `MPI-INV-01`.
- **"Aguardando você":** mostra o que espera a pessoa, com um toque até a lista já filtrada (`?mostrar=`). Gerente e admin veem aprovações,
  devoluções esperando coleta, contagens em revisão e recebimentos por finalizar; operador vê contagens abertas e recebimentos em andamento; todos
  (menos auditor) veem o que precisam corrigir. **Respeita a segregação:** quem registrou não vê o próprio registro como "para aprovar".
- **Menu de baixo reduzido** para Início, Configuração (só admin) e Minha conta. A aba "Movimentos" e as abas internas saíram: cada tipo é um atalho.
- **Toda tela** tem título claro, botão Voltar grande e uma frase dizendo para que serve. Filtros viraram botões à vista no lugar da lista suspensa;
  lista vazia explica o que fazer; enquanto um formulário está aberto, a lista some.
- **Sair** saiu do cabeçalho (toque sem querer) e foi para Minha conta, com o atalho "Não é Fulano? Toque aqui para sair" no Início, para aparelho compartilhado.
- **Letra e toque maiores:** texto base 17 px, campos e botões de 52 px, rótulos em negrito. "Sessão" virou "contagem" nos textos de tela.
- Cores só dos tokens da marca (`tokens.css` sem alteração).
- **Verificado por execução:** `npm test` (62 aprovados), `npm run build` com checagem de tipos. No navegador, em tamanho de celular, com o sistema local
  e dados fictícios: Início como gerente e como admin; perda registrada pelo gerente não aparece para ele como pendente, mas aparece para a admin; o atalho
  abre a lista já filtrada e o detalhe com Aprovar; criar contagem e abrir a tela de contar; Minha conta com Sair.
- **NÃO verificado:** celular real e app instalado; tela de operador e de auditor no navegador; tela de computador; recebimento, consumo e devolução
  abertos no navegador depois da mudança (mudaram só título, frase, filtros e vazio). `docs/ROTEIRO_EQUIPE.html` e `docs/ROTEIRO_TESTE_CELULAR.md`
  ainda descrevem os caminhos antigos.

## Próximo passo
1. O dono implanta seguindo "Colocar o Cristal em produção", em `docs/IMPLANTACAO.md`, e informa o resultado.
2. Corrigir o que aparecer na operação, incluindo os saldos ainda não conferidos e os pontos abertos de `docs/SYSORDEM_CONTRATOS.md`.
3. Adaptar `docs/ROTEIRO_EQUIPE.html` aos dados do Cristal e fazê-lo com a equipe, incluindo a validade depois das 21h em Brasília (ainda não conferida no servidor).
4. Transferências, que dependem de confirmar a representação no ERP. Sem escrita no ERP real.
5. **Módulo Escalas e Ponto** (pedido do dono em 2026-12-15), módulo isolado dentro do MercadoPilot: 6.1 base (**concluída**, ver
   "Etapa 6.1") → 6.2 validador e grade (**concluída**, ver "Etapa 6.2") → 6.3 motor OR-Tools e publicação (**concluída**, ver
   "Etapa 6.3") → 6.4 assiduidade e ponto (**concluída a parte que não depende de decisão do dono**, ver "Etapa 6.4") →
6.5 apuração, espelho, fechamento e indicadores (**concluída**, ver "Etapa 6.5") →
   **6.4b n8n e assistente de IA** (**software concluído**, ver "Etapa 6.4b"; a chave da IA agora é colada na tela, ver "Chave da
   IA pela tela"; faltam o dono colar a chave e importar os fluxos no n8n) → **perfis DP e Funcionário** (**concluídos**, ver "Etapa 6.4c") → **pedidos de ajuste**
   (**concluídos**, ver "Etapa 6.4d"; papéis diferentes por loja para a mesma pessoa ainda pendentes).
   Especificação: `docs/MODULO_ESCALAS_PONTO.md`; referência: `docs/ESCALAS_REFERENCIA_PRODUTO.md`.
6. **Módulo Contabilidade** (pedido do dono em 2026-12-15), celular e computador: 7.1 base (**concluída**, ver "Etapa 7.1") →
   7.2 folha no layout do Domínio (**por último**, decisão do dono em 2026-12-16: depois dos testes do app; o botão já existe,
   ver "Preparação para o teste"; aguarda o layout oficial, arquivo de exemplo, códigos e rubricas da contabilidade) → 7.3 painel completo (**concluído**, ver "Etapa 7.3").
   Especificação: `docs/MODULO_CONTABILIDADE.md`.
7. **Novo visual SysOrdem em todo o app** (pedido do dono em 2026-12-17; guia em `docs/PADRAO_VISUAL_SYSORDEM.md`), em 3 entregas:
   **entrega 1** base visual, menu lateral no computador e Configuração (**concluída**, ver "Novo visual: entrega 1") →
   entrega 2 Escalas e Equipe → entrega 3 estoque, recebimento, perdas, devoluções, ponto e contabilidade.

## Correção de vínculo que ainda não começou (2026-12-17)

No Cristal os 13 vínculos foram cadastrados com 44h e o dono decidiu 5x2 com **42h**. O sistema só aceitava vínculo novo com início
depois do atual, e todos começam em 18/12: a primeira semana ficaria errada.
- Agora, um vínculo aberto que **ainda não começou** (início depois de hoje, no fuso da loja) pode ser corrigido com a mesma data
  de início: os valores são trocados no lugar e a auditoria (`wf.contract.corrected`) guarda os valores antigos. Vínculo que já
  começou continua exigindo uma data nova (409), para não reescrever jornadas passadas.

### Verificado por execução
- Teste novo em `tests/test_workforce.py`; quebrado de propósito (permitir correção de vínculo já iniciado) e o teste falhou.
- `ruff check .` limpo; `pytest -q` completo antes do push.

### NÃO verificado
- (Feito depois da implantação de 4b95328: os 13 vínculos do Cristal foram trocados para 5x2 · 42h a partir de 18/12/2026 pela tela,
  mantendo o intervalo de cada pessoa; a lista da equipe mostra 42h para todas.)

## Turnos e calendário refeitos, com feriados automáticos (2026-12-17)

Pedido do dono: a tela ESC-01 estava "muito misturada"; queria visual mais moderno, feriados gerados sozinhos e menos digitação.
- **Feriados automáticos:** os 9 nacionais de data fixa aparecem sozinhos em qualquer ano, sem gravar nada (gerados pela regra na
  leitura). Paixão, Corpus Christi e Carnaval dependem de lei municipal/estadual ou são ponto facultativo: aparecem como **sugestões**
  com a data do ano calculada pela Páscoa (algoritmo de Meeus) e entram com um toque, repetindo todo ano. Feriado da cidade ou do
  estado é cadastrado uma vez com "Repetir todo ano". Feriados estaduais por UF **não** foram pré-cadastrados (evita inventar dados).
- **Nacional é lei:** não se dispensa nem para de repetir (409). Um feriado gravado e inativo no mesmo dia não esconde o nacional;
  o nacional gravado pelo antigo botão "Carregar nacionais", ao ser removido, volta a ser gerado. Assim ninguém dribla o bloqueio de
  trabalho em feriado sem convenção (Lei 10.101/2000, art. 6º-A). Os da loja podem ser dispensados só no ano ("Não vale em 2026").
- Escala e espelho de ponto usam os feriados efetivos e ativos (`active_holiday_names`), não só os gravados.
- Migração `0022`: colunas `rule` e `is_active` em `wf_holidays` (só acrescenta; nada é apagado ou transformado).
- **Tela nova:** painel de números (turnos, setores, feriados do ano, próximo feriado), seletor de partes (Turnos, Setores, Cobertura,
  Feriados, Saída antecipada), cartões de turno com barra de 24 h (trabalho e intervalo), feriados agrupados por mês, abas do módulo
  em barra com sublinhado. No novo turno, escolhida a entrada e a jornada, o sistema calcula a saída, o intervalo e o início do
  intervalo e gera o código (ex.: Abertura às 06:00 → A600); avisa se já existe turno igual. "Outro horário" libera a digitação.

### Verificado por execução
- `pytest -q`: 405 passaram, 16 ignorados (PostgreSQL); `ruff check .` limpo; `alembic upgrade head` + `check` + downgrade/upgrade.
- `npm test` 97 + 2 novos (código do turno); `npm run build` com checagem de tipos.
- Quebrados de propósito e restaurados: dispensar nacional (teste falhou) e feriado inativo escondendo o nacional (teste falhou).
- No navegador local (390 px e 1280 px): criar turno com cálculo automático, aceitar sugestão, cadastrar feriado da cidade,
  "Não vale em 2026" e "Voltar a valer".

### NÃO verificado
- Em produção, com os dados do Cristal: feriados já gravados pelo antigo botão aparecem como "nacional" sem a etiqueta "Automático".
- Feriados estaduais do Pará e o aniversário de Marabá precisam ser cadastrados pela loja (uma vez, com "Repetir todo ano").

## Correções do cadastro da loja no Cristal (2026-12-17)

Relato do dono: ao salvar o endereço da loja aparecia "Dados inválidos.", e o botão "Usar minha localização atual" não fazia nada.
- **Coordenada com muitas casas:** latitude e longitude coladas do mapa vinham com 15 casas, e o servidor só aceitava 6, recusando
  com a mensagem genérica. Agora o servidor e a tela arredondam para 6 casas (cerca de 10 cm). Texto que não é número continua recusado.
- **Cidade "6028":** no Cristal, o campo `municipio` de `GET /api/empresa/v1` veio como código, não como nome. Código não preenche
  mais a cidade; usa `nomeMunicipio` ou `cidade` se vierem com texto. Sem isso, a pessoa digita a cidade.
- **Localização bloqueada:** o cabeçalho `Permissions-Policy` do nginx tinha `geolocation=()`, que bloqueia a localização no app
  inteiro, inclusive a **marcação de ponto pelo celular**. O arquivo do repositório passou a `geolocation=(self)`. No servidor, o dono
  roda um comando uma vez (`docs/IMPLANTACAO.md`, "Liberar a localização no navegador"), porque a atualização automática não troca o nginx.
- **Verificado:** testes novos (coordenada de 15 casas aceita e arredondada, texto recusado; município em código ignorado, nome usado),
  cada um quebrado de propósito e pego; site no ar confirmado com `geolocation=()` antes da correção.
- **NÃO verificado:** o comando no servidor e a localização no celular depois dele; se o SysOrdem manda o nome da cidade em outro campo.

## Novo visual: entrega 1 (2026-12-17)

Pedido do dono: telas mais modernas e práticas, padrão único dos sistemas SysOrdem, também no computador; cadastro da loja
puxando os dados do SysOrdem ERP.

### Entregue
- **Moldura nova em todas as telas** (`Shell`): barra branca compacta e fixa (Voltar, ícone, título, subtítulo); a explicação
  saiu do cabeçalho verde e virou uma linha de dica. **Computador (≥ 1024 px):** menu lateral verde com os módulos do perfil,
  agrupados, e a pessoa logada com Sair; conteúdo até 1040 px. Lista única de módulos por perfil em `lib/menu.ts`, usada pela
  tela Início e pelo menu lateral.
- **Correção:** o menu de baixo marcava "Início" nas telas internas de Configuração; agora marca o grupo certo.
- **Peças mais leves:** campos e botões de 48 px, avisos com fundo claro, selos em tom claro, atalhos da Início com ícone num
  quadrado claro da cor do assunto (grade automática no computador).
- **Configuração (`CFG-01`):** quadro "N de M passos prontos" com barra e botão **Continuar** (abre o próximo que falta); selo
  Pronto/Falta/Opcional em cada passo (ERP, catálogo, lojas com endereço e localização, usuários; consumo e automação opcionais).
  Automação e IA (`CFG-02`) com os mesmos selos.
- **Dados da loja pelo ERP:** `GET /api/v1/stores/{id}/erp-data` (só administrador) lê `GET /api/empresa/v1` do SysOrdem
  (**só leitura**) e devolve nome fantasia, razão social, CNPJ, endereço (logradouro, número e complemento), bairro, cidade, UF,
  CEP e telefone. Os dados do responsável (CPF, endereço pessoal, e-mail) **não são lidos** do retorno. A tela mostra a ficha
  da loja; ao cadastrar uma loja sem dados, o formulário já chega preenchido pelo ERP ("Trazer do ERP" refaz). Nada é gravado sem
  **Salvar**. O nome da loja passou a ser editável (`PATCH /stores/{id}` com `name`; vazio é recusado, nulo é ignorado).
- Guia `docs/PADRAO_VISUAL_SYSORDEM.md` para os outros sistemas SysOrdem.

### Verificado por execução
- `pytest -q` (backend inteiro), `ruff check .`; testes novos em `tests/test_loja_dados_erp.py` (adaptador com HTTP simulado:
  só GET, endereço montado, CEP numérico com zero à esquerda, valores inválidos descartados, nada do responsável no resultado;
  rota só para admin, 404 para outra organização, erro do ERP vira mensagem clara, nada gravado; troca de nome).
- `npm test` com `lib/menu.test.ts` (Configuração só para admin, contabilidade só no painel, funcionário só com login ligado,
  menu = atalhos da Início, tela atual pelo prefixo), `tsc`, `npm run build`.
- Quebras de propósito, todas pegas: Configuração visível a todos; prefixo sem "/" ("/escalasx" marcava Escalas); razão social
  trocada pelo nome do responsável; rota aberta a qualquer perfil; CEP sem o zero da frente; nome nulo apagando o nome da loja.
- Navegador local (ERP simulado), 375 px e computador: Início, Configuração (progresso, Continuar abre Lojas, "Trazer do ERP"
  preenche nome, CNPJ e endereço), Automação e IA, menu lateral marcando a tela atual.
- Sem migração nova (só esquema de entrada).

### NÃO verificado
- Leitura da empresa no **SysOrdem real** (só com HTTP simulado no formato do Swagger): conferir no primeiro uso em produção.
- Celular de verdade; telas de Escalas, estoque, ponto e contabilidade no visual novo (entregas 2 e 3).

## Chave da IA pela tela (2026-12-16)

Pedido do dono em 2026-12-16: configurar a IA por uma página do próprio app, sem entrar no terminal do servidor.

### Entregue
- **Configuração › Automação e IA** (`CFG-02`), "Passo 1: chave da IA": o admin cola a chave da Anthropic e toca em **Salvar e
  testar**. O servidor confere a chave com a Anthropic (lista de modelos, sem gastar tokens), guarda **cifrada** no banco (Fernet,
  `ai_settings.api_key_encrypted`) e guarda só os 4 últimos caracteres para mostrar. A chave nunca volta para a tela nem para a
  auditoria (`ai.key.set` / `ai.key.removed`, sem detalhes). Dá para **trocar** e **remover**.
- A chave colada na tela vale antes da do arquivo de segredos do servidor (`ativar_ia.sh` continua funcionando como alternativa).
- Gerente e DP veem só se a IA está disponível; origem e final da chave só para o admin. Cada organização tem a sua chave.
- `implantar.sh` cria a `SECRETS_ENCRYPTION_KEY` se faltar (nunca troca uma existente).
- Migração 0021: só acrescenta 3 colunas que aceitam vazio em `ai_settings` (nada apagado nem transformado).
- Rotas: `PUT/DELETE /assistant/key` (só admin).

### Verificado
- 3 testes novos (`test_ia_chave_tela.py`) e o teste antigo da IA ajustado; 9 de 9 quebras de propósito pegas (gravar sem cifrar,
  não conferir, aceitar sem `sk-ant-`, servidor antes da tela, gerente vendo o final, gerente colando, remover sem apagar, chave
  na auditoria, IA usando a chave errada).
- Migração: subir, conferir, descer e subir de novo (SQLite).
- Conferência real com a Anthropic: uma chave inventada é recusada com a mensagem certa.
- Navegador local em tamanho de celular: passo a passo, campo escondido, aviso dentro do quadro.
- Lógica da criação da chave de cifragem ensaiada à parte (cria uma vez, não repete, gera chave Fernet válida).

### NÃO verificado
- Salvar uma chave **verdadeira** (depende do dono) e a tela "Chave instalada" com dados reais.
- A criação da chave de cifragem no servidor de produção: acontece na próxima implantação; confira que o `.env.producao` ganhou
  `SECRETS_ENCRYPTION_KEY` e guarde uma cópia fora do servidor.

## Preparação para o teste no celular, botão do Domínio e fluxos do n8n (2026-12-16)

Pedido do dono em 2026-12-16: deixar o botão do Domínio pronto (a 7.2 fica para depois dos testes), ligar a IA, sugerir o canal do
n8n e deixar tudo pronto para o teste real no celular.

### Entregue
- **Botão "Gerar arquivo do Domínio"** na entrega da folha (`CTB-03`), com a lista do que falta: layout oficial, ponto do mês fechado,
  código da empresa, código de cada pessoa e códigos das rubricas, cada um com o caminho até a tela que resolve (só para quem abre a
  tela). Rotas `GET/POST /accounting/deliveries/{id}/dominio`. **Nenhum arquivo é gerado**: enquanto o layout oficial não estiver
  instalado (`LAYOUT_DOMINIO_INSTALADO = False`), o botão responde dizendo o que falta. O formato não é inventado.
- Atalhos "Ir para..." dos avisos da contabilidade agora aparecem só para quem consegue abrir a tela de destino (antes, um gerente
  via "Ir para Códigos e acesso", tela só do administrador).
- **Fluxos do n8n** prontos para importar (`infra/n8n/`, com `LEIA-ME.md`): entrada pendente (Telegram, um aviso por pessoa por dia),
  escala publicada (Telegram) e folha pronta (e-mail noreply para a contabilidade), resumo da semana (e-mail, segunda às 7h). Só
  valores de exemplo (`COLOQUE_AQUI_...`); nenhuma chave no Git.
- **Roteiro do teste no celular** em produção: `docs/ROTEIRO_TESTE_PONTO.md` (preparar, funcionário, gestor/DP, o que anotar, depois).

### Verificado
- `pytest -q`: 391 passaram, 16 ignorados (Postgres só no CI); `ruff check .` limpo; 2 testes novos (`test_dominio_botao.py`).
- 8 de 8 quebras de propósito pegas (layout fingido, gerar sem conferir, ponto aberto, empresa, pessoas e rubricas sem código,
  contabilidade gerando, outra organização); 2 delas só depois de reforçar o teste.
- `npm test`: 91 passaram; tipos e build OK.
- A lógica dos nós de código do n8n rodada com dados fictícios (`node infra/n8n/testar_codigo.js`).
- Sem migração nesta etapa.

### NÃO verificado
- Os fluxos **não foram importados num n8n de verdade** (não há n8n aqui); confira na VPS seguindo `infra/n8n/LEIA-ME.md`.
- IA em produção: depende do dono gravar a chave no servidor (`ativar_ia.sh`).
- O teste real no celular é o próximo passo do dono.

## Etapa 7.3 — Contabilidade: painel completo (indicadores e tendência da folha): CONCLUÍDA (verificada em SQLite e no navegador local, 2026-12-16)

Pedido do dono em 2026-12-16 ("próximo passo"). A 7.2 (arquivo no layout do Domínio) continua por último, à espera dos materiais da
contabilidade.

### Entregue
- **Indicadores da folha** no painel (`CTB-01`), abaixo dos cartões por área, no celular e no computador:
  - quadros do mês: horas além do previsto (dia normal), em folga ou feriado, noturnas (com a hora reduzida), faltas (injustificadas,
    justificadas, em análise), atrasos registrados e saldo do período, com o número de pessoas;
  - selo do mês: "Ponto fechado (versão N)", "Parcial: ponto aberto" ou "Não começou";
  - **tendência de 6 meses** com a medida escolhida (além do previsto, folga ou feriado, noturno, faltas, atrasos), em barras com o
    número escrito ao lado; o mês parcial tem barra listrada e "(parcial)";
  - com mais de uma loja: "Todas as lojas" ou cada loja (quem é restrito a uma loja vê só a dela).
  - Endereço novo `GET /api/v1/accounting/indicators?month=AAAA-MM` (serviço `backend/app/services/accounting_indicators.py`), para
    administrador, gerente, auditor, DP e Contabilidade.
- **De onde vêm os números:** mês com o ponto fechado usa a versão fechada (os mesmos números da planilha entregue); o mês escolhido,
  se aberto, é apurado na hora e marcado como parcial; meses anteriores sem fechamento aparecem como "ponto não fechado", sem número
  (não se mistura parcial com fechado na tendência). Só quantidades: nenhuma pessoa é nomeada e não há valores em dinheiro.
- **Bloqueios com caminho:** dias para decidir e pedidos de ajuste esperando decisão aparecem no painel com "Ir para Ocorrências" /
  "Ir para Pedidos de ajuste" (o perfil Contabilidade vê o aviso sem o botão, porque não entra no ponto). Na entrega, pedidos pendentes
  viram aviso com o mesmo caminho.
- **Regra nova no fechamento do ponto:** o mês não fecha enquanto houver pedido de ajuste das pessoas esperando decisão (antes o pedido
  podia ficar preso num mês fechado).

### Verificado por execução (Windows, Python 3.13, SQLite)
- `ruff check .` limpo; `pytest -q`: 389 passaram, 16 ignorados (PostgreSQL, no CI); 2 testes novos em `tests/test_painel_folha.py` (pedido pendente trava o
  fechamento e aparece com caminho na entrega e no painel; mês aberto parcial com pendências; tendência de 6 meses sem número nos não
  fechados; depois de fechar, números iguais aos do fechamento do ponto e total da organização somando as lojas; nenhum nome na resposta;
  perfis, loja restrita, outra organização, mês que não começou e mês atual por padrão).
- Sem migração nesta etapa (só leitura de tabelas existentes).
- Quebra proposital (13), cada uma derrubou pelo menos um teste e foi restaurada: loja restrita, outra organização, versão fechada,
  parcial na tendência, mês não iniciado, 6 meses, total da organização, pessoas com dia para decidir, contagem de pedidos, trava do
  fechamento, só pedidos pendentes, aviso na entrega, operador sem acesso. Duas passavam na primeira rodada (total e pessoas com
  pendência): testes reforçados.
- Frontend: `npm test` (90 testes), `npx tsc --noEmit` e `npm run build` sem erro.
- Navegador local (dados fictícios), DP no computador e no celular (375 px, sem rolagem lateral): quadros de 12/2026 como parcial,
  aviso com "Ir para Ocorrências", tendência com 11/2026 fechado, 12/2026 parcial e os meses anteriores como "ponto não fechado".
  Sem erros no console nessa tela.

### NÃO verificado
- PostgreSQL (roda no CI), produção e celular real; visão "Todas as lojas" com duas lojas com ponto no navegador (coberta só pela regra
  de soma no teste do app); o perfil Contabilidade no navegador (coberto pelos testes da API).

### Decisões e limites
- "Além do previsto" e "em folga ou feriado" são as horas apuradas no ponto; qual rubrica (50%, 100%...) cada uma vira no Domínio é
  definido nos códigos com a contabilidade (7.2). O painel não chama nenhuma delas de "50%" ou "100%".
- Saldo do período aparece nos quadros, mas não na tendência (barras com valores negativos ficam para quando houver banco de horas).

## Etapa 6.4d — Pedidos de ajuste do ponto: CONCLUÍDA (verificada em SQLite e no navegador local, 2026-12-16)

Pedido do dono em 2026-12-16 ("próximo passo"): item "funcionário (própria escala, próprio ponto, **pedidos de ajuste**)" de
`docs/MODULO_ESCALAS_PONTO.md`.

### Entregue
- Tabela nova (migração 0020, **só cria tabela**; não apaga nem transforma dados): pedidos de ajuste (`wf_adjustment_requests`).
  Serviço `backend/app/services/workforce_adjustments.py`.
- A própria pessoa (qualquer perfil ligado a uma pessoa da equipe) pede, pelo celular, em **Pedidos de ajuste** (`PON-08`,
  `/ponto/ajustes`):
  - **corrigir marcação**: qual marcação (entrada, intervalo, volta, saída) e o horário certo, inclusive depois da meia-noite;
  - **justificar falta**: só o motivo.
  - Só dias que já chegaram, de até 45 dias atrás, com turno publicado ou marcação, e com o mês do ponto aberto. Motivo obrigatório
    (pelo menos 5 letras). Reenvio do mesmo pedido não duplica; um pedido igual ainda esperando decisão é recusado.
  - A pessoa acompanha a situação (esperando decisão, aprovado, recusado com a resposta, cancelado) e pode cancelar enquanto espera.
  - Atalhos: "Pedir ajuste" na tela Marcar ponto, "Pedir ajuste deste dia" nos dias para decidir ou com falta do Meu espelho, e
    "Meus pedidos de ajuste" no fim do Meu espelho.
- O gestor, o DP ou o administrador vê os pedidos em **Ocorrências** (`PON-03`), no bloco "Pedidos das pessoas", da loja escolhida:
  - **Aprovar** registra a decisão em Ocorrências em nome de quem aprovou (correção de ponto ou falta justificada), com o motivo da
    pessoa, passando pelas mesmas conferências de uma decisão feita à mão. A marcação recebida **nunca muda**.
  - **Recusar** exige uma resposta, que a pessoa vê.
  - **Ninguém decide o próprio pedido** (um gerente ligado à equipe pede, outra pessoa decide). O auditor vê e não decide.
  - Mês fechado: não aceita pedido novo nem decisão; reabrir o mês continua sendo do administrador ou do DP, com motivo.
- Isolamento: pedidos de outra organização ou de outra loja (para quem é restrito a uma loja) respondem 404; a lista só traz as lojas
  que a pessoa acessa.
- Auditoria registra pedido, cancelamento e decisão **sem o texto do motivo** (pode ter dado de saúde).
- Campos de texto longo (motivo, justificativa) passaram a usar a mesma fonte e borda dos outros campos em todo o app.

### Verificado por execução (Windows, Python 3.13, SQLite)
- `ruff check .` limpo; `pytest -q`: 387 passaram, 16 ignorados (PostgreSQL, no CI); 5 testes novos em `tests/test_ajustes.py` (aprovação vira decisão sem mudar a
  marcação e liga o pedido à decisão, idempotência e pedido repetido, falta justificada recusada e aprovada, regras de dia futuro,
  folga, prazo, horário, motivo e mês fechado, ninguém decide o próprio pedido, cancelamento, isolamento por loja e organização,
  perfis Funcionário, operador e auditor, auditoria sem o motivo).
- Migração 0020: `alembic upgrade head`, `alembic check` sem diferenças, downgrade para 0019 e upgrade de novo.
- Quebra proposital, cada uma derrubou pelo menos um teste e foi restaurada (22): decidir o próprio pedido, aprovar sem ligar à decisão,
  aprovar sem passar pela decisão, recusa sem resposta, dia futuro, dia sem turno, prazo de 45 dias, mês fechado no pedido e na decisão,
  pedido repetido, idempotência, decidir de outra loja e de outra organização, lista de outra loja e de outra organização, cancelar
  pedido de outro, cancelar decidido, decidir de novo, auditor decidindo, motivo na auditoria, lista para qualquer perfil, auditor
  no endereço de decisão. Três passavam na primeira rodada (ligação com a decisão e recusa de outra loja ou organização): testes reforçados.
- Frontend: `npm test` (88 testes), `npx tsc --noEmit` e `npm run build` sem erro.
- Navegador local (dados fictícios): Funcionário no celular (375 px, sem rolagem lateral) pediu a correção da entrada, viu "Esperando
  decisão" e os atalhos no Meu espelho e no Marcar ponto; DP no computador viu o pedido em Ocorrências, aprovou, e a pendência
  "sem marcação de entrada" deu lugar à decisão registrada. Sem erros no console nessas telas.

### NÃO verificado
- PostgreSQL (roda no CI), celular real e uso real em produção.

### Decisões e limites
- Aprovar não permite editar o horário pedido: se estiver errado, recuse com a resposta e a pessoa pede de novo, ou o gestor registra a
  decisão à mão em Ocorrências.
- Sem aviso automático ao gestor (n8n) quando chega pedido: o bloco aparece em Ocorrências; um aviso pode entrar junto com os fluxos do
  n8n, quando o dono escolher o canal.

## Etapa 6.4c — Perfis DP e Funcionário: CONCLUÍDA (verificada em SQLite e no navegador local, 2026-12-16)

Pedido do dono em 2026-12-16 ("sim, comece os perfis DP e Funcionário").

### Entregue
- Dois papéis novos na coluna de papel do usuário (valores novos, **sem mudar o banco**: nenhuma migração):
  - **Departamento Pessoal (DP)** (`hr`): Escalas e Ponto inteiro (equipe, turnos, grade, publicação, Hoje, ocorrências, espelho,
    fechamento, indicadores), mais regras trabalhistas, ligar login à pessoa da equipe e reabrir o mês do ponto (antes só o
    administrador); Contabilidade como o gerente; assistente de IA (sem configurá-lo). **Não vê o estoque**, usuários, ERP nem
    Configuração. Com uma loja escolhida, vale só nela (inclusive regras da loja; regra da organização inteira não).
  - **Funcionário** (`employee`): só "Marcar ponto", "Minha escala" e "Meu espelho". Todas as outras rotas respondem 403 e o app leva
    qualquer outro endereço para o Início. Sem login ligado à ficha, o Início explica que o DP ou o administrador precisa ligar.
- Estoque passou a negar por padrão: as rotas de contagem, recebimento, consumo, perdas, devoluções, locais, catálogo e ERP só aceitam
  administrador, gerente, operador e auditor.
- **Mudar papel e loja** de um usuário existente (Configuração › Usuários › "Mudar papel"), para transformar um login atual em DP ou
  Funcionário sem criar outro. O administrador não muda o próprio papel nem a própria loja; auditoria guarda o papel antes e depois.
- Ligar login à pessoa (Escalas › Equipe › pessoa › Acesso ao app): lista nova `GET /api/v1/workforce/linkable-users` (administrador e
  DP), só logins ativos da organização, sem os da Contabilidade e, para quem é restrito a uma loja, só os logins dessa loja; login já
  ligado a outra pessoa aparece desabilitado. O servidor repete a mesma conferência ao salvar.
- Início por papel: DP vê "Ponto de hoje", "Ocorrências", "Fechamento do mês", "Escalas e equipe" e "Contabilidade" (sem os atalhos e o
  quadro "Aguardando você" do estoque); Funcionário vê "Marcar ponto", "Minha escala" e "Meu espelho".
- Configuração › Usuários mostra, ao escolher o papel, o que ele pode fazer em uma frase.
- Corrigido junto: no "Meu espelho", o aviso de dias para decidir mostrava "Ir para Ocorrências" também para quem não abre essa tela
  (operador e Funcionário); agora mostra o link só para quem pode e, para os outros, explica que o gestor ou o DP decide.

### Verificado por execução (Windows, Python 3.13, SQLite)
- `ruff check .` limpo; `pytest -q`: 382 aprovados, 16 ignorados (corridas do PostgreSQL); 4 testes novos em `tests/test_perfis.py`
  (Funcionário só nas rotas da própria pessoa e marcando o próprio ponto; DP lendo e gravando escalas, regras e ligação de login só na
  própria loja, com Contabilidade e assistente, sem estoque, usuários, cadastro de loja nem configuração da IA; perfis antigos iguais;
  mudar papel e loja com as travas). `alembic check` sem diferenças (nenhuma migração nova).
- Quebra proposital (17), cada uma derrubou pelo menos um teste e foi restaurada: estoque aberto a todos, Funcionário nas lojas,
  Funcionário lendo a equipe, DP sem regras, gerente ligando login, login de outra loja, login da Contabilidade, login de outra
  organização (passava na primeira rodada: teste reforçado), DP sem Contabilidade, DP sem assistente, DP configurando a IA, lojas sem
  bloqueio, DP sem gravar na escala (passava na primeira rodada: teste reforçado), admin mudando o próprio papel, loja de outra
  organização, omitir a loja zerando a loja, papel sem auditoria.
- Frontend: `npm test` (86, 3 novos das regras de papel) e `npm run build`. Navegador local (dados fictícios), sem erro no console:
  como admin, "Mudar papel" de um operador para Funcionário e para a Loja Centro e criação de um DP restrito à Loja Centro; como DP,
  Início sem estoque, endereço de estoque levado ao Início, ligação do Funcionário a uma pessoa (só logins da própria loja na lista e
  sem o atalho para Configuração), regras com "Trocar valor", painel da Contabilidade; como Funcionário no celular (375 px, sem rolagem
  lateral), Início com os três atalhos e só "Início" e "Minha conta" no menu, endereço da equipe levado ao Início, ponto e espelho.

### NÃO verificado
- PostgreSQL (roda no CI) e produção; celular de verdade.

### Decisões e limites
- **Perfil por loja com papéis diferentes** (a mesma pessoa gestora numa loja e funcionária em outra, item 4 de
  `docs/MODULO_ESCALAS_PONTO.md`) **não foi feito**: continua um papel por login, com loja opcional. Fica para quando houver mais de
  uma loja com equipes diferentes.
- "Pedidos de ajuste" do Funcionário: feitos depois, na etapa 6.4d.

## Etapa 6.4b — n8n e assistente de IA: CONCLUÍDA A PARTE DE SOFTWARE (verificada em SQLite e no navegador local, 2026-12-16)

Pedido do dono em 2026-12-16 ("faça" o n8n e a IA; a 7.2 do Domínio fica por último). Perfis por loja (DP, Funcionário) continuam
pendentes (ver "Próximo passo").

### Entregue
- Tabelas novas (migração 0019, só cria tabelas): `ai_settings`, `ai_usage`, `service_keys`, `automation_settings`, `automation_events`.
- **Assistente de IA** (`backend/app/services/assistant.py`, SDK oficial `anthropic` 2.21.0, modelo `claude-opus-5-5`, pensamento
  adaptativo, esforço baixo e substituto automático da própria API se o modelo recusar por política):
  - "Explicar com IA" na grade da escala (`ESC-04`): explica os conflitos e as faixas descobertas do validador, com sugestão de
    ajuste. Não muda a grade; o aviso diz que a sugestão precisa ser feita e conferida pelo validador. Sem conflito, não chama a IA.
  - "Resumo com IA" nos Indicadores (`PON-06`): só com os números; período sem dados não chama a IA.
  - **Nenhum nome sai do servidor**: as pessoas vão como "Pessoa 1", "Pessoa 2"... e os nomes voltam só na tela.
  - Desligado por padrão. Funciona só com a chave no servidor (`ANTHROPIC_API_KEY` no `.env.producao`, gravada por
    `infra/deploy/ativar_ia.sh` sem aparecer na tela), o assistente ligado pelo admin e o **limite de gasto do mês** acima do gasto.
  - Cada chamada grava tokens e custo estimado (preço por modelo; modelo desconhecido usa o maior preço), nunca o texto. Auditoria
    sem texto. Admin e gerente usam; só o admin configura.
- **n8n** (`backend/app/services/automation.py`): chave de serviço por organização (aparece uma vez; o banco guarda só o SHA-256;
  pode ser revogada), enviada no cabeçalho `X-Chave-Servico`, só para leitura:
  - `GET /api/v1/automation/events?after=N`: fila de avisos em ordem (escala publicada ou corrigida; entrega da folha pronta para a
    contabilidade), sem dados pessoais. Só entra aviso com a automação ligada.
  - `GET /api/v1/automation/pending-entries`: quem ainda não marcou a entrada (nome, setor e turno, para o gestor).
  - `GET /api/v1/automation/weekly-summary`: números da semana anterior por loja.
  - Cada automação nasce desligada; desligada, o endereço responde 409. Nada é enviado pelo MercadoPilot.
- Tela **Automação e IA** (`CFG-02`, `/configuracao/automacao`, só admin), com atalho em Configuração. Passo a passo para o servidor
  e o n8n em `docs/IMPLANTACAO.md`, "Assistente de IA e avisos pelo n8n".

### Verificado por execução (Windows, Python 3.13, SQLite)
- `ruff check .` limpo; `pytest -q`: 378 aprovados, 16 ignorados (corridas do PostgreSQL); 10 testes novos em `tests/test_assistant_automation.py` (desligado por padrão e só
  admin configura; explicação sem nomes, com nomes de volta na tela, limite do mês, uso e auditoria sem texto, isolamento e perfis;
  recusa da IA; escala sem conflito não chama a IA; resumo só com números; pedido montado para a API com cliente falso; chave de
  serviço, revogação e permissões; aviso de escala publicada só com a automação ligada e só para a própria organização; entradas
  pendentes e resumo semanal; aviso de entrega pronta). **Nenhum teste chama a API da IA.**
- Migração 0019: upgrade, `alembic check` sem diferenças, downgrade para 0018 e upgrade de novo.
- Quebra proposital (20), cada uma derrubou pelo menos um teste e foi restaurada: assistente desligado, limite do mês, nome saindo do
  servidor, nomes de volta na tela, uso gravado, sem conflito não chama, recusa, preço, substituto no pedido, aviso só com automação
  ligada, avisos por organização (passava na primeira rodada: teste reforçado com a automação ligada também na outra organização),
  avisos só dos tipos ligados, chave revogada, chave só como resumo, entradas pendentes e resumo exigem automação ligada, configuração
  e chave só do admin, aviso de escala publicada, aviso de entrega pronta.
- `ativar_ia.sh` ensaiado numa pasta temporária: recusa texto que não é chave, troca a chave antiga, `--remover` apaga só essa linha.
- Frontend: `npm test` (83) e `npm run build`. Navegador local (dados fictícios), computador e celular (375 px, sem rolagem lateral):
  Automação e IA abre sem a chave e explica o que falta; assistente ligado com limite de US$ 10; chave do n8n criada e mostrada uma
  vez; leitura com a chave (200), sem chave (401) e automação desligada (409); na grade, "Explicar com IA" mostra o motivo e o caminho.

### NÃO verificado
- **Chamada real à API da IA** (não há chave; nenhum teste gasta crédito): qualidade da explicação, tempo de resposta, custo real e
  o substituto automático da API. Ao instalar a chave, testar uma explicação e conferir o custo no Console da Anthropic.
- Fluxos no n8n (nenhum foi montado), canal de mensagem (e-mail ou WhatsApp) e se o n8n roda na mesma VPS; PostgreSQL (CI) e produção.

### Decisões e limites
- A IA não lê a convenção coletiva nem propõe regras ainda (não há convenção); sugestões são só texto, sem botão de aplicar.
- "Gerar o rascunho do mês" e "lembrar o gestor de publicar" pelo n8n ficam para depois de o dono escolher o canal.

## Etapa 7.1 — Contabilidade: base (competências, entregas, arquivos, pendências, códigos e perfil): CONCLUÍDA (verificada em SQLite e no navegador local, 2026-12-16)

### Entregue
- Tabelas novas (migração 0018, só cria tabelas): competências (`ac_periods`), entregas por área e loja (`ac_deliveries`), linha do tempo
  da entrega (`ac_delivery_events`), arquivos versionados (`ac_files`), downloads (`ac_downloads`), pendências e mensagens
  (`ac_issues`, `ac_issue_messages`), códigos do Domínio (`ac_mappings`) e prazo por área (`ac_area_settings`).
  Serviço `backend/app/services/accounting.py`; rotas em `/api/v1/accounting/...`.
- **Perfil Contabilidade** (`accountant`, valor novo na coluna de papel, sem mudar o banco): vê só o módulo (painel, competências,
  entregas, arquivos e pendências); todas as outras rotas da API respondem 403 e o app leva qualquer endereço para o painel. Com uma loja
  escolhida no login, vê só as entregas dessa loja. O admin cria o login em Configuração › Usuários.
- **Competência** (`CTB-02`, `/contabilidade/competencias/:mes`): admin ou gerente abre o mês (só mês já começado); cria uma entrega de
  Folha por loja ativa; abrir de novo inclui lojas novas sem duplicar. O admin fecha só com todas as entregas confirmadas e sem pendência
  aberta; fechada, nada muda; reabrir pede motivo.
- **Entrega** (`CTB-03`, `/contabilidade/entregas/:id`): em preparação → em conferência → pronta → baixada → confirmada.
  - Arquivo desta etapa: a planilha de conferência do ponto (CSV), gerada a partir do fechamento do mês (6.5). Nunca sobrescrito: gerar de
    novo cria outra versão com assinatura SHA-256 (conteúdo igual não cria versão), com origem ("Fechamento do ponto de 11/2026,
    versão 1"), quem gerou e quem baixou.
  - "Pronta" (admin ou gerente) exige o ponto do mês fechado, a planilha gerada desse fechamento e nenhuma pendência aberta; o ponto
    fechado de novo pede nova versão. Pronta, o arquivo fica congelado.
  - A contabilidade baixa (a entrega passa a "baixada"), confirma ou abre pendência; pendência numa entrega pronta ou baixada a devolve para
    conferência. Só o admin reabre uma entrega (com motivo; aviso de excluir os lançamentos no Domínio antes de importar de novo).
- **Painel** (`CTB-01`, `/contabilidade`): competência com situação, cartões por área (Folha ativa; Fiscal e Contábil "Em breve", sem
  botão), prazo em palavras, pendências abertas, o que falta resolver com o caminho até onde se resolve (ex.: "Ir para Fechamento do
  ponto"), últimos arquivos e competências. Celular: cartões empilhados; computador: três cartões lado a lado e duas colunas.
- **Códigos e acesso** (`CTB-04`, `/contabilidade/codigos`, só admin): código da empresa por loja, de cada empregado e das 8 rubricas
  (hora extra 50% e 100%, noturno, faltas em dias e em horas, atrasos, DSR, abonos) com a unidade; prazo da folha (dia 1 a 28, do mês ou
  do seguinte, aplicado às entregas abertas); lista dos logins da contabilidade. Falta de código aparece como aviso na entrega.
- Atalho "Contabilidade" no Início para admin, gerente e auditor. Auditoria de cada mudança, sem dados pessoais. Só quantidades.
- Corrigido junto: ao baixar pelo navegador, a planilha mantém a marca UTF-8 (sem ela o Excel mostra os acentos errados).

### Verificado por execução (Windows, Python 3.13, SQLite)
- `ruff check .` limpo; `pytest -q`: 368 passaram, 16 ignorados (PostgreSQL, no CI); 5 testes novos em `tests/test_accounting.py` (competência e entregas por loja,
  idempotência, mês futuro, isolamento entre organizações; ciclo completo com versões, downloads, pendência, reabertura e nova versão;
  fechamento e trava da competência; perfil Contabilidade fora das outras telas e limitado à loja liberada; auditor só lê; códigos, prazos
  e painel).
- Migração 0018: upgrade, `alembic check` sem diferenças, downgrade para 0017 e upgrade de novo.
- Quebra proposital (19), cada uma derrubou pelo menos um teste e foi restaurada: organização e loja da entrega, lista por loja, bloqueio do
  perfil nas outras rotas, ponto fechado para "pronta" e para gerar, planilha desatualizada, pendência bloqueando "pronta" e a confirmação
  (esta passava na primeira rodada, porque a API já devolve a entrega: teste reforçado com a pendência gravada direto no banco), competência
  fechada, fechar só com tudo confirmado, contabilidade não marca "pronta", só admin reabre, arquivo congelado, nova versão só se mudou,
  motivo obrigatório, download marca "baixada", pendência devolve para conferência, código de outra organização.
- Frontend: `npm test` (80) e `npm run build`. Navegador local (dados fictícios), celular e computador, sem erro no console: prazo e
  códigos salvos, login de Contabilidade criado na Configuração, competência aberta, ponto de 11/2026 fechado pelo caminho indicado,
  planilha gerada (versão 1), entrega marcada como pronta; como Contabilidade: painel, endereço de outra tela levado ao painel, download
  (com a marca UTF-8, entrega "baixada" e "Baixada por…") e pendência que devolveu a entrega para conferência. Ajustes depois de ver no
  navegador: prazo aparece antes de abrir a competência, "Gerar" só aparece com o ponto fechado, prazo novo sugere o mês seguinte.

### NÃO verificado
- PostgreSQL (roda no CI) e produção; abrir a planilha baixada no Excel; confirmar e reabrir a entrega e fechar a competência pelo navegador
  (cobertos pelos testes da API).

### Decisões e limites
- Competência é da organização; entrega é por área e loja. O código do empregado no Domínio fica no de-para (o "código na folha" da equipe
  aparece só como sugestão).
- O arquivo no layout do Domínio é a etapa 7.2 e depende dos materiais da contabilidade (seção 6 de `docs/MODULO_CONTABILIDADE.md`).
  Indicadores e tendência da folha no painel são a 7.3.

## Etapa 6.5 — Ponto: apuração, espelho, fechamento do mês e indicadores: CONCLUÍDA (verificada em SQLite e no navegador local, 2026-12-16)

### Entregue
- Serviço `backend/app/services/workforce_timesheet.py`; tabela `wf_month_closings` (migração 0017, só cria tabela).
- **Apuração** dia a dia, só em quantidades: previsto, trabalhado, além do previsto em dia normal, horas em folga ou feriado (separadas,
  para a contabilidade aplicar 50%/100% conforme contrato e convenção), noturno de 22h a 5h com o equivalente em hora reduzida (CLT
  art. 73), a menos que o previsto, saldo do período, faltas por tipo e atrasos. Vale o horário corrigido pelo gestor. Tolerância da
  CLT art. 58 § 1º (até a tolerância por marcação e o dobro no dia; passou, conta tudo). Sem marcação de intervalo, vale o previsto
  (pré-assinalado), com aviso. Alerta de mais de 2h além do previsto no dia (art. 59) e de marcação fora do raio.
- Dia com marcação faltando ou entrada sem decisão fica **fora** das horas e conta como pendência; dia sem escala publicada aparece como
  "Sem escala" (não como folga) e não entra na cobertura nem na pontualidade.
- **Espelho** (`PON-04`, `/escalas/espelho`) para o gestor e **Meu espelho** (`PON-07`, `/ponto/espelho`) para a própria pessoa.
- **Fechamento do mês** (`PON-05`, `/escalas/fechamento`): totais da loja e por pessoa; só fecha depois do fim do mês e sem pendências;
  grava a fotografia dos totais com assinatura SHA-256; planilha CSV de conferência (`;`, horas em H:MM) só do mês fechado. Com o mês
  fechado são recusadas decisões, coberturas e correções de escala daqueles dias. Reabrir: só admin, com motivo; fechar de novo gera
  nova versão e a anterior fica no histórico. Auditoria sem dados pessoais.
- **Indicadores** (`PON-06`, `/escalas/indicadores`), com fórmula, numerador e denominador à vista: cobertura mínima planejada e
  realizada (limitada à demanda da faixa; excesso não compensa falta), pontualidade, minutos descobertos, faltas por tipo, pendências,
  coberturas e horas; por setor. Sem base: "Sem dados".

### Verificado por execução (Windows, Python 3.13, SQLite)
- `ruff check .` limpo; `pytest -q`: 363 passaram, 16 ignorados (PostgreSQL, no CI); 4 testes novos em `tests/test_workforce_timesheet.py`
  (espelho com tolerância, extras, noturno com saída depois da meia-noite, folga, intervalo pré-assinalado, correção, faltas e totais;
  fechamento com bloqueios, idempotência, trava do mês, CSV, reabertura e nova versão; indicadores e "Sem dados"; isolamento e permissões).
- Migração 0017: upgrade, `alembic check` sem diferenças, downgrade para 0016 e upgrade de novo.
- Quebra proposital (18), cada uma derrubou pelo menos um teste e foi restaurada: tolerância, faixa noturna (passava na primeira rodada:
  teste reforçado com jornada que cruza a meia-noite), folga separada, jornada incompleta, pendência e fim do mês bloqueando o fechamento,
  decisão e correção de escala em mês fechado, idempotência, reabrir só admin, "Sem dados", pontualidade, intervalo pré-assinalado, falta
  sem horas, CSV só do mês fechado, pessoa de outra loja, fechar duas vezes, nova versão.
- Frontend: `npm test` (75) e `npm run build`. Navegador local (dados fictícios), celular e computador: Fechamento, Espelho, Indicadores
  e Meu espelho abriram sem erro no console. Ajustes feitos depois de ver no navegador: dia sem escala deixou de aparecer como "Folga" e
  folgas futuras voltaram a aparecer.

### NÃO verificado
- PostgreSQL (roda no CI) e produção; fechar, reabrir e baixar o CSV pelo navegador (cobertos pelos testes da API; o cadastro local não
  tem mês encerrado); abrir o CSV no Excel; desempenho com as 14 pessoas reais (a apuração recalcula o mês a cada abertura).

### Decisões e limites
- Percentuais (50%/100%), DSR, descontos e banco de horas são da contabilidade; o saldo é só trabalhado − previsto do período.
- Prorrogação do noturno depois das 5h (Súmula 60 do TST) e o tempo até a substituição ainda não entram nos números.
- O arquivo no layout do Domínio é a etapa 7.2 e depende dos materiais pedidos à contabilidade.

## Etapa 6.4 — Ponto: marcação pelo celular, tela Hoje, ocorrências e cobertura: CONCLUÍDA (verificada em SQLite e no navegador local, 2026-12-15)

### Entregue
- Tabelas novas (migração 0016, só cria tabelas): marcações (`wf_punches`), decisões do gestor (`wf_occurrences`) e coberturas
  combinadas (`wf_substitutions`). Serviço `backend/app/services/workforce_attendance.py`.
- Marcação (`PON-01`, `/ponto`): a própria pessoa marca entrada, saída para o intervalo, volta e saída, na ordem; a hora é a do servidor;
  sem internet não marca (a tela explica); reenvio do mesmo pedido não duplica; marcação nunca é alterada nem apagada. Saída depois da
  meia-noite fica na jornada que começou. Localização opcional: só a distância até a loja e a situação (na loja, fora do raio, sem
  localização) ficam gravadas, nunca as coordenadas da pessoa. Atalho "Marcar ponto" no Início para quem está ligado à equipe.
- Tela Hoje (`PON-02`, `/escalas/hoje`): equipe do dia com a situação de cada pessoa (aguardando, entrada pendente, trabalhando, no
  intervalo, saiu, falta decidida), marcações e decisões; faixas abaixo do mínimo considerando quem realmente está (entrada pendente e
  falta não contam; coberturas registradas contam); "Buscar cobertura" em cada faixa de hoje em diante.
- Buscar cobertura: primeiro quem está na loja em outro setor e pode ir sem descobrir o próprio setor (se descobrir, aparece "Não pode"
  com o motivo); depois quem está de folga, conferido pelo validador da escala (dias do regime, domingo, descanso, feriado...), com as
  horas adicionais informadas. Registrar exige confirmar que a pessoa aceitou, refaz a conferência no servidor e recusa se não houver
  falta naquele horário. A escala publicada não muda.
- Ocorrências (`PON-03`, `/escalas/ocorrencias`): marcações para conferir (sem entrada depois da tolerância, entrada depois do início,
  saída antes do fim, com a tolerância da regra "Tolerância por marcação", CLT art. 58 § 1º) e decisões do gestor: atraso, saída
  antecipada, falta em análise, justificada (exige justificativa) ou injustificada, correção de ponto (vale o horário corrigido; a
  marcação recebida fica como chegou) e sem ocorrência. Mudar uma decisão guarda a anterior ("Alterar decisão"). Nada é classificado
  sozinho e nada vai para a folha.

### Verificado por execução (Windows, Python 3.13, SQLite)
- `ruff check .` limpo; `pytest -q`: 359 passaram, 16 ignorados (PostgreSQL, no CI); 7 testes novos em
  `tests/test_workforce_attendance.py` (ordem e idempotência da marcação, hora do servidor,
  raio da loja sem guardar coordenadas, jornada depois da meia-noite, entrada pendente que vira pendência e some com a sincronização
  repetida sem duplicar nem criar falta, decisões com histórico e correção de ponto, falta tirando a pessoa da cobertura, cobertura
  recusada por descobrir outro setor e por regra da escala, cobertura registrada, isolamento e permissões).
- Migração 0016: `alembic upgrade head`, `alembic check` sem diferenças, downgrade para 0015 e upgrade de novo.
- Quebra proposital, cada uma derrubou pelo menos um teste e foi restaurada (17): ordem das marcações, idempotência, raio da loja,
  tolerância da entrada, ausente fora da cobertura, remanejar que descobre outro setor, validador na chamada de folga, aceite da pessoa,
  cobertura sem falta (passava sem teste na primeira rodada: teste reforçado), decisão duplicada, decisão de dia futuro, pessoa de
  outra loja, acesso à loja na tela Hoje, jornada depois da meia-noite, correção de ponto, justificativa obrigatória, cobertura de dia passado.
- Frontend: `npm test` (74 testes) e `npm run build` sem erro.
- Navegador local (dados fictícios), celular: "Marcar ponto" mostrou a jornada e marcou a entrada (depois ofereceu intervalo e saída);
  Hoje mostrou as faixas em risco e a busca de cobertura; Ocorrências abriu com o período da semana; Hoje também em tamanho de computador,
  sem erro no console. No navegador, um dia sem escala publicada mostrava faixas em risco com "Buscar cobertura" que não funcionaria:
  corrigido (sem escala publicada, nenhuma faixa é mostrada) e coberto por teste.

### NÃO verificado
- PostgreSQL (roda no CI depois do push) e o servidor de produção.
- Marcação num celular real (permissão de localização, GPS, internet instável) e com a loja com coordenadas no navegador (só nos testes).
- No navegador: registrar decisão e cobertura de fato (cobertos pelos testes da API; o cadastro local tem uma pessoa só).
- Desempenho de "Buscar cobertura" com as 14 pessoas reais (ela confere a escala inteira para cada pessoa de folga).

### Decisões e limites
- Trocas de folga entre pessoas são feitas por "Corrigir" a escala publicada (nova revisão com motivo); não há troca à parte.
- Cobertura de quem já está trabalhando só vale dentro do turno dela; estender o turno de alguém ainda não é oferecido.
- A tela Hoje considera os turnos que começam no dia; o fim de um turno da véspera que passa da meia-noite não entra nas faixas do dia.
- Apuração (extras, noturnas, banco de horas), espelho e fechamento ficam para a 6.5.
- Ainda dependem do dono: n8n (avisos de entrada pendente e de escala publicada), assistente de IA e perfis "Gerente da loja",
  "Departamento Pessoal" e "Funcionário".

## Etapa 6.3 — Escalas: geração automática, histórico e publicação: CONCLUÍDA (verificada em SQLite e no navegador local, 2026-12-15)

### Entregue
- Motor de geração (`backend/app/services/workforce_engine.py`, OR-Tools CP-SAT 9.15, nova dependência): só usa combinações que o
  validador aceita célula a célula; regras obrigatórias são restrições (um turno por dia, descanso de 11h inclusive contra o último dia do
  histórico, dias seguidos, dias do 5x2/6x1 por semana, domingo alternado e "a cada N semanas", contando o histórico). Depois, nesta ordem
  de peso: cobertura mínima, dias do regime, horas além da carga, troca de turno e equilíbrio de domingos. Faltas e comportamento não entram.
  Tempo limite de 5 a 60 s, semente fixa. Resultado: ótima, válida, impossível, tempo esgotado ou dados recusados; se não achar escala,
  nada é gravado e a tela explica o motivo. "Manter as células preenchidas" (o motor só completa) ou refazer tudo; "Desfazer geração".
- Histórico (migração 0015, só cria tabelas e colunas): 14 dias antes do período (`wf_history_days`), editáveis na própria grade
  ("Mostrar os 14 dias antes do período"). Dia coberto por outra escala publicada vem dela e fica só para leitura. O validador passa a
  contar dias seguidos, descanso e domingos com o histórico; sem histórico dá para simular, mas não publicar ("Faltam N dia(s) do histórico").
- Publicação (`backend/app/services/workforce_publish.py`): tudo ou nada, com a trava de versão; recusa se houver conflito obrigatório,
  se houver alerta ou falta de cobertura sem decisão registrada, se for correção sem motivo, ou se o período se sobrepuser a outra escala
  publicada da loja. Cada publicação grava uma revisão imutável (`wf_schedule_revisions`) com as células, as regras e parâmetros usados,
  a decisão e o motivo. "Corrigir" abre uma correção (a revisão anterior continua valendo até publicar a nova); "Descartar correção"
  volta à última revisão.
- Telas: `ESC-04` grade ganhou a faixa de estado (rascunho, publicada, em correção), o cartão "Gerar escala" e as colunas do histórico;
  `ESC-05` conferir e publicar (`/escalas/periodos/:scheduleId/publicar`) com o resumo, o que muda em relação à revisão publicada, a
  decisão, o motivo e a lista de revisões; `ESC-06` "Minha escala" (`/minha-escala`) para quem tem usuário ligado a uma pessoa da equipe,
  com atalho no Início; `ESC-07` mural A4 por setor para imprimir (`/escalas/periodos/:scheduleId/mural`), só nome, turno e folga,
  com "RASCUNHO" em destaque quando não publicado. Na ficha da pessoa (`FUN-02`), "Acesso ao app" liga o usuário (só administrador).
- Na grade e no mural a folga passou a ser "FG" (a letra "F" podia ser confundida com um código de turno).

### Verificado por execução (Windows, Python 3.13, SQLite)
- `ruff check .` limpo; `pytest -q`: 352 passaram, 16 ignorados (PostgreSQL, no CI); 16 testes novos em `tests/test_workforce_publish.py`
  (motor aprovado pelo validador, domingo e descanso contando o histórico, dias seguidos com histórico, células fixas, 7 dias fixos =
  impossível, regime não ultrapassado mesmo faltando gente, histórico só onde há vínculo, gerar/desfazer, simular sem histórico,
  geração impossível não grava, publicação com decisão/motivo/versão e revisão imutável, descartar correção, sobreposição, histórico
  travado, mural sem dados pessoais, minha escala, isolamento e permissões).
- Migração 0015: `alembic upgrade head`, `alembic check` sem diferenças, downgrade para 0014 e upgrade de novo.
- Quebra proposital, cada uma derrubou pelo menos um teste e foi restaurada (16): no motor, descanso com o histórico, dias seguidos,
  domingo alternado, célula validada, dias do regime; no validador, histórico que falta; na publicação, conflito obrigatório, decisão,
  motivo, sobreposição, escala já publicada; grade publicada não muda; histórico travado; usuário de outra empresa; trava de versão;
  mural só com revisão publicada. Três delas (domingo, regime, já publicada) passavam sem teste na primeira rodada: os testes foram reforçados.
- Frontend: `npm test` (70 testes) e `npm run build` sem erro.
- Navegador local (dados fictícios), celular, como administrador: geração mantendo 8 células deu "Impossível" com o motivo, sem gravar;
  refazendo tudo, "Melhor escala encontrada" sem conflitos; publicação com decisão sobre a cobertura virou "Publicada · revisão 1";
  "Corrigir" abriu a correção; a tela de publicar mostrou "Nada mudou ainda" e pediu motivo; o mural mostrou a revisão 1; ligado o usuário
  na ficha, "Minha escala" listou os turnos e o atalho apareceu no Início. Grade com histórico conferida em tamanho de computador.

### NÃO verificado
- PostgreSQL (roda no CI depois do push), a imagem Docker com o OR-Tools e o servidor de produção.
- Tempo do motor com as 14 pessoas reais em 62 dias (com poucas pessoas fictícias leva menos de 1 s); impressão real em papel A4.
- No navegador: telas como gerente, auditor e operador; descartar correção e publicar a revisão 2 (cobertos pelos testes da API).

### Decisões e adiamentos
- O assistente de IA (explicar conflitos e sugerir trocas) e os perfis "Gerente da loja", "Departamento Pessoal" e "Funcionário"
  ficam para a 6.4: dependem da conta de API e do limite de gasto definidos pelo dono.
- "Minha escala" vale para qualquer usuário ligado a uma pessoa pelo administrador; mostra só escalas publicadas, de 7 dias atrás
  a 8 semanas à frente.
- Sem histórico, o motor trata os dias anteriores como não trabalhados (só simulação); publicar exige o histórico completo.

## Etapa 6.2 — Escalas: validador da escala, cobertura e grade: CONCLUÍDA (verificada em SQLite e no navegador local, 2026-12-15)

### Entregue
- Tabelas novas (migração 0014, só cria tabelas): cobertura mínima por setor e faixa de horário (`wf_demands`, por dias da semana ou
  por data, que substitui os dias da semana naquela data), horário máximo de saída em datas (`wf_day_limits`, ex.: 24 e 31/12 com a fonte),
  escalas (`wf_schedules`, rascunho com versão) e células da grade (`wf_assignments`: turno ou folga por pessoa e dia, com cópia do horário
  do turno escolhido).
- Validador da escala (`backend/app/services/workforce_check.py`), funções puras em minutos inteiros numa linha do tempo única do período
  (turno que passa da meia-noite pertence ao dia em que começa):
  - por célula: pessoa sem vínculo no dia, setor sem habilitação, problemas do turno (validador da 6.1), feriado sem autorização em
    convenção (Lei 10.101, art. 6º-A) e saída depois do horário máximo da data;
  - por pessoa: dia sem turno nem folga (bloqueia), descanso de 11h entre jornadas (CLT art. 66), dias seguidos, dias do regime por
    semana (5x2 ou 6x1, bloqueia), carga semanal (alerta), domingos (alternado e "a cada N semanas");
  - cobertura: quantos estão no setor em cada faixa, sem contar quem está no intervalo, quem não tem vínculo ou não é habilitado;
    faltas agrupadas por faixa e total de cobertura por setor.
- Regras obrigatórias bloqueiam (vão impedir a publicação na 6.3); cobertura e carga são alertas. O rascunho sempre salva as
  combinações com conflito; só dado impossível é recusado (dia fora do período, pessoa sem vínculo, turno de outra loja ou fora de uso,
  setor sem habilitação).
- Edição da grade em lote com trava de versão: se outra pessoa salvou antes, a gravação é recusada (409), a grade é recarregada e o aviso
  aparece. Criação da escala idempotente (`client_request_id`), período de até 62 dias. Auditoria só com contagem e versão.
- Telas: `ESC-03` escalas (`/escalas/periodos`) com a lista do que falta cadastrar e o caminho até cada item; `ESC-04` grade
  (`/escalas/periodos/:scheduleId`) com pessoas nas linhas e dias nas colunas (rola para o lado no celular), pincel (turno, Folga,
  Limpar) e modo "Ver e escolher" com o setor do dia, conflitos e alertas, falta de cobertura por dia e por faixa, saldo por pessoa e
  filtro por setor. `ESC-01` ganhou "Cobertura mínima" e "Saída antecipada em datas". O atalho do Início abre as escalas.

### Verificado por execução (Windows, Python 3.13, SQLite)
- `ruff check .` limpo; `pytest -q`: 336 passaram, 16 ignorados (PostgreSQL, no CI); 23 testes novos em `tests/test_workforce_schedule.py`
  (casos de referência: 22h→06h com 8h de descanso bloqueia; turno que passa da meia-noite; intervalo fora da cobertura; pessoa em dois
  setores; 24/12 até 21h; Natal sem convenção; 7 dias seguidos; 5x2 com 6 dias; semanas incompletas; domingos; isolamento e permissões).
- Migração 0014: `alembic upgrade head`, `alembic check` sem diferenças, downgrade para 0013 e upgrade de novo.
- Quebra proposital, cada uma derrubou pelo menos um teste e foi restaurada: descanso de 11h, dias seguidos, regime 5x2, feriado, saída
  máxima, intervalo na cobertura, habilitação na cobertura, domingos alternados, trava de versão, isolamento entre empresas, loja
  restrita, habilitação e vínculo na edição.
- Frontend: `npm test` (69 testes) e `npm run build` sem erro.
- Navegador local, tamanho de celular, como administrador: a lista apontou "Cobertura mínima" e levou até a seção; faixa Caixa 06:00–22:00
  mínimo 1 salva; escala de 16/12 a 29/12 criada; pincel A em 6 dias seguidos gravado em lote (versão 3) e mantido após recarregar;
  conflitos "8 dia(s) sem turno nem folga" e "6 dias de trabalho; no 5x2 são no máximo 5"; falta de 7h12 por dia na Caixa (16h exigidas,
  8h48 cobertas); folga pelo modo "Ver e escolher". Grade conferida também em tamanho de computador, sem erro novo no console.

### NÃO verificado
- PostgreSQL (roda no CI depois do push) e o servidor de produção.
- No navegador: o aviso de edição simultânea (coberto pelo teste da API), telas como gerente e auditor, datas com saída antecipada e
  faixa por data específica (cobertos pelos testes da API, não clicados).
- Desempenho da grade com as 14 pessoas reais em 62 dias (testado com poucas pessoas fictícias).

### Decisões e limites
- "Posto" de cobertura é o setor; uma pessoa tem um turno por dia (turno partido não é suportado).
- O histórico de antes do período (folgas e domingos anteriores) só entra na 6.3; a grade avisa isso. Semanas incompletas nas pontas
  do período não são contadas para regime e carga.
- Turno sem horário de intervalo: para a cobertura, o intervalo é contado no meio do turno.

## Etapa 6.1 — Escalas e Ponto, base: CONCLUÍDA (verificada em SQLite e no navegador local, 2026-12-15)

### Entregue
- Tabelas próprias `wf_*` (migração 0013): setores, pessoas, habilitação em outros setores, vínculos com vigência (5x2 ou 6x1, carga semanal,
  intervalo), turnos-modelo, feriados e regras com origem, fonte, vigência, severidade e validação. A loja ganhou CNPJ, endereço,
  coordenadas e raio para o ponto.
- Validador único de regras (`backend/app/services/workforce_rules.py`), funções puras: 13 regras da CLT e da Lei 10.101/2000 com valor
  padrão; precedência loja > empresa > CLT, respeitando a vigência; conferência de turno (intervalo do art. 71, intervalo máximo de 2h,
  limite diário com horas extras, intervalo dentro do turno, turno que passa da meia-noite).
- Vínculo: regra obrigatória bloqueia (carga semanal acima de 44h, intervalo abaixo do mínimo); 5x2 com 44h (8h48 por dia) gera **alerta**
  de acordo de compensação por escrito (CLT art. 59, § 6º; Súmula 85). Mudança de regime cria vínculo novo e encerra o anterior na véspera;
  desligamento encerra o vínculo e mantém o histórico.
- Feriados nacionais de data fixa carregados de uma vez (sem repetir); estaduais e municipais cadastrados pela loja.
- Busca de coordenadas pelo endereço da loja (OpenStreetMap/Nominatim, adaptador isolado, só o endereço da loja sai do sistema) ou pelo
  GPS do aparelho; nada é salvo sem a pessoa conferir.
- Telas: `ESC-01` turnos, setores e feriados (`/escalas`); `ESC-02` regras (`/escalas/regras`); `FUN-01` equipe (`/escalas/equipe`);
  `FUN-02` pessoa (`/escalas/equipe/:employeeId`); atalho "Escalas e equipe" no Início; endereço, CNPJ e localização em Configuração > Lojas.
- Permissões: administrador, gerente e auditor leem; administrador e gerente alteram; só o administrador troca ou valida regras.
  Operador não vê o módulo. Usuário restrito a uma loja só enxerga a sua; outra empresa recebe 404. Toda alteração é auditada sem nome
  ou dado pessoal. Cadastro de pessoa é idempotente (`client_request_id`).
- O app passou a mostrar as mensagens de validação escritas pelo sistema (ex.: "CNPJ inválido.") em vez de só "Dados inválidos.".

### Verificado por execução (Windows, Python 3.13, SQLite)
- `ruff check .` limpo; `pytest -q`: 313 passaram, 16 ignorados (os de PostgreSQL, que rodam no CI); 26 testes novos em `tests/test_workforce.py`.
- Migração 0013: `alembic upgrade head`, `alembic check` sem diferenças, downgrade para 0012 e upgrade de novo.
- Quebra proposital, cada uma derrubou pelo menos um teste e foi restaurada: intervalo acima de 6h, limite diário, loja restrita (pessoa e
  setor), isolamento entre empresas, encerramento do vínculo anterior, precedência loja > empresa, bloqueio do vínculo, CNPJ, fim de vigência.
- Frontend: `npm test` (68 testes) e `npm run build` sem erro.
- Navegador local, tamanho de celular, como administrador: criar setores; turno com 30 min de intervalo bloqueado na hora com a explicação e
  o botão Salvar travado; com 60 min, salvo como 8h48 de trabalho; cadastrar pessoa fictícia com o alerta de compensação; lista e ficha
  mostrando "começa em 16/12/2026"; tela de regras; endereço da loja com CNPJ inválido recusado ("CNPJ inválido.") e válido salvo.
  Ficha da pessoa conferida também em tamanho de computador.

### NÃO verificado
- PostgreSQL (roda no CI depois do push) e o servidor de produção.
- "Buscar no mapa" com o serviço real do OpenStreetMap (testado só com resposta simulada) e "Usar minha localização" num celular real.
- No navegador: mudança de regime, desligamento, troca e validação de regra, feriados, telas como gerente e como auditor (cobertos pelos
  testes da API, não clicados).

### Decisões e adiamentos
- **Adiado para a 6.3** (quando o funcionário passar a entrar no app): perfis por loja e os perfis DP, Funcionário e Contabilidade.
  Até lá valem os perfis atuais (administrador, gerente, auditor).
- Postos de cobertura por faixa de horário: entregues na 6.2.
- CPF e outros documentos não são guardados (mínimo necessário, LGPD); o código da folha é opcional.
- O fuso `America/Belem` não está na lista; `America/Sao_Paulo` tem o mesmo horário e continua valendo para o Cristal.

## Módulo Escalas e Ponto: PLANEJADO (2026-12-15)
- Decisões do dono: módulo isolado dentro do MercadoPilot; vale a regra de publicação automática do projeto; CLT até a convenção coletiva;
  validar pela escala adotada (5x2 no Cristal a partir de 16/12/2026); funcionário marca no celular; cadastro no app; coordenadas pelo
  endereço; folha no Domínio; n8n e IA na geração e no acompanhamento (motor e validador decidem, IA explica, n8n automatiza, gestor publica).
- Referência de produto adotada como base: `docs/ESCALAS_REFERENCIA_PRODUTO.md` (cobertura por posto e faixa, regras com vigência e severidade,
  revisões imutáveis, marcação ausente vira pendência, indicadores com fórmula, testes de aceitação).
- Respostas do dono (2026-12-15): 14 pessoas por função (7 caixa, 5 padaria, 1 administrativo, 1 reposição); sem convenção, seguir a CLT;
  n8n já roda na VPS.
- **Escala provisória 16/12/2026 a 05/01/2027 com as pessoas reais (planilha, fora do repositório): verificado** — OR-Tools (solução válida,
  sem prova de ótimo em 120 s); validador independente com 522 conferências e nenhuma falha; 560 fórmulas recalculadas no Excel sem erro
  (o Excel não salvou por licença expirada; o arquivo recalcula ao abrir). 10 ou 11 pessoas por dia e 6 por domingo.
  **NÃO verificado:** histórico de folgas e do domingo 13/12, carga de cada contrato (presumido 44h), horário da padaria e do administrativo,
  se a CCT de Marabá alcança a loja.
- É controle interno: não substitui o registro de ponto oficial (Portaria MTP 671/2021).

## Módulo Contabilidade: base pronta (7.1, 2026-12-16); 7.2 e 7.3 pendentes
- Central de entregas ao escritório contábil, no celular e no computador, com painel. Começa pela folha no layout do Domínio e nasce preparada
  para fiscal e contábil (competências, entregas, versões de arquivo, pendências, de-para, perfil Contabilidade). Ver "Etapa 7.1".
- O layout do Domínio não será inventado: depende do layout oficial e de um arquivo de exemplo da contabilidade (lista na seção 6 da especificação).

## Padrão visual único, com Configuração e Minha conta refeitas (2026-12-07)

Pedido do dono do projeto: a aparência estava feia e as telas Configuração e Minha conta fugiam do padrão.
- **Cabeçalho:** faixa verde-escura com cantos arredondados, botão de voltar redondo, título grande com o ícone da tela (na cor do assunto, a mesma dos atalhos da Início) e a explicação da tela logo abaixo. A saudação da Início passou para o cabeçalho.
- **Configuração:** os 5 passos viraram seções que abrem e fecham, numeradas na ordem de preparo, cada uma com um resumo (situação do ERP, número de lojas, pessoas e departamentos). O passo do ERP abre sozinho quando falta conectar. Os formulários de nova loja e novo usuário só aparecem ao tocar em "+ Adicionar". Usuários aparecem com iniciais, e as ações viraram botões pequenos. A segregação usa um botão liga/desliga.
- **Minha conta:** cartão com as iniciais, "Trocar senha" numa seção que abre e "Sair do aplicativo" no fim.
- **Comuns:** cartões com borda, barra de baixo com destaque em pílula na aba atual e botão "Voltar" dos formulários menos pesado. Cores só dos tokens da marca.
- **Verificado:** `npm test` (62), `npm run build` e as telas Início, Configuração (passos 3, 4 e 5 abertos), Minha conta, lista e detalhe de perdas no navegador, em 390 px, como administrador. Nenhum elemento passou da largura da tela.
- **NÃO verificado:** celular de verdade, telas de contagem e recebimento depois da mudança, perfis de operador e auditor, tela larga de computador.

## Férias, férias adiantadas e afastamentos (2026-12-17)

Pedido do dono: lançar férias e o **adiantamento de férias** (a pessoa ainda não tem direito, tira alguns dias agora e eles são
descontados quando tirar as férias).
- Tabela `wf_leaves` (migração 0023, só cria tabela e índices). Tipos: férias, férias adiantadas, atestado, licença, outro.
  Lançamento idempotente (`client_request_id`), auditado sem dado pessoal, nunca apagado: cancelar exige motivo e o registro fica.
- Saldo de adiantamento: dias de férias adiantadas ativas menos os dias descontados em férias ativas. Desconto só em férias,
  nunca acima do saldo; não se cancela adiantamento que já foi descontado (cancele antes as férias que o descontaram).
- Recusa dias que se cruzam com outro afastamento, fim antes do início, mais de 366 dias e mês já fechado no ponto.
- Escala: o validador trata o dia como ausência (não é "dia sem definição", não conta na carga da semana) e **bloqueia** turno
  marcado em dia de afastamento; o gerador não escala a pessoa nesses dias e desconta-os da meta 5x2/6x1. Lançamento sobre escala
  já publicada devolve aviso para corrigir por nova revisão.
- Ponto: o dia vira "Férias"/"Atestado médico"... no espelho e não gera pendência de marcação.
- Telas: ficha da pessoa (FUN-02) ganhou "Férias e afastamentos" (lista, saldo de adiantados, lançar, cancelar com motivo); a grade
  mostra FÉR/ATE/LIC/AFA e o painel do dia explica e leva à ficha. Rotas: `GET|POST /workforce/employees/{id}/leaves`,
  `POST /workforce/leaves/{id}/cancel`.

### Verificado por execução
- `tests/test_workforce_leaves.py` (6 testes): validador, motor, saldo/desconto/cancelamento, tenant (404) e perfis (403), espelho.
- Quebrado de propósito e algum teste falhou em cada caso: motor escalando em férias, desconto acima do saldo, ponto ignorando o
  afastamento, validador sem bloquear turno em férias. Código restaurado.
- `ruff check .` limpo; `pytest -q` 412 passaram / 16 ignorados; `alembic upgrade head` + `check` + downgrade para 0022 + upgrade.
- Frontend: `npm run build` e `vitest` (99) verdes; conferido no navegador local em 375 px com dados fictícios (lançar férias
  descontando 5 dias adiantados, saldo zerado, grade com FÉR e painel do dia).

### NÃO verificado
- Mural e "Minha escala" não mostram o afastamento: o dia aparece vazio até a escala ser corrigida por nova revisão.
- Não há cálculo de período aquisitivo nem de direito a férias: o sistema só registra os dias e o saldo de adiantamento.

## Turno fixo e folga fixa por pessoa (2026-12-17)

Pedido do dono para o Cristal: pessoas com horário combinado (ex.: abertura sempre no mesmo turno, folga sempre no mesmo dia
da semana); a 2ª folga da semana o sistema escolhe, mantendo a cobertura mínima e o domingo alternado.
- `wf_employees` ganhou `fixed_shift_id` e `fixed_day_off` (migração 0024, só acrescenta colunas opcionais).
- Ficha da pessoa (FUN-02): seção "Turno e folga fixos"; `PATCH /workforce/employees/{id}` aceita os dois campos (null tira).
  Turno precisa ser ativo e da mesma loja (409).
- Gerador: com turno fixo, só oferece esse turno e só no setor principal; no dia da folga fixa não escala. Se o turno for
  desativado depois, o gerador ignora o combinado de turno em vez de deixar a pessoa sem trabalho.
- Validador: célula fora do combinado gera **alerta** (`combinado_turno_fixo`, `combinado_folga_fixa`), não bloqueio: o gestor
  pode abrir exceção na mão.

### Verificado por execução
- `tests/test_workforce_fixo.py` (3 testes). Quebrados de propósito, cada um falhou: motor ignorando a folga fixa, motor
  ignorando o turno fixo, aceitar turno de outra loja. Código restaurado.
- `ruff check .` limpo; `pytest -q` completo; migração 0024 subir, conferir, descer e subir.
- `npm run build` verde; conferido no navegador local em 375 px (salvar turno A600 e folga na terça).

### NÃO verificado
- Geração da escala real do Cristal com o combinado: feita em produção depois da implantação.

## Folgas em dias não seguidos (2026-12-17)

Pedido do dono para o Cristal: as duas folgas da semana nunca encostadas (ex.: quarta e quinta não). A folga fixa não muda; a
segunda folga é o domingo alternado ou, na semana em que a pessoa trabalha no domingo, outro dia longe da folga fixa.
- Nova regra no catálogo `folgas_nao_seguidas` (sim/não, origem "empresa", **desligada por padrão**: é combinado da loja,
  não regra do produto). Liga-se na tela Regras da escala (ESC-02) com vigência, como as demais. Sem migração.
- Validador: duas folgas em dias seguidos (inclusive a véspera do período, pelo histórico) viram conflito obrigatório.
- Gerador: peso acima de tudo no objetivo (não restrição dura), para nunca tornar a geração impossível quando as células
  mantidas à mão ou o domingo alternado obrigatório forçam folgas encostadas; nesses casos o validador aponta.
- Ficha da pessoa: o resumo do combinado diz "folga aos sábados/domingos" (antes, "às").

### Verificado por execução
- `tests/test_workforce_folgas_seguidas.py` (4 testes). Quebrados de propósito, cada um falhou: gerador sem o peso, validador
  sem a checagem. Código restaurado.
- `ruff check .` limpo; `pytest -q` completo; `npm run build` e `npm test` verdes.

### NÃO verificado
- Ligar a regra no Cristal e gerar a escala real: feito em produção depois da implantação.

## Feriado e banco de folgas de feriado (2026-12-18)

Pedido do dono: feriado em que a pessoa não trabalha conta como feriado (não como folga da semana); quem trabalha no feriado
ganha uma folga a mais, como um banco. Decisões tomadas por padrão (o dono pode mudar): o sistema escolhe o dia da folga ao
gerar a escala, e não há prazo, só aviso depois de 60 dias (regra `folga_feriado_aviso_dias`, alerta, ajustável na tela Regras).
- Novo tipo de célula `compensa` ("FF", folga do feriado trabalhado). A folga no dia de feriado aparece como "FER". Sem migração
  (a coluna `kind` já aceita o texto).
- Banco: calculado na hora pelas escalas publicadas da loja (cada feriado trabalhado dá uma folga; cada "FF" tira a mais antiga).
  A grade mostra o saldo por pessoa e no painel do dia.
- Validador: feriado sem trabalho e "FF" tiram um dia da carga da semana; semana com feriado e 5 dias de trabalho gera alerta
  (`feriado_conta_como_folga`); "FF" sem saldo bloqueia; folga devida há mais dias que o aviso gera alerta. Feriado não entra
  na regra de folgas não seguidas; "FF" entra.
- Gerador: o feriado sem trabalho e a "FF" não tomam o lugar de uma folga da semana (peso acima de tudo); tira as folgas do banco
  (anteriores e as ganhas no período, só depois do feriado), no dia em que fazem menos falta para a cobertura.
- Ponto, folha e "Minha escala": "FF" vale como folga ("Folga do feriado"). Mural: legenda com FER e FF.
- Tela Regras: a fonte das regras padrão passou a dizer "Padrão do sistema" (antes "Padrão da CLT", errado para regras da loja).

### Verificado por execução
- `tests/test_workforce_feriado_banco.py` (7 testes). Quebrados de propósito, cada um falhou: gerador sem tirar a folga, gerador
  usando o feriado como folga, gerador tirando sem saldo, validador sem checar saldo, banco ignorando o feriado trabalhado.
- `ruff check .`, `pytest -q` completo, `npm run build` e `npm test` verdes.
- Navegador local em 375 px: pincel "Folga do feriado", "FER" no Natal sem trabalho, "FF" sem saldo com conflito.

### NÃO verificado
- Escala real do Cristal com o banco: gerada em produção depois da implantação.
- Banco formado por escalas publicadas reais (até agora não há escala publicada no Cristal).

## Excluir rascunho de escala (2026-12-18)
Pedido do dono: apagar os rascunhos antigos depois de refazer a escala com a semana de domingo a sábado.
- Botão "Excluir rascunho" na faixa de estado da grade (só para quem edita escalas), com confirmação; depois volta à lista.
- Servidor (`POST /workforce/schedules/{id}/delete-draft`, com a versão da grade): só apaga escala em `rascunho` sem nenhuma
  revisão publicada; publicada ou em correção responde 409. Apaga as células do rascunho e registra `wf.schedule.draft_deleted`
  na auditoria (sem dados pessoais). Versão desatualizada responde 409.

**Verificado:** `tests/test_workforce_excluir_rascunho.py` (3 testes: exclusão com células, versão velha, publicada e em correção
recusadas, auditor 403, outra empresa 404). Quebrado de propósito: sem a checagem de estado e sem a trava de versão, um teste falha
em cada caso; código restaurado. `ruff` limpo, `pytest` 429 passaram / 16 ignorados, `npm run build` e `npm test` (99) OK.

**Verificado em produção (fe84dac):** o botão excluiu os dois rascunhos antigos do Cristal (18/12–31/12 e janeiro), com a
mensagem de confirmação certa e volta à lista; ficou só a escala de 20/12/2026 a 06/02/2027.
**NÃO verificado:** o botão no tamanho de celular.

## Folga do feriado: só de segunda a sexta e na semana seguinte (2026-12-18)
Pedido do dono: "as folgas de feriado pode ser somente de segunda a sexta e a partir da semana seguinte do feriado".
- Duas regras novas da loja (origem "empresa", obrigatórias, **desligadas por padrão**: é combinado do Cristal, não do produto):
  `folga_feriado_dias_uteis` e `folga_feriado_semana_seguinte`. Aparecem na tela de Regras sem mudança no frontend.
- Gerador: com a primeira, não escolhe FF no sábado nem no domingo; com a segunda, a FF de um dia só usa feriados trabalhados
  (ou do banco) de semanas anteriores, contando a semana pelo dia de início da escala.
- Validador: FF marcada à mão fora disso bloqueia ("Folga do feriado no fim de semana..." / "...na mesma semana do feriado...").

**Verificado:** `tests/test_workforce_feriado_semana.py` (gerador põe a FF em dia útil da semana seguinte; validador acusa sábado
e mesma semana; regras desligadas aceitam). Quebrado de propósito: cada uma das 4 travas (2 no gerador, 2 no validador) faz um teste
falhar; código restaurado. `ruff` limpo, `pytest` 431 passaram / 16 ignorados, `npm test` 99.

**Verificado em produção (575ee66):** as duas regras ligadas no Cristal (só esta loja, desde 18/12/2026, "ainda não validada");
com elas, a escala de 20/12 a 06/02 passou a ter 11 bloqueios nas FFs antigas e, gerada de novo (44 s), ficou sem bloqueio,
com todas as FFs de segunda a sexta e nenhuma na semana do próprio feriado (a primeira em 06/01).

**Defeito achado e corrigido:** a tela desistia do "Gerar escala" com 15 s (tempo padrão das chamadas), mesmo com "1 minuto"
escolhido; o servidor terminava sozinho, mas a tela não mostrava o resultado até recarregar. Agora a tela espera o tempo pedido
mais 45 s. **Verificado em produção (3f3a894):** geração de 60 s pela tela respondeu 200 e mostrou o resultado sem recarregar.

## Domingos de folga não seguidos e cores da grade (2026-12-18)
Pedidos do dono: "ninguém pode folgar dois domingos seguidos"; sombra vermelha clara nos feriados (como o cinza do domingo);
cores diferentes para FF e FG.
- Regra nova da loja `domingo_folga_nao_seguida` (empresa, obrigatória, **desligada por padrão**). Gerador: peso alto para dois
  domingos seguidos de folga (conta o histórico; férias, afastamento e dia sem vínculo não contam como folga). Validador bloqueia.
  Com ela ligada, o histórico pedido passa a ter pelo menos 7 dias.
- Grade: coluna de feriado com fundo vermelho bem claro (vale também quando o feriado cai no domingo); FG continua cinza, FF passa
  a azul (`--sobra`) e FER (feriado sem trabalho) a vermelho (`--negativo`). Mural de imprimir: coluna de feriado em vermelho claro.

**Verificado:** `tests/test_workforce_domingo_folga.py` (3 testes). Quebrado de propósito: sem a regra no gerador e sem a regra
no validador, um teste falha em cada caso; restaurado. `ruff` limpo, `pytest` 434 passaram / 16 ignorados, `npm run build`, `npm test` 99.

**Verificado em produção (9720b00):** regra ligada no Cristal (só a loja, desde 18/12/2026); grade com coluna de feriado em
vermelho claro, FG cinza e FER vermelho, vista no navegador em tamanho de celular.

## Segunda folga fixa e domingo fixo fora da regra dos domingos (2026-12-18)
Pedido do dono: uma pessoa do Cristal folga domingo e terça por acordo com a empresa.
- Migração `0025`: coluna opcional `wf_employees.fixed_day_off_2` (só acrescenta; nada é apagado nem transformado).
- Ficha da pessoa: campo "Segunda folga fixa". O gerador não põe turno em nenhum dos dois dias; o alerta de folga fixa vale para os dois.
- Quem tem folga fixa no domingo fica fora da regra "nunca folgar dois domingos seguidos" (gerador e validador).

**Verificado:** 2 testes novos em `tests/test_workforce_domingo_folga.py`. Quebrado de propósito: sem a exceção no validador e com o
gerador olhando só a primeira folga fixa, cada teste falha; restaurado. `ruff` limpo, `pytest` 436 passaram / 16 ignorados,
`alembic upgrade head` + `check` + `downgrade -1` + `upgrade head`, `npm run build`, `npm test` 99.

**Verificado em produção (373716f):** ficha da pessoa com a segunda folga fixa salva (domingo e terça); escala do Cristal gerada
de novo com essa pessoa folgando todo domingo e toda terça, sem bloqueio da regra dos domingos.

## Folga de feriado: 15 dias, aprovação do gerente e banco de feriados (2026-12-18)
Pedido do dono: "as folgas de feriados trabalhado só pode ser dada a partir de 15 dias do feriado e com a aprovação do gestor
[...] tem que controlar esse banco de horas para saber quem deve horas e quem está com horas a mais". Escolhas do dono:
aprovação **uma a uma** e banco **só de feriados** (não compara as 42h da semana).
- Regra da loja `folga_feriado_dias_minimos` (contagem, padrão 0 = sem mínimo): gerador e validador só aceitam a FF N dias
  ou mais depois do feriado. Soma com "só na semana seguinte" quando as duas estão ligadas.
- Regra da loja `folga_feriado_exige_aprovacao` (desligada por padrão): FF sem aprovação bloqueia a publicação.
  Migração `0026`: `wf_assignments.approved_by/approved_at` (só acrescenta). Quem aprova: gerente ou administrador
  (`POST /workforce/schedules/{id}/holiday-offs/review`, aprovar ou recusar; recusar deixa o dia em branco; auditado).
  FF marcada pelo gerente já sai aprovada; marcada pelo RH ou posta pelo gerador espera. Gerar de novo mantém a aprovação
  da FF que continua no mesmo dia; trocar o conteúdo da célula perde. Grade: FF pendente com borda tracejada, quadro
  "Folgas de feriado aguardando o gerente" com Aprovar, Recusar e Aprovar todas; o painel do dia também aprova.
- Tela nova **ESC-08 Banco de feriados** (`/escalas/banco-feriados`, aba nas Escalas; `GET /stores/{id}/workforce/holiday-bank`):
  feriado trabalhado = crédito das horas trabalhadas no dia (sem intervalo); FF = débito de um dia do vínculo
  (carga semanal ÷ 5 no 5x2, ÷ 6 no 6x1). Saldo só das escalas publicadas; rascunhos aparecem como previsão à parte.
  Saldo positivo = a receber; negativo = deve horas. Filtros: a receber, devem, aguardando aprovação.

**Verificado:** `tests/test_workforce_folga_feriado_aprovacao.py` (7 testes: padrão desligado, motor e validador dos 15 dias,
validador da aprovação, fluxo do gerente com permissões e isolamento, gerar de novo mantém a aprovação, banco em horas).
Quebrado de propósito: validador sem aprovação, validador sem mínimo, motor sem mínimo, revisão sem checar o gerente e
geração perdendo a aprovação: cada caso derruba pelo menos um teste; restaurado. `ruff` limpo, `pytest` 443 passaram /
16 ignorados, migração `0026` com upgrade + check + downgrade + upgrade, `npm run build`, `npm test` 99.

**Verificado em produção (373716f), no navegador em tamanho de celular:** regras ligadas no Cristal (15 dias; aprovação do
gerente); escala 20/12–06/02 gerada de novo: 14 FF, todas 15 dias ou mais depois do feriado, aguardando aprovação (únicos
bloqueios); quadro de aprovação na grade; tela Banco de feriados com lançamentos e previsão dos rascunhos.

**NÃO verificado:** aprovar e recusar pelo gerente em produção (fica com a loja; coberto pelos testes) e o saldo publicado
(nenhuma escala com feriado foi publicada ainda).

## Folga de feriado: aprovação não trava a publicação; trocar o dia (2026-12-18)
Pedido do dono: "as folgas com pendência de aprovação não depende de publicação, o gerente pode alterar o dia da folga".
- A FF aguardando o gerente deixou de bloquear: o validador não aponta mais nada por isso (regra passa a "alerta" no catálogo,
  só informativa); a grade recebe `holiday_off_approval` e mostra o quadro e a borda tracejada.
- Aprovar vale também na escala **publicada**, sem nova revisão (aprovar não muda a escala). Recusar ou trocar o dia muda a
  escala: na publicada, só por Corrigir (o servidor recusa com 409 e explica).
- Quadro na grade: botão **Trocar dia** (escala editável) com data dentro do período: a FF vai para o dia novo e o que estava
  nele (turno, folga ou nada) vem para o dia antigo. Feita pelo gerente, a FF já sai aprovada; pelo RH, espera.
- Banco de feriados: a FF entra no saldo mesmo pendente, marcada; aprovação feita depois de publicar aparece no banco.

**Verificado:** `tests/test_workforce_folga_feriado_aprovacao.py` (8 testes; novo: publica com FF pendente, RH não aprova,
recusar na publicada dá 409, gerente aprova sem nova revisão e o banco mostra). Quebrado de propósito: permitir recusar na
publicada e o banco ignorar a aprovação feita depois: um teste falha em cada; restaurado. `trocaDeDia.test.ts` (3 testes).
`ruff` limpo, `pytest` 444 passaram / 16 ignorados, `npm run build`, `npm test` 102.

**Verificado em produção (ba9f822):** escala do Cristal 20/12–06/02 sem nenhum bloqueio, com as 14 FF pendentes marcadas
(borda tracejada) e o quadro com Aprovar, Trocar dia (abre o campo de data) e Recusar.

**NÃO verificado:** uma troca de dia e uma aprovação reais em produção (ficam com o gerente; cobertas pelos testes).


## Login pela matrícula e acesso criado na ficha (2026-12-19)
Pedido do dono: os funcionários do Cristal não têm e-mail. Agora o funcionário entra com a **matrícula** (código na folha) e a senha.
- **Login:** o campo virou "E-mail ou matrícula". Com @ procura o e-mail; sem @, a matrícula (sem diferenciar maiúsculas).
- **Ficha da pessoa, "Acesso ao app" (MPI-FUN-02):** admin, gerente ou DP da loja cria o acesso (matrícula + senha de 12 ou mais,
  com botão "Gerar senha"), dá **Nova senha** e **Bloqueia/Libera**. O acesso é sempre do papel Funcionário e só da loja da pessoa.
  Se a ficha não tiver código na folha, a matrícula digitada fica gravada nela; se tiver, precisa ser a mesma.
  Nova senha ou bloqueio derrubam os aparelhos conectados. Login de outro papel ligado à pessoa só muda em Configuração.
  Admin e DP continuam podendo ligar um login que já existe.
- Migração `0027`: `users.username` (único, opcional) e `users.email` opcional. Nada apagado nem transformado.

### Verificado
- `ruff` limpo; `pytest` 448 aprovados e 16 ignorados (4 testes novos em `tests/test_acesso_matricula.py`); frontend: testes e build.
- Migração 0027: upgrade, check, downgrade e upgrade em SQLite.
- Quebradas de propósito, com testes falhando: mexer em acesso que não é de funcionário; criar sem checar loja/organização;
  aceitar matrícula diferente da ficha; nova senha sem derrubar os aparelhos (este exigiu um teste a mais).
- No navegador local, tamanho de celular, dados fictícios: gerente criou o acesso de uma pessoa sem código na folha, e a pessoa entrou
  pela matrícula e caiu no perfil Funcionário. Sem erros no console.

### NÃO verificado
- Em produção e em celular real; o ponto marcado por um funcionário de verdade.
- Matrícula é única no sistema todo (não por empresa): duas empresas com a mesma matrícula precisariam de códigos diferentes.
- Desligar a pessoa não bloqueia o acesso sozinho: é preciso clicar em "Bloquear acesso".
