# Módulo Contabilidade (central de entregas ao escritório contábil)

Pedido do dono em 2026-12-15. Especificação; as regras gerais do projeto continuam valendo (`MERCADOPILOT_AI_ARQUITETURA.md`, `CLAUDE.md`).

## 1. Objetivo
Um lugar único onde a empresa **prepara, confere e entrega** ao escritório contábil tudo o que ele precisa, mês a mês, e acompanha
o que já foi entregue. Começa com a **folha** (dados do módulo Escalas e Ponto, no formato do **Domínio**) e já nasce preparado para
receber **fiscal** e **contábil** depois, sem refazer a base.

- Funciona no **celular e no computador** (decisão do dono, 2026-12-15): no celular, cartões empilhados e ações grandes; no computador,
  painel em colunas, tabelas largas e gráficos lado a lado. Mesmas telas, layout que se adapta.
- **Não escreve no ERP** e não envia nada sozinho a sistemas de terceiros: gera arquivos que a contabilidade baixa e importa no Domínio.
- Entrega só quantidades (horas, dias, ocorrências). **Salários e valores** ficam com a contabilidade, que calcula a folha.

## 2. Conceitos da base (genéricos para folha, fiscal e contábil)
| Conceito | O que é |
|---|---|
| **Competência** | Mês de referência (AAAA-MM) por empresa (CNPJ). Tem situação: aberta, em conferência, fechada, entregue, reaberta |
| **Área** | Folha, Fiscal ou Contábil. Cada área tem suas entregas dentro da competência |
| **Entrega** | Um pacote da área na competência (ex.: "Folha 2026-12 — loja Centro"), com responsável, prazo e situação: em preparação → em conferência → pronta → baixada pela contabilidade → confirmada pela contabilidade. Pode voltar com pendência |
| **Arquivo da entrega** | Arquivo gerado (ex.: TXT do Domínio, CSV de conferência, PDF de espelhos). **Nunca sobrescrito:** gerar de novo cria nova versão, com data, quem gerou e assinatura de conteúdo (hash) |
| **Pendência** | Conversa curta sobre a entrega (pergunta da contabilidade, resposta da empresa), com situação aberta/resolvida |
| **Fonte** | Módulo que produz os dados da área (Folha ← Escalas e Ponto; Fiscal e Contábil ← futuros). Cada fonte se registra na base com seus geradores e validações |
| **Destino (exportador)** | Formato do sistema da contabilidade. Primeiro: **Domínio**. Outros podem entrar sem mexer nas fontes |
| **De-para** | Tabela de códigos do destino: código da empresa no Domínio, código de cada empregado, código de cada rubrica/evento. Configurável, por área e destino |

Tudo com tenant aplicado no servidor, auditoria de cada mudança e geração idempotente.

## 3. Quem acessa
| Perfil | Pode |
|---|---|
| **Contabilidade** (perfil novo, para o escritório contábil) | Ver o painel e as entregas das empresas liberadas; baixar arquivos; marcar como baixado/confirmado; abrir pendências. Não vê telas operacionais (estoque, ponto do dia) nem CPF completo |
| Admin | Tudo: configurar de-para, prazos, liberar o acesso da contabilidade, reabrir competência com motivo |
| Gerente | Conferir e marcar como pronta a entrega da sua loja; responder pendências |
| Auditor | Só leitura |

## 4. Painel (dashboard)
Moderno, limpo, com as cores da marca (`tokens.css`), adaptado a celular e computador:
- **Faixa da competência:** mês atual, dias até o prazo de cada área, situação geral.
- **Cartões por área** (Folha ativa; Fiscal e Contábil aparecem como "em breve" só como informação, sem botão que não funciona):
  situação, o que falta, botão para a entrega.
- **Indicadores da folha** (do mês e tendência de 6 meses, por loja): horas extras 50% e 100%, horas noturnas, faltas, atrasos,
  saldo do banco de horas, funcionários com alerta de escala.
- **Pendências e bloqueios:** funcionário sem código no Domínio, marcações sem tratamento, mês de ponto não fechado, pendência aberta da contabilidade.
  Cada item leva ao lugar de resolver ("Ir para Funcionários", "Ir para Pedidos de ajuste").
- **Histórico de entregas** com versões de arquivos e quem baixou.

## 5. Folha → Domínio (primeira entrega)
1. O gerente fecha o mês do ponto (Escalas e Ponto, etapa 6.5).
2. A entrega de Folha da competência mostra a conferência: totais por funcionário e por evento, com os bloqueios acima.
3. Sem bloqueios, o admin ou gerente marca como **pronta**; o sistema gera o **arquivo de lançamentos no layout do Domínio**
   (importação de arquivo texto de lançamentos, menu Utilitários > Importação do Domínio Folha) e um CSV de conferência.
4. A contabilidade baixa, importa no Domínio e marca **confirmada**, ou abre pendência.
5. Correção depois de entregue: reabrir com motivo e gerar nova versão; a anterior fica guardada. O Domínio pede para excluir os
   lançamentos antes de importar de novo: o aviso aparece na tela da nova versão.

O layout exato (posições e tamanhos dos campos) **não será inventado**: será implementado a partir do layout oficial do Domínio enviado pela
contabilidade e conferido com um arquivo de exemplo, com testes que comparam o arquivo gerado caractere a caractere.

## 6. O que precisamos da contabilidade (para a etapa 7.2)
1. O **layout oficial** "Importação de Arquivo Texto — de Lançamentos" do Domínio Folha, na versão que eles usam (solução 8813 da Central de
   Soluções Domínio), ou a confirmação de que é esse.
2. Um **arquivo de exemplo** que já importou certo no Domínio deles (pode ser com dados fictícios).
3. O **código da empresa** no Domínio para cada CNPJ.
4. O **código de cada empregado** no Domínio.
5. A **tabela de rubricas (eventos)** que usam para: hora extra 50%, hora extra 100%, adicional noturno, faltas (dias e horas), atrasos,
   DSR a descontar, e o que mais quiserem receber (ex.: abonos).
6. Se lançam em **horas** (formato HH:MM ou decimal) ou em quantidade de dias, por rubrica.
7. O **prazo** do mês para receber a folha (ex.: até o dia 25 ou até o dia 2 do mês seguinte).
8. Quem do escritório terá acesso (para criar os logins do perfil Contabilidade).

## 7. Preparado para fiscal e contábil (futuro, não implementado)
- **Fiscal:** notas de entrada já conferidas no Recebimento (chave de acesso e XML), devoluções a fornecedor; saídas viriam do ERP, somente leitura.
- **Contábil:** perdas e avarias, consumo interno e inventário (diferenças), como relatórios de apoio aos lançamentos.
- Cada uma entra como **nova fonte** e, se preciso, **novo exportador**, usando as mesmas competências, entregas, versões, pendências e painel.
  Nenhuma decisão de formato fiscal/contábil foi tomada: será definida com a contabilidade quando chegar a hora.

## 8. Etapas propostas (depois da 6.5 do Escalas e Ponto)
| Etapa | Entrega | Códigos de tela |
|---|---|---|
| **7.1** Base | Competências, áreas, entregas, versões de arquivo, pendências, de-para, perfil Contabilidade | `CTB-01` painel, `CTB-02` competência, `CTB-03` entrega, `CTB-04` de-para e acesso |
| **7.2** Folha → Domínio | Conferência da folha, arquivo no layout do Domínio + CSV, ciclo pronta → baixada → confirmada | usa `CTB-03` |
| **7.3** Painel completo | Indicadores e tendência da folha, bloqueios com caminho, versão para computador e celular conferida | usa `CTB-01` |

A 7.1 pode começar antes da 6.5 (não depende dos cálculos); a 7.2 depende da 6.5 e dos materiais da seção 6.
