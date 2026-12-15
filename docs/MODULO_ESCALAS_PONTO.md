# Módulo Escalas e Ponto (gestão de escalas e assiduidade)

Especificação do módulo. Base de produto: `docs/ESCALAS_REFERENCIA_PRODUTO.md` (referência recebida do dono em 2026-12-15).
As decisões da seção 2 prevalecem sobre a referência. As regras gerais do projeto continuam valendo (`CLAUDE.md`, arquitetura, prompt mestre).

## 1. O que é e o que não é
- **É** uma ferramenta gerencial interna para montar escalas viáveis, acompanhar presença, atrasos e faltas e apurar horas.
  Responde a três perguntas do gestor: quem trabalha, descansa ou está em intervalo em cada horário; onde uma falta ou atraso deixa a
  operação descoberta e quem pode cobrir; e quais ajustes são necessários antes de publicar a escala.
- **Não é** o registro de ponto oficial da Portaria MTP 671/2021 (não é REP-C, REP-A nem REP-P): não emite comprovante legal, AFD nem AEJ.
  Toda tela de ponto e todo relatório dizem: **"Controle interno. Não substitui o registro de ponto oficial."**
- **Não anuncia conformidade automática.** Regras são parâmetros que o DP valida; o sistema aponta conflitos, não certifica.
- **Não automatiza** punição, desconto, envio à folha nem convocação. Toda classificação de ausência e toda publicação passam por uma pessoa.
- **Não depende do ERP** nem escreve nele. Cadastro de pessoas é feito no app.
- Valores calculados são apoio à gestão; antes de usar na folha, o contador valida.

## 2. Decisões do dono (2026-12-15)
| Assunto | Decisão |
|---|---|
| Onde fica | **Dentro do MercadoPilot, como módulo isolado**: código e tabelas próprios, sem depender de estoque, recebimento ou ERP; reaproveita login, organizações, lojas, auditoria, servidor e atualização automática. Pode virar produto SysOrdem separado depois sem reescrita |
| Publicação em produção | **Vale a regra do projeto**: push no `main` com CI aprovado implanta sozinho (`CLAUDE.md`). A frase "não publique em produção por iniciativa própria" da referência não se aplica |
| Período 16 a 31/12/2026 | **Escala provisória em planilha** (simulação), gerada pelo motor e conferida pelo validador; o sistema entra depois |
| Marcações | O funcionário marca no próprio celular, pelo app |
| Cadastro de pessoas | Feito na ferramenta |
| Regras | **CLT**. O dono informou que não há convenção ou acordo aplicável (2026-12-15). Consequências: trabalho em feriado no comércio fica bloqueado (Lei 10.101, art. 6º-A); rodízio de domingos alternados (CLT art. 386) aplicado a todos por precaução, já que o cadastro não tem sexo e o sistema não deduz pelo nome. O limite de 21h em 24 e 31/12 foi mantido por cautela até o contador confirmar |
| Escala a validar agora | **5x2** (o Cristal muda de 6x1 para 5x2 em 16/12/2026). Suportar 5x2 e 6x1 desde o início, com vigência por vínculo |
| Coordenadas da loja | A partir do endereço da loja |
| Folha da contabilidade | **Domínio**, pelo módulo Contabilidade (`docs/MODULO_CONTABILIDADE.md`) |
| Automação e IA | **n8n e IA** na geração e no acompanhamento das escalas, com o desenho da seção 9. **O n8n já roda na VPS** (informado em 2026-12-15) |

## 3. Piloto (configuração da unidade, não do produto)
Cristal Supermercados, Marabá/PA, fuso America/Belem; 14 funcionários informados (7 operadores de caixa, 5 atendentes de padaria,
1 assistente administrativo, 1 repositor; nomes só no cadastro e na planilha, nunca no repositório); atendimento das 06h às 22h todos os dias, sujeito a exceções;
2 caixas físicos; mudança de 6x1 para 5x2 em 16/12/2026; problema prioritário: atrasos e faltas; cenário de teste: 16/12/2026 a 31/01/2027.
Uma empresa nova começa **sem** esses valores. Horário comercial não autoriza trabalho em feriado. Dois caixas físicos não significam
dois operadores o dia todo.

## 4. Acesso
- Organização (cliente) → loja (unidade), como já existe. Falta: **CNPJ por loja** e **perfil por loja**: uma pessoa pode ser gestora numa
  loja e funcionária em outra. Criar o vínculo usuário + loja + perfil, mantendo o perfil atual como padrão (sem quebrar o que existe).
- Perfis do módulo: **DP** (contratos e regras), **gestor** (sua equipe), **funcionário** (própria escala, próprio ponto, pedidos de ajuste),
  **contabilidade** (módulo Contabilidade). O administrador da organização gerencia lojas e acessos. A administração SysOrdem gerencia
  clientes sem acesso rotineiro a dados de pessoal.
- Tudo autorizado no servidor, inclusive por ID direto, exportação, arquivo e tarefa em segundo plano; negar por padrão; recurso de outra
  organização responde 404. A tela mostra sempre a loja ativa; trocar de loja limpa filtros e seleções.
- Justificativas e anexos só para pessoal autorizado. Mural e escala impressa mostram só identificação, turnos e folgas.

## 5. Modelo de dados (módulo isolado, tabelas próprias)
| Conjunto | Conteúdo mínimo |
|---|---|
| Unidade | Loja existente + CNPJ, endereço, latitude, longitude, raio; calendário e exceções por data; setores e postos (ex.: caixa, açougue, padaria, depósito) |
| Equipe | Pessoa; vínculo com vigência (admissão, desligamento, carga semanal, regime 5x2/6x1, intervalo); lotação; função; habilitações (postos que pode cobrir); restrições; disponibilidade; código no Domínio |
| Planejamento | Turnos (início, fim, intervalo); demanda mínima e desejada por posto e faixa de horário; preferências e bloqueios |
| Regras | Escopo (organização, loja, vínculo), origem (CLT, CCT, acordo), cláusula, vigência, valor, **severidade** (obrigatória bloqueia; preferência alerta com decisão registrada), versão, validação pelo DP |
| Escala | Período, revisão, estado (rascunho, publicada), alocações, folgas, intervalos, cobertura e conflitos; parâmetros usados guardados em cada revisão publicada |
| Execução | Marcação observada (fonte, hora do servidor, localização), ocorrência, justificativa, substituição, troca, decisão do gestor e histórico |

Regras de modelagem: durações em **minutos inteiros**; instantes com fuso, preservando a **data local da jornada** (turno que passa da
meia-noite pertence ao dia em que começou); intervalos com início incluído e fim excluído; virada de dia, semana, mês e ano testada.

## 6. Motor de escala e validador
- **Validador único**, separado da interface e do motor, usado na geração, edição, troca, substituição, importação e publicação, e repetido no
  servidor antes de gravar qualquer decisão. É a única fonte de verdade sobre regras.
- **Motor de geração:** otimização por restrições com **Google OR-Tools (CP-SAT)**, que informa se achou a melhor solução, se achou uma solução
  sem garantia de ótimo, se provou que não existe solução, ou se acabou o tempo. Essa distinção aparece para o gestor: "impossível com estas
  regras" é diferente de "não deu tempo de achar".
- Ordem de prioridade: restrições obrigatórias → cobertura mínima → menos horas adicionais → estabilidade de horários → equilíbrio de domingos
  → preferências. Critérios de desempate explicados. Histórico de faltas **nunca** usado para distribuir turnos piores.
- Sem solução completa: guarda o melhor rascunho e lista as lacunas por posto, faixa e minutos. Nunca inventa disponibilidade nem afrouxa
  regra obrigatória em silêncio.
- **Transição 6x1 → 5x2:** carrega dias trabalhados, últimas folgas e domingos anteriores suficientes; não zera contagens em 16/12 nem em 01/01.
  Com histórico incompleto, permite simular e exige o histórico antes de publicar.
- **Cobertura por faixa:** o dia é dividido a cada mudança de demanda, início ou fim de turno, intervalo ou ausência. Conta só quem está
  disponível, habilitado e alocado; uma pessoa não cobre dois postos ao mesmo tempo.
- Exemplo de mensagem: "Caixa • 18/12 • 18h às 19h • mínimo 2, disponíveis 1. Há um intervalo nessa faixa. Ver alternativas."

### Regras configuráveis (pontos de partida para o DP)
| Regra | Origem | Severidade padrão |
|---|---|---|
| 5x2: 5 dias de trabalho e 2 folgas por ciclo de 7 dias (semana de referência configurável) | Regime do vínculo | Obrigatória |
| 6x1: 6 dias e 1 folga | Regime do vínculo | Obrigatória |
| No máximo 6 dias seguidos sem folga | CLT art. 67 | Obrigatória |
| 11h entre jornadas | CLT art. 66 | Obrigatória |
| Intervalo de 1h acima de 6h; 15 min de 4h a 6h | CLT art. 71 | Obrigatória |
| Até 2h extras por dia; carga semanal do vínculo | CLT arts. 58 e 59 | Obrigatória |
| Domingo de folga ao menos 1 vez a cada 3 semanas no comércio | Lei 10.101/2000, art. 6º, par. único | Obrigatória |
| Trabalho em feriado no comércio só com autorização em convenção coletiva | Lei 10.101/2000, art. 6º-A | Obrigatória (bloqueia sem acordo confirmado) |
| Folga em domingo a cada 15 dias para mulheres | CLT art. 386 | Configurável pelo DP |
| Adicional noturno 22h–5h, hora de 52min30s | CLT art. 73 | Cálculo |
| Alteração de jornada sem prejuízo ao empregado | CLT art. 468 | Alerta na mudança de regime |
| Cristal: saída até 21h em 24 e 31/12, incluindo fechamento | CCT PA000516/2025 (Marabá), cláusulas 28 e 30 — **conferir** | Obrigatória só na unidade |

Troca de regra indica quais escalas futuras precisam de revisão.

## 7. Fluxo do gestor
1. Escolher loja e período; o app mostra o que falta cadastrar (contratos, calendário, demanda, turnos) e permite salvar rascunho.
2. Grade com pessoas nas linhas e datas nas colunas, saldo por pessoa e cobertura por faixa; edição por toque e teclado; legenda em texto;
   filtros por setor, função e conflito. Celular e computador.
3. Gerar sugestão ou preencher à mão; fixar alocações e recalcular o resto; desfazer; comparar versões.
4. Validar e publicar: conflito obrigatório ou dado crítico ausente bloqueia; alerta de preferência pede decisão registrada.
5. Publicação de uma vez (tudo ou nada), com detecção de edição concorrente; publicada não muda: correção gera nova revisão com motivo e
   diferenças; consulta da escala válida em qualquer data.
6. "Minha escala" no celular, mural A4 por setor e planilha, com período, loja, legenda e revisão; rascunho identificado em toda saída.
7. Tela **Hoje**: próximos turnos, entradas pendentes, ausências confirmadas, intervalos e postos em risco, com **Buscar cobertura** no problema.

## 8. Ponto, atrasos, faltas e substituições
- Marcação pelo celular com **hora do servidor**; sem internet não marca (a tela explica). Localização opcional por loja: fora do raio ou
  sem permissão, a marcação é aceita e sinalizada. Selfie fica para depois (LGPD). Marcação idempotente; nunca apagada nem alterada.
- Escala prevista, marcações recebidas e decisão do gestor ficam **separadas**; os dados originais são mantidos.
- **Marcação ausente vira pendência, não falta**: após a tolerância, a entrada pendente aparece com o impacto na cobertura. O gestor registra
  atraso, saída antecipada, falta em análise, justificada ou injustificada, ou correção de ponto. Nada é classificado sem revisão humana.
- Buscar cobertura: primeiro pessoas habilitadas presentes cuja saída não descubra o setor de origem; depois outras disponíveis, respeitando
  jornada, descanso e permissões; mostra impacto, horas adicionais e conflitos. Substituição que deixa outro setor abaixo do mínimo é recusada.
- Registra pedido, aceite, aprovação e período coberto. Nunca altera o turno original para esconder um atraso.

### Indicadores (fórmula visível, período, filtros e denominadores)
- Cobertura mínima (%) = 100 × minutos de postos atendidos (limitados à demanda da faixa) ÷ minutos de postos exigidos. Planejado e realizado separados.
- Pontualidade (%) = 100 × entradas no prazo (tolerância vigente) ÷ entradas avaliáveis com registro validado. Pendências à parte.
- Faltas injustificadas = jornadas com decisão final injustificada; justificadas, parciais e pendentes separadas; minutos descobertos e tempo até a substituição.
- Sem base válida: "Sem dados". Excesso de pessoas numa faixa não compensa falta em outra.

## 9. Automação (n8n) e IA
**Princípio:** a IA **não decide** se uma escala é legal e **não publica**. Quem gera é o motor de otimização; quem confere é o validador;
quem publica é o gestor. Um modelo de linguagem sozinho erra contas e restrições combinadas, e aqui um erro é uma infração trabalhista.

| Peça | Papel |
|---|---|
| **Motor + validador** (backend, Python, OR-Tools) | Gera o rascunho e confere cada regra. Fonte de verdade |
| **IA (Claude, pela API da Anthropic)** | Assistente do gestor: explica conflitos e lacunas em português simples; sugere ajustes ("trocar a folga de Ana de 18 para 19/12"), que só valem depois de passar pelo validador; lê o texto da convenção coletiva e **propõe** regras parametrizadas para o DP aprovar; resume a semana (atrasos, faltas, faixas críticas) com os números do sistema, sem inventar causas |
| **n8n** (automação) | Orquestra o que acontece fora da tela: gerar o rascunho do mês no dia combinado; lembrar o gestor de revisar e publicar; avisar o funcionário quando a escala dele for publicada ou alterada; avisar o gestor de entrada pendente após a tolerância; enviar o resumo semanal; avisar a contabilidade de entrega pronta |

Regras do desenho:
- O n8n **só fala com a API do MercadoPilot**, com credencial de serviço por organização e permissões mínimas; nunca acessa o banco direto.
  Toda ação dele passa pelas mesmas regras de tenant, validador e auditoria das telas.
- Envio de mensagem real (WhatsApp, e-mail) só depois que o dono ligar cada automação; mensagens a funcionários sem motivo de ausência,
  diagnóstico ou dado pessoal além do nome e do turno.
- Ações sensíveis do agente de IA no n8n usam **aprovação humana** antes de executar (recurso nativo do n8n).
- A chave da API da IA e as credenciais do n8n ficam só no servidor (arquivo de segredos ou cifradas no banco), nunca no Git ou no chat.
- Sem n8n ou sem IA, o módulo funciona inteiro pelas telas: eles aceleram, não são obrigatórios.

O n8n **já roda na VPS** (informado em 2026-12-15). Antes da etapa 6.4 falta: confirmar se é a mesma VPS do MercadoPilot e como ele chega
à API (rede interna ou HTTPS); qual canal de aviso (WhatsApp exige conta comercial e provedor, com custo); conta e limite de gasto da API da IA.

## 10. Etapas (uma migração por etapa, a partir de `0013`; códigos de tela novos)
| Etapa | Entrega | Telas |
|---|---|---|
| **6.1 Base** | Perfil por loja; perfis DP e Funcionário; loja com CNPJ, endereço e coordenadas; setores e postos; pessoas e vínculos com vigência, função, habilitações e carga; turnos com intervalo; calendário e feriados; regras com origem, vigência e severidade (CLT; CCT de Marabá só no Cristal). Testes de isolamento | `FUN-01` equipe, `FUN-02` pessoa, `ESC-01` turnos, postos e calendário, `ESC-02` regras |
| **6.2 Motor e grade** | Validador único em minutos; demanda por posto e faixa; grade manual (celular e computador); cobertura por faixa; rascunho; testes de aceitação da referência | `ESC-03` escalas, `ESC-04` grade |
| **6.3 Geração e publicação** | Motor OR-Tools; transição 6x1→5x2 com histórico; revisões imutáveis; publicação atômica com detecção de concorrência; mural A4; "Minha escala"; assistente de IA que explica conflitos (sugestões sempre revalidadas) | `ESC-05` comparar e publicar, `ESC-06` minha escala, `ESC-07` mural |
| **6.4 Assiduidade** | Marcação pelo celular; tela Hoje; pendências de entrada; ocorrências com decisão do gestor; buscar cobertura, trocas e substituições; primeiras automações n8n (após autorização) | `PON-01` marcar ponto, `PON-02` hoje, `PON-03` ocorrências |
| **6.5 Indicadores e fechamento** | Indicadores com fórmula; apuração (extras, noturnas, banco de horas); espelho; fechamento do mês; entrega à Contabilidade | `PON-04` espelho, `PON-05` fechamento, `PON-06` indicadores |

Critério de pronto de cada etapa: checklist do `CLAUDE.md` + fluxo demonstrado com dados fictícios + permissões e erros testados + celular e
computador conferidos + o que não foi verificado declarado. **O piloto não é declarado pronto com cadastro fictício.**

### Testes de aceitação obrigatórios (da referência)
Acesso cruzado entre empresas negado sem revelar dados; outra empresa não herda equipe, horários nem CCT do Cristal; mudança em 16/12 com
histórico incompleto simula e exige histórico para publicar; saída 22h e volta 06h detecta 8h de descanso e bloqueia; 06h–15h48 com 60 min
de pausa = 528 min; dois caixas exigidos e um operador em pausa de 30 min sem substituto = 30 min descobertos; uma pessoa habilitada em dois
setores conta em um só e aponta a outra lacuna; regra de 24 e 31/12 com saída às 22h bloqueia e informa 21h; Natal ou Ano-Novo sem acordo
confirmado impede publicar a alocação; marcação ausente seguida de sincronização repetida resolve a pendência sem duplicar nem criar falta;
substituição que deixa outro setor abaixo do mínimo é recusada com o impacto; dois gestores na mesma versão não se sobrescrevem; publicação
corrigida preserva a revisão anterior e o mural omite dados privados.

## 11. Escala provisória de 16/12/2026 a 05/01/2027 (fora do sistema)
Gerada em 2026-12-15 com OR-Tools e as 14 pessoas reais por setor (caixa, padaria, administrativo, reposição); conferida por validador
independente (522 conferências, nenhuma falha); 560 fórmulas recalculadas no Excel sem erro. Regras: 5x2 em ciclo de quarta a terça, 44h
(528 min/dia), no máximo 6 dias seguidos, 11h entre jornadas, domingos de folga alternados, feriados sem escala, saída até 21h em 24 e 31/12;
mínimos: caixa 2 na abertura e 2 no fechamento (domingo 1 em cada turno), padaria 1 na abertura e 1 no fechamento. Resultado: 10 ou 11 pessoas
em todos os dias, sábado incluído, e 6 em todos os domingos. O motor achou solução válida, mas não provou que é a melhor (limite de 120 s).
A planilha fica **fora do repositório** porque tem nomes reais. Premissas a confirmar na aba "Pendências".

## 12. Em aberto
1. O dono informou que não há convenção aplicável. A referência cita a CCT PA000516/2025 de Marabá; o contador deve confirmar se ela
   alcança a loja (convenção da categoria vale mesmo sem a empresa assinar). Até lá: feriado bloqueado e 21h em 24 e 31/12 por cautela.
2. Gerência fora dos 14? Histórico de folgas e do domingo 13/12 antes de 16/12; carga de cada contrato (presumido 44h);
   horário da padaria (o pão precisa estar pronto às 06h?) e do administrativo.
3. Demanda real por posto e faixa (o mínimo 4/1/4 da planilha é premissa).
4. Regra do art. 386 (mulheres): ligar ou não.
5. Endereço e CNPJ de cada loja.
6. n8n (já na VPS): mesma VPS do MercadoPilot? Canal de aviso? Conta da API de IA? (antes da 6.4)
7. Materiais do Domínio: `docs/MODULO_CONTABILIDADE.md`, seção 6.
