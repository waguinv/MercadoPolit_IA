# MercadoPilot AI

Plataforma web/PWA para operações e inteligência de supermercados, multi-tenant, com integração
ao SysOrdem ERP por adaptador isolado. Especificação completa em [`docs/`](docs/).

> **Estado atual:** backend das Etapas 1, 2, 2b, 3 e 4 e frontend PWA do inventário e do recebimento (o recebimento exige conexão). Não há escrita no ERP. Publicado em servidor provisório, com ERP simulado.
> Veja [`docs/STATUS_DESENVOLVIMENTO.md`](docs/STATUS_DESENVOLVIMENTO.md) para o que foi verificado.

## Rodar localmente (SQLite, apenas para desenvolvimento rápido)
```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp ../.env.example ../.env   # edite SECRET_KEY; para SQLite use DATABASE_URL=sqlite:///./dev.db
alembic upgrade head
python ../scripts/create_admin.py   # cria organização + 1º admin (senha por prompt)
uvicorn app.main:app --reload       # http://localhost:8000/docs
```
Com PostgreSQL via Docker Compose: `cp .env.example .env && docker compose up --build`
(**ainda não testado**, ver status).

## Rodar o sistema completo no computador
Precisa de Python e Node.js. Em dois terminais, a partir da raiz do repositório:
```bash
backend/.venv/Scripts/python.exe scripts/dev_local.py
```
```bash
cd frontend && npm install && npm run dev
```
Abra http://localhost:5173. O script sobe o backend na porta 8010 com SQLite (`backend/dev.db`), ERP simulado e usuários
fictícios; e-mails e senha de exemplo estão em [`scripts/dev_local.py`](scripts/dev_local.py). Ele recusa qualquer banco que não seja SQLite.
Para usar outro endereço de backend no frontend, defina `MP_API_URL`.

Para ler um ERP real no computador, sem mexer no servidor, use `scripts/dev_local.py --erp-real` e siga [`docs/INTEGRACOES.md`](docs/INTEGRACOES.md).

Para testar em um celular na mesma rede, use `npm run celular` no lugar de `npm run dev` e siga
[`docs/ROTEIRO_TESTE_CELULAR.md`](docs/ROTEIRO_TESTE_CELULAR.md).

## Produção
Passo a passo em [`docs/IMPLANTACAO.md`](docs/IMPLANTACAO.md). O CI ensaia a implantação a cada envio. Endereço: `https://gestor.sysordemsistemas.com.br`, em servidor provisório.
**Versão 1.0.0:** primeira versão para operação no Cristal Supermercado, lendo o SysOrdem sem escrever nele. Para ligá-la, siga "Colocar o Cristal em produção" no mesmo guia.
O treino da equipe com os dados do Cristal está em [`docs/ROTEIRO_EQUIPE.html`](docs/ROTEIRO_EQUIPE.html): abra no navegador do celular.

## Testes e lint
```bash
cd backend && ruff check . && pytest -q
```
```bash
cd frontend && npm test && npm run build
```
Por padrão os testes usam SQLite em memória e **nunca** tocam o ERP real. Para rodar em PostgreSQL, incluindo as corridas entre
conexões, defina `TEST_DATABASE_URL` com um banco que tenha `test` no nome (as tabelas são apagadas a cada teste). O CI faz as duas coisas.

## O que existe na Etapa 1
- Configuração por ambiente; `SECRET_KEY` forte obrigatória fora de dev/test.
- Modelos: `Organization`, `Store`, `User` (admin/manager/operator/auditor), `AuditEvent` (append-only no ORM).
- Autenticação JWT + senhas Argon2: `/api/v1/auth/login`, `/api/v1/auth/me`.
- Tenant derivado **no servidor** do usuário autenticado; o cliente nunca informa a organização.
- Lojas e usuários (`/api/v1/stores`, `/api/v1/users`), criação restrita a admin, com auditoria.
- Migração Alembic `0001`, Docker Compose, CI (GitHub Actions).

## O que existe na Etapa 2
- Catálogo espelhado do ERP (unidades e produtos) via `POST /api/v1/catalog/sync` (admin), consulta em `/units` e `/products`.
- Locais de estoque por loja; saldo lido do ERP em `/products/{id}/stock`.
- Adaptador de ERP **somente leitura** (`app/integrations/`): mock e SysOrdem (contrato do Swagger em
  [`docs/SYSORDEM_CONTRATOS.md`](docs/SYSORDEM_CONTRATOS.md)). **Ainda não testado contra o ERP real.**
- Conexão por organização (`/api/v1/erp/connection`): token testado antes de salvar, cifrado no banco, nunca devolvido.
  Para usar: `ERP_ADAPTER=real`, `SECRETS_ENCRYPTION_KEY` (`python scripts/generate_secrets_key.py`) e o admin cadastra o token.
  Novos sistemas entram como conectores: ver [`docs/INTEGRACOES.md`](docs/INTEGRACOES.md).
  Só em homologação e com autorização explícita; o endpoint `/api/consulta/sql/v1` do ERP é proibido no projeto.

## O que existe na Etapa 3
- Inventário colaborativo em `/api/v1/inventory-sessions`: sessões por local/setor, atribuição opcional, contagem cega,
  salvamento imediato com `client_key`, retomada (`my-counts`), reconferência por rodadas e decisão justificada.
- Contagens nunca são somadas. Divergência, duplicidade, unidade incompatível ou movimento no ERP levam o item à revisão.
- `erp-check` só **lê** o saldo. Encerrar a sessão aprova a contagem, mas **nada é enviado ao ERP**.
- Travas de concorrência testadas em PostgreSQL no CI, com corridas reais entre conexões (ver status).
- Frontend PWA mobile-first (`frontend/`): login, sessões, contagem com fila no aparelho e revisão do gestor,
  com a identidade visual SysOrdem do `sysordem-dashbord` (ver status).

## Login e configuração
- Login renovado sem a pessoa notar, com token de renovação em cookie `HttpOnly`; nenhum token fica guardado no aparelho.
- Limite de tentativas de login por conta e por IP. **Atrás de proxy, configure `--forwarded-allow-ips` no uvicorn** (ver status).
- Tela de Configuração (admin): ERP, catálogo, lojas, locais e usuários. O primeiro admin ainda é criado por `scripts/create_admin.py`.

## O que existe na Etapa 4 (recebimento manual)
- Rascunho → itens (recebido/aceito/rejeitado com motivo, lote, validade, esperado) → finalização (total ou parcial)
  ou cancelamento. Falta e excesso são calculados; produto vencido não é aceito; NF-e duplicada é recusada.
- **Nada é escrito no ERP**: o recebimento é um registro de conferência auditável (sem contrato de entrada confirmado).

## O que existe na Etapa 5.1 (consumo interno)
- Menu **Consumo**: registro por departamento e finalidade, aprovação obrigatória do gerente, rejeição, pedido de correção e
  cancelamento. Segregação ligada por padrão: quem registrou ou consumiu não aprova. Configuração na seção 5.
- **Nada é escrito no ERP**: aprovar não baixa o estoque; a integração depende de homologação.

## O que existe na Etapa 5.2 (perdas e avarias)
- Menu **Movimentos**, aba **Perdas**: registro por motivo, com lote e validade opcionais; toda perda aguarda aprovação do gerente.
- **Nada é escrito no ERP**: aprovar não baixa o estoque; a integração depende de homologação.

## O que existe na Etapa 5.3 (devoluções e trocas com fornecedor)
- Menu **Movimentos**, aba **Devoluções**: troca, crédito ou devolução sem reposição, com aprovação do gerente, coleta e reposição
  como eventos separados. A reposição só entra apontando um recebimento finalizado.
- **Nada é escrito no ERP** e nenhum documento fiscal é emitido; a integração depende de homologação.

## O que existe na Etapa 6.1 (Escalas e Ponto: base)
- Módulo isolado (tabelas `wf_*`, sem depender de estoque ou ERP): setores, equipe, vínculos com vigência (5x2 ou 6x1), turnos, feriados
  e regras da CLT com vigência e origem. O validador único confere turnos e vínculos; regra obrigatória bloqueia, alerta só avisa.
- Telas em `/escalas` (turnos, setores e feriados), `/escalas/equipe` e `/escalas/regras`; endereço, CNPJ e localização da loja em Configuração.
- Feriados nacionais automáticos todo ano; Paixão, Corpus Christi e Carnaval como sugestão de um toque; os da cidade repetem
  sozinhos. Novo turno: saída, intervalo e código calculados a partir da entrada e da jornada.
- É controle interno de apoio: não substitui o ponto oficial nem garante conformidade. Detalhes em `docs/MODULO_ESCALAS_PONTO.md`.

## O que existe na Etapa 6.2 (Escalas: grade e validador)
- Escalas por período em `/escalas/periodos`: grade com pessoas e dias, preenchida no celular por toque (pincel de turno, folga ou limpar).
- O validador confere na hora descanso de 11h, dias seguidos, dias do 5x2/6x1, carga semanal, domingos, feriados, saída antecipada em
  datas e a cobertura mínima de cada setor por faixa de horário. Regra obrigatória bloqueia; cobertura e carga só alertam.

## Turno e folga fixos
- Na ficha da pessoa: turno fixo e dia fixo de folga. O gerador segue o combinado e escolhe a outra folga da semana
  mantendo a cobertura; fugir do combinado na mão gera alerta.
- Regra opcional da loja "Folgas em dias não seguidos": ligada, o gerador nunca encosta duas folgas e o validador bloqueia.
- Feriado sem trabalho aparece como "FER" e não conta como folga da semana; quem trabalha no feriado ganha uma folga ("FF")
  no banco, que o gerador tira sozinho no dia em que faz menos falta.
- Regras opcionais da loja para a folga do feriado: só de segunda a sexta e só a partir da semana seguinte à do feriado.
- Regra opcional da loja "Nunca folgar dois domingos seguidos". Na grade, coluna de feriado em vermelho claro; FG cinza, FF azul, FER vermelho.
- Até duas folgas fixas por pessoa (ex.: domingo e terça por acordo); quem folga fixo no domingo fica fora da regra dos domingos.
- Folga de feriado (FF): regra opcional de N dias mínimos depois do feriado e de aprovação do gerente (uma a uma, antes ou depois de publicar; o gerente pode trocar o dia); tela Banco de feriados com o saldo em horas de cada pessoa.
- Escala em rascunho que nunca foi publicada pode ser excluída ("Excluir rascunho", com confirmação); publicada nunca é apagada.

## Férias e afastamentos
- Na ficha da pessoa (Escalas › Equipe): lançar férias, **férias adiantadas** (descontadas nas próximas férias), atestado, licença
  ou outro afastamento. Nesses dias a pessoa fica fora da escala e o ponto não cobra marcação; cancelar pede motivo e nada é apagado.

## O que existe na Etapa 6.3 (Escalas: geração e publicação)
- "Gerar escala" na grade: o motor (OR-Tools) monta a escala respeitando as regras obrigatórias e tenta cobrir o mínimo de cada setor;
  dá para manter o que já foi preenchido e desfazer a geração. Os 14 dias antes do período (histórico) entram na conta.
- Publicar é tudo ou nada, com decisão registrada sobre alertas; a escala publicada não muda: correção gera nova revisão com motivo.
- Mural A4 para imprimir e "Minha escala" no celular para quem tem usuário ligado à sua ficha na equipe.

## O que existe na Etapa 6.4 (Ponto: controle interno)
- "Marcar ponto" no celular, com a hora do servidor e localização opcional (só a distância até a loja é guardada).
- Tela Hoje: quem está, entradas pendentes, faixas abaixo do mínimo e "Buscar cobertura" conferida pelo validador.
- Ocorrências: o gestor decide atraso, falta ou correção de ponto; marcação nunca é apagada e nada vai para a folha automaticamente.
- Não substitui o registro de ponto oficial (Portaria MTP 671/2021).

## O que existe na Etapa 6.5 (Ponto: apuração e fechamento)
- Espelho de ponto do mês (gestor e a própria pessoa), com horas além do previsto, em folga ou feriado, noturnas e faltas.
- Fechamento do mês com assinatura, planilha CSV de conferência e reabertura com motivo; mês fechado não muda.
- Indicadores com fórmula visível: cobertura planejada e realizada, pontualidade e faltas.

## Novo visual SysOrdem
- Barra do topo compacta, menu lateral no computador e menu embaixo no celular; guia em `docs/PADRAO_VISUAL_SYSORDEM.md`.
- Configuração com progresso ("N de M passos prontos") e botão Continuar; dados da loja (nome, CNPJ, endereço) trazidos do SysOrdem ERP.

## Chave da IA pela tela
- Em Configuração › Automação e IA, o administrador cola a chave da Anthropic; ela é conferida, guardada cifrada e nunca reaparece.

## Preparação para o teste no celular
- Botão "Gerar arquivo do Domínio" na entrega da folha: mostra o que falta; o arquivo sai quando o layout oficial for instalado (7.2).
- Fluxos do n8n prontos para importar em `infra/n8n/` (Telegram para gestores, e-mail noreply para contabilidade e resumo).
- Roteiro do teste real: `docs/ROTEIRO_TESTE_PONTO.md`.

## O que existe na Etapa 7.3 (Contabilidade: painel completo)
- Indicadores da folha no painel: horas além do previsto, em folga ou feriado, noturnas, faltas, atrasos e saldo, do mês e em 6 meses.
- Mês com o ponto fechado usa os números fechados; mês aberto aparece como parcial. Só quantidades, sem nomes nem valores.
- Dias para decidir e pedidos de ajuste aparecem com o caminho até Ocorrências; o ponto não fecha com pedido esperando decisão.

## O que existe na Etapa 6.4d (pedidos de ajuste do ponto)
- A própria pessoa pede, pelo celular, para corrigir uma marcação (esqueceu ou marcou errado) ou justificar uma falta, com motivo.
- O gestor ou o DP aprova ou recusa em Ocorrências; aprovado, vira a decisão de sempre, e a marcação recebida nunca muda.
- Ninguém decide o próprio pedido; mês fechado não aceita pedido nem decisão. Tela nova: Pedidos de ajuste (`/ponto/ajustes`).

## O que existe na Etapa 6.4c (perfis DP e Funcionário)
- **DP (Departamento Pessoal):** escalas, ponto, regras, fechamento do mês e Contabilidade, sem estoque; com loja escolhida, só ela.
- **Funcionário:** só marcar o ponto, ver a própria escala e o próprio espelho.
- Configuração › Usuários › "Mudar papel" troca o papel e a loja de um login existente; o DP liga o login à pessoa em Escalas › Equipe.

## O que existe na Etapa 6.4b (n8n e assistente de IA)
- "Explicar com IA" na grade da escala e "Resumo com IA" nos indicadores: a IA só explica, com os nomes trocados por "Pessoa 1"...
- Desligado por padrão: precisa da chave no servidor (`infra/deploy/ativar_ia.sh`), do admin ligar e de um limite de gasto do mês.
- Avisos para o n8n (escala publicada, entrada pendente, resumo semanal, entrega pronta) lidos com uma chave de serviço; cada um
  nasce desligado e nada é enviado pelo MercadoPilot. Tela: Configuração › Automação e IA.

## O que existe na Etapa 7.1 (Contabilidade: base)
- Painel da contabilidade, competência do mês com uma entrega de Folha por loja, e a entrega com o caminho em preparação → em conferência
  → pronta → baixada → confirmada.
- Planilha de conferência do ponto como arquivo da entrega, em versões que nunca são sobrescritas, com assinatura e registro de quem baixou.
- Pendências (conversa entre empresa e contabilidade), códigos do Domínio, prazo da folha e o perfil Contabilidade, que só vê este módulo.
- O arquivo no layout do Domínio vem na etapa 7.2, com o layout oficial enviado pela contabilidade.

## Suporte: códigos de tela
- Cada tela tem um código fixo no padrão de suporte SysOrdem (`MPI-INV-02`), definido em `frontend/src/lib/telas.ts`.
  Rota nova sem código faz o teste `telas.test.ts` falhar; códigos nunca mudam nem são reaproveitados.
- O selo no rodapé ("Tela MPI-INV-02 · v1.0.0") copia para o suporte a tela, a rota modelo (sem ids), a versão,
  a organização, a loja, o perfil e a hora. Erro inesperado mostra a tela de erro com o código da tela e do erro.
- Ainda não há "Preciso de ajuda" nem envio de chamados para a Central SysOrdem (próximos passos do padrão).

## Segurança
Nunca versionar `.env`, tokens ou credenciais SysOrdem. `ERP_ADAPTER=mock` é o padrão; `real`
só após homologação e autorização explícita.
