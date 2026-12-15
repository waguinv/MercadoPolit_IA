# Módulo Escalas e Ponto (ferramenta gerencial interna)

Decidido pelo dono em 2026-12-15. Este documento é a especificação do módulo; as regras gerais do projeto continuam valendo
(`MERCADOPILOT_AI_ARQUITETURA.md`, prompt mestre, `CLAUDE.md`).

## 1. O que é e o que não é
- **É** uma ferramenta **gerencial interna** para montar as escalas da loja, acompanhar o ponto dos funcionários e apurar horas.
- **Não é** o registro de ponto oficial da Portaria MTP 671/2021 (não é REP-C, REP-A nem REP-P). Não emite comprovante legal, AFD nem AEJ.
  Toda tela de ponto e todo relatório dizem: **"Controle interno. Não substitui o registro de ponto oficial."**
- Estabelecimento com **mais de 20 empregados** é obrigado a ter registro de ponto (CLT, art. 74, § 2º). Esta ferramenta não cumpre essa
  obrigação sozinha. Se um dia ela tiver de ser o ponto oficial, é outro projeto (registro no INPI, atestado técnico, comprovante assinado).
- **Não escreve no ERP** e não lê funcionários do ERP: o cadastro é feito na própria ferramenta.
- Valores calculados (horas extras, noturnas, banco de horas) são **apoio à gestão**. Antes de usar na folha, o contador valida as regras.

## 2. Decisões do dono (2026-12-15)
| Assunto | Decisão |
|---|---|
| Onde fica | Dentro do MercadoPilot: mesmo login, lojas, permissões, servidor e atualização automática |
| Marcações | O **funcionário marca no próprio celular**, pelo app |
| Escalas usadas | **Rodízio de domingo** (folgas semanais com revezamento aos domingos) |
| Cadastro dos funcionários | Feito na ferramenta, pelo gerente ou admin |

## 3. Quem faz o quê
| Perfil | Pode |
|---|---|
| **Funcionário** (perfil novo) | Marcar o próprio ponto; ver a própria escala, as próprias marcações e o espelho do mês; pedir ajuste de marcação |
| Gerente | Cadastrar funcionários da sua loja; montar e publicar escalas; ver o painel "agora"; tratar marcações e pedidos de ajuste; lançar atestados e abonos; fechar o mês |
| Admin | Tudo do gerente em todas as lojas; regras da organização (tolerâncias, feriados, adicionais) |
| Auditor | Só leitura |
| Operador | Nada do módulo, a não ser que também seja funcionário |

- Tenant e loja sempre aplicados no servidor. Funcionário só enxerga os próprios dados; pedir dado de outro responde 404.
- O funcionário entra com o próprio login (usuário e senha, como os demais). O acesso é criado no cadastro do funcionário.
- Segregação: o gerente não aprova o pedido de ajuste do próprio ponto.

## 4. Cadastros
- **Funcionário:** nome, loja, cargo, data de admissão (e de desligamento), jornada contratada (horas semanais, padrão 44h), sexo
  informado só para a regra de domingo do art. 386 (opcional e configurável, ver 5), acesso ao app (usuário ligado), situação (ativo, afastado, desligado).
  Desligado não é apagado: some das escalas futuras e mantém o histórico.
- **Turnos (modelos de horário):** nome e horários, por exemplo "Manhã 07:00–15:20 com almoço 11:00–12:00". Duração calculada sozinha.
- **Feriados:** nacionais já carregados; estaduais e municipais cadastrados por loja.
- **Regras da organização** (valores padrão da CLT, todos editáveis, pois a convenção coletiva pode mudar):
  tolerância de 5 min por marcação e 10 min por dia; hora extra 50%; domingo e feriado trabalhado sem folga compensatória 100%;
  adicional noturno 20% das 22h às 5h com hora de 52min30s; banco de horas ligado ou desligado e prazo de compensação (6 meses individual,
  12 meses por acordo coletivo); raio da loja para marcação.

## 5. Escalas com rodízio de domingo
- Grade da loja por período (semana ou mês): para cada funcionário e dia, um **turno**, **folga**, **feriado**, **férias**, **atestado** ou **afastamento**.
- **Gerador de rodízio:** o gerente escolhe os funcionários, o turno padrão e quantas pessoas precisa por domingo; o app sugere as folgas
  distribuindo os domingos de folga. O gerente pode ajustar à mão antes de publicar.
- **Publicar** a escala deixa ela visível para os funcionários. Mudança depois de publicada fica registrada (quem, quando, o quê) e avisa o funcionário.
- **Alertas da escala** (não bloqueiam; o gerente vê e decide, e o alerta fica registrado):
  - mais de 6 dias seguidos sem folga (folga semanal, CLT art. 67);
  - comércio: folga no domingo pelo menos **1 vez a cada 3 semanas** (Lei 10.101/2000, art. 6º, parágrafo único);
  - mulheres: folga no domingo a cada 15 dias (CLT art. 386), **ligado ou desligado nas regras**, conforme orientação do contador;
  - menos de 11h entre o fim de um turno e o início do próximo (CLT art. 66);
  - jornada do dia acima de 10h (8h + 2h extras, CLT art. 59);
  - intervalo menor que 1h em turno acima de 6h, ou menor que 15 min em turno de 4h a 6h (CLT art. 71);
  - horas da semana acima da jornada contratada;
  - trabalho em feriado (no comércio depende da convenção coletiva).
- **Cobertura:** quantas pessoas por dia e turno, para o gerente ver dia descoberto.

## 6. Marcação de ponto pelo celular
- Botão grande **"Marcar ponto"** na tela Início do funcionário, mostrando a próxima marcação esperada (entrada, saída para almoço, volta, saída).
- **A hora é sempre a do servidor**, nunca a do celular. Sem internet, a marcação não é aceita: a tela explica e pede para tentar de novo
  (evita marcação com hora falsa). Quando estiver offline, o app não finge que marcou.
- **Localização (opcional, por loja):** quando ligada, o app pede a localização no momento da marcação e grava se estava dentro do raio da loja.
  Fora do raio, a marcação é aceita e fica **sinalizada** para o gerente. Negar a localização também sinaliza.
- Foto (selfie) **fica para depois**: é dado biométrico pela LGPD e exige consentimento e guarda própria.
- Idempotente: tocar duas vezes não gera duas marcações (chave `client_request_id`); marcações a menos de 1 minuto da anterior pedem confirmação.
- **Marcação nunca é apagada nem alterada.** Correção é feita por:
  - **inclusão** de marcação esquecida, com motivo, por quem e quando;
  - **desconsideração** de marcação errada, com motivo (ela continua visível, riscada).
  Tudo auditado.
- **Pedido de ajuste:** o funcionário pede a inclusão ou desconsideração com motivo; o gerente aprova ou recusa.
- Comprovante simples na tela após marcar (dia, hora, tipo), sem valor legal.

## 7. Painel do gerente ("agora")
- Quem está trabalhando, quem está no almoço, quem **ainda não chegou** depois do horário da escala (atrasado ou falta), quem passou do horário de saída.
- Marcações sinalizadas (fora do raio, sem localização) e pedidos de ajuste pendentes.
- Entra no "Aguardando você" da tela Início.

## 8. Apuração e espelho
- Por dia: horário previsto x realizado, horas trabalhadas, atraso, saída antecipada, falta, horas extras (50% e 100%), horas noturnas,
  intervalo não cumprido, descanso de 11h não cumprido, dia sem marcação completa (ímpar).
- Tolerância aplicada conforme as regras (art. 58, § 1º).
- **Abonos:** atestado, declaração, folga concedida, férias, afastamento: lançados pelo gerente, com motivo e anexo opcional.
- **Banco de horas** (se ligado): saldo por funcionário, créditos e débitos, vencimento conforme o prazo configurado.
- **Fechamento do mês:** o gerente fecha o período; depois de fechado, mudança só reabrindo, com motivo e registro.
- **Espelho de ponto** por funcionário e mês, para imprimir ou salvar em PDF; o funcionário vê o próprio.
- **Resumo para o contador** em planilha (CSV): por funcionário, totais do mês. O formato exato depende do sistema de folha do contador.

## 9. Etapas propostas (uma migração por etapa, começando em `0013`)
| Etapa | Entrega | Códigos de tela |
|---|---|---|
| **6.1** Funcionários e regras | Perfil Funcionário; cadastro de funcionários com acesso; turnos; feriados; regras da organização | `FUN-01` lista, `FUN-02` funcionário, `FUN-03` turnos e feriados |
| **6.2** Escalas | Grade da escala, gerador de rodízio de domingo, alertas legais, publicação, "Minha escala" | `ESC-01` escalas, `ESC-02` escala da semana/mês, `ESC-03` minha escala |
| **6.3** Marcação | Marcar ponto pelo celular, localização opcional, comprovante, painel "agora" | `PON-01` marcar ponto, `PON-02` painel agora |
| **6.4** Tratamento | Inclusão e desconsideração, pedidos de ajuste, abonos e atestados | `PON-03` marcações do funcionário, `PON-04` pedidos de ajuste |
| **6.5** Apuração | Cálculo diário, banco de horas, fechamento do mês, espelho e resumo para o contador | `PON-05` espelho do mês, `PON-06` fechamento |

Cada etapa segue o checklist do `CLAUDE.md`: testes de regra, tenant, permissões e idempotência; quebra de propósito das regras críticas;
migração conferida; verificação no navegador em tamanho de celular; status atualizado separando verificado de NÃO verificado.

## 10. Em aberto (não bloqueia a etapa 6.1)
1. Convenção coletiva dos comerciários das lojas: percentuais, domingos, feriados e banco de horas. Até lá, valores padrão da CLT, editáveis.
2. Regra de domingo das mulheres (art. 386): ligar ou não, conforme o contador.
3. Coordenadas e raio de cada loja, e se a localização deve ficar ligada.
4. Sistema de folha do contador, para o formato do resumo.
5. Quantos funcionários por loja (para saber se a loja precisa de ponto oficial além desta ferramenta).
6. Selfie na marcação: só se o dono pedir, com consentimento LGPD.
