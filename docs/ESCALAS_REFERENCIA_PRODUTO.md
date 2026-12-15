<!-- Referência de produto recebida do dono em 2026-12-15 (arquivo de memória "SysOrdem | Gestão de escalas e assiduidade").
     Copiada sem alteração. Decisões do dono que prevalecem sobre ela: docs/MODULO_ESCALAS_PONTO.md, seção 2. -->

# SysOrdem | Gestão de escalas e assiduidade

Memória do projeto • referência inicial de 15/12/2026 • idioma pt-BR

## Mandato do produto

Desenvolva um produto da SysOrdem para várias empresas, com uma ou mais unidades por empresa. O Cristal Supermercados é o piloto. A plataforma deve responder a três perguntas do gestor.

- Quem trabalha, descansa ou está em intervalo em cada horário?
- Onde uma falta ou um atraso deixa a operação descoberta e quem pode cobrir?
- Quais ajustes são necessários antes de publicar uma escala viável?

O objetivo é manter os postos essenciais cobertos, respeitar os descansos e reduzir improvisos. A redução de faltas é uma hipótese a medir. Não trate a mudança de jornada como garantia de resultado.

## Como trabalhar neste repositório

- Antes de editar, leia as instruções locais, documentação, dependências, autenticação, modelo de dados, migrações e testes. Mapeie o que já existe e preserve alterações em andamento.
- Reutilize a arquitetura, os componentes e o isolamento entre empresas existentes. Não presuma linguagem, banco, nuvem ou endpoints. Evite reescrever módulos prontos.
- Se não houver código, proponha a arquitetura e confirme as escolhas estruturais antes de adotá-las. Avance no domínio, exemplos e testes que não dependam delas.
- Trabalhe em entregas pequenas. Para cada uma, indique o fluxo afetado, implemente, execute os comandos reais de validação disponíveis e relate arquivos alterados, resultados e pendências em português.
- Mantenha esta memória curta. Registre decisões estáveis e comandos verificados aqui. Guarde detalhes mutáveis na documentação do projeto. Nunca inclua credenciais, dados pessoais reais ou documentos de funcionários em exemplos, testes ou nesta memória.
- Não publique em produção, envie avisos reais, altere a folha ou apague dados por iniciativa própria.

## Piloto confirmado e limites das informações

| Parâmetro | Cristal Supermercados |
| --- | --- |
| Unidade | Marabá, PA, Brasil • America/Belem |
| Quadro total informado | 14 funcionários |
| Atendimento informado | 06h às 22h diariamente, inclusive domingos e feriados, sujeito a exceções |
| Estrutura | 2 caixas físicos |
| Mudança solicitada | 6×1 para 5×2 a partir de 16/12/2026, quarta-feira |
| Problema prioritário | Atrasos e faltas |
| Cenário de teste | 16 a 31/12/2026 e janeiro de 2027 |

Datas, efetivo, jornadas e convenções do piloto pertencem à configuração da unidade. Novas empresas começam sem esses valores. O horário comercial não autoriza automaticamente trabalho em feriado. Dois caixas físicos não significam dois operadores simultâneos durante todo o dia.

**Pendências para a escala real** — cadastrar vínculos, funções, habilitações, disponibilidade, carga contratual, intervalos, regime de compensação, afastamentos, equipe de abertura e fechamento, demanda por faixa, folgas anteriores e instrumentos coletivos aplicáveis. Confirmar se a gerência integra os 14. Permitir simulações identificadas enquanto houver lacunas.

## Acesso e separação dos clientes

- Modelar cliente, empresa e unidade conforme a estrutura existente. Uma conta pode ter permissões distintas por unidade. Exibir sempre empresa e unidade ativas. Trocar contexto deve limpar filtros, dados e seleções incompatíveis.
- Autorizar no servidor cada leitura, gravação, busca, relatório, exportação, arquivo e tarefa em segundo plano. Validar o vínculo com o recurso solicitado, inclusive por ID direto. Separar também caches e eventos. Negar por padrão.
- Perfis propostos: administração SysOrdem gerencia clientes sem acesso rotineiro a dados de pessoal. Administrador do cliente gerencia unidades e acessos. DP configura contratos e regras. Gestor organiza sua equipe. Funcionário consulta a própria escala e solicita ajustes.
- Restringir justificativas e anexos ao pessoal autorizado. No mural, exibir apenas identificação necessária, turnos e folgas. Não expor diagnóstico, motivo de ausência, telefone ou documento.
- Registrar autor, instante, empresa, unidade, ação, versão e alterações relevantes. Evitar conteúdo sensível nos registros técnicos. Definir retenção com o cliente.

## Modelo de domínio proposto

Adapte os nomes ao projeto. Não duplique cadastros existentes.

| Conjunto | Conteúdo mínimo |
| --- | --- |
| Organização | Empresa, unidade, fuso, setor, posto, calendário e exceções por data |
| Equipe | Pessoa, vínculo com vigência, lotação, função, habilitações, restrições funcionais e disponibilidade |
| Planejamento | Regime, turno, intervalo, demanda mínima e desejada por posto e faixa, preferências e bloqueios |
| Regras | Escopo, origem, cláusula, vigência, valor, severidade, versão e validação pelo DP |
| Escala | Período, revisão, estado, alocação, folga, intervalo, cobertura e conflitos |
| Execução | Marcação observada, fonte, ocorrência, justificativa, substituição, troca, decisão e histórico |

Use minutos inteiros para durações. Registre instantes com fuso e preserve a data local da jornada. Use intervalos com início inclusivo e fim exclusivo. Trate virada de dia, semana, mês e ano. Preserve os parâmetros usados em cada versão publicada.

## Fluxo do gestor

1. Selecionar empresa, unidade e período. Guiar o cadastro de contratos, calendário, demanda e turnos. Mostrar o que falta e permitir salvar um rascunho.
2. Exibir grade semanal ou mensal com pessoas nas linhas e datas nas colunas. Mostrar saldo por pessoa e cobertura por faixa. Oferecer edição por teclado e toque, legenda textual e filtros por setor, função e conflito.
3. Gerar uma sugestão ou preencher manualmente. Permitir fixar alocações, recalcular o restante e desfazer mudanças. Comparar versões antes de aceitar.
4. Validar, revisar e publicar. Bloquear publicação com conflitos obrigatórios ou dados críticos ausentes. Identificar pessoa, data, faixa, motivo e ação possível. Alertas de preferência admitem decisão registrada.
5. Publicar uma revisão imutável em operação atômica. Detectar edição concorrente. Mudanças posteriores geram nova revisão com justificativa e diferenças. Preservar histórico e permitir consultar a escala válida na data.
6. Disponibilizar escala individual no celular, mural A4 por setor e exportação para planilha com período, unidade, legenda e revisão. Identificar rascunhos em toda saída.
7. Na tela “Hoje”, destacar próximos turnos, entradas pendentes, ausências confirmadas, intervalos e postos em risco. Abrir a ação “Buscar cobertura” diretamente no problema.

## Motor de escala e cobertura

- Manter o cálculo separado da interface. Usar o mesmo validador na geração, edição, troca, substituição, importação e publicação. Revalidar no servidor antes de gravar decisões.
- Suportar inicialmente 5×2 e 6×1 com vigência por vínculo. Configurar ciclo, semana de referência, folgas consecutivas ou separadas, descanso dominical, limites e compensação. Não presumir folga fixa aos sábados e domingos.
- Na transição, carregar dias trabalhados, cargas, últimos descansos e domingos anteriores suficientes para todas as regras. Considerar também compromissos posteriores já cadastrados. Não zerar contagens em 16/12 nem em 01/01.
- Dividir o dia em faixas a cada alteração de demanda, início ou fim de jornada, intervalo e ausência. Contar apenas pessoas disponíveis, habilitadas e efetivamente alocadas. Uma pessoa não cobre dois postos ao mesmo tempo.
- Priorizar restrições obrigatórias, cobertura mínima, redução de horas adicionais, estabilidade dos horários, equilíbrio de domingos e preferências, nessa ordem. Explicar critérios de desempate. Não usar histórico de faltas para distribuir turnos punitivos.
- Se não houver solução completa, preservar o melhor rascunho possível e listar lacunas em postos e minutos. Distinguir inviabilidade comprovada de limite de tempo da busca. Nunca inventar disponibilidade ou flexibilizar regra obrigatória silenciosamente.
- Exemplo de mensagem: “Caixa • 18/12 • 18h às 19h • mínimo 2, disponíveis 1. Há um intervalo nessa faixa. Ver alternativas.”

### Simulação do piloto, sem valor de contrato

Com 14 pessoas trabalhando cinco dias em uma semana completa, há 70 jornadas e 28 folgas, média de 10 pessoas trabalhando por dia. Essa média não determina a distribuição diária nem a cobertura simultânea.

Somente se os 14 vínculos forem de 44h semanais com distribuição uniforme válida, a capacidade será de 616h semanais e 528 minutos trabalhados por pessoa/dia. Com 60 minutos de intervalo não computado, testar abertura 06h–15h48, intermediário 09h–18h48 e fechamento 12h12–22h. Escalonar intervalos. Testar 4/2/4 como hipótese, sem fixar como regra.

Um caixa contínuo das 06h às 22h demanda 112 horas de cobertura semanal. Dois contínuos demandam 224 horas. Calcular a demanda real por faixa e incluir preparação e fechamento quando informados.

## Regras trabalhistas configuráveis

Trate as referências abaixo como pontos de partida para o DP validar por vínculo, local e data. Confira vigência, enquadramento, aditivos, acordos da empresa e legislação municipal. Regra ausente, vencida ou conflitante exige revisão. Não anuncie certificação automática de conformidade.

- [CLT](https://www.planalto.gov.br/ccivil_03/decreto-lei/del5452compilado.htm) — verificar arts. 58, 59, 66, 67, 71, 73, 386 e 468. Modelar jornada, compensação, descanso entre jornadas, descanso semanal, intervalos, trabalho noturno, revezamentos específicos e mudança contratual. Validar descansos em conjunto.
- [Lei 10.101/2000](https://www.planalto.gov.br/ccivil_03/leis/l10101compilado.htm) — arts. 6º e 6º-A. Verificar domingos e feriados no comércio, incluindo regras específicas mais protetivas.
- [CCT PA000516/2025 no Mediador](https://mediador.trabalho.gov.br/sistemas/mediador/Resumo/ResumoVisualizar?nrSolicitacao=MR029359%2F2025) — comércio varejista de gêneros alimentícios em Marabá, 01/05/2025 a 30/04/2027. Conferir cláusulas 28 e 30. Para o piloto sob essa convenção, exigir confirmação do acordo coletivo aplicável para feriados e limitar a saída dos empregados a 21h em 24 e 31/12, incluindo tarefas de fechamento.
- Registrar referência, documento e decisão do DP. Nunca aplicar a convenção de Marabá globalmente. Troca de regra deve indicar quais escalas futuras precisam de revisão.

## Atrasos, faltas e substituições

1. Separar escala prevista, marcações recebidas e decisão do gestor. Manter dados originais. Uma marcação ausente gera pendência, pois pode haver falha de sincronização.
2. Após tolerância configurada, destacar a entrada pendente e simular impacto na cobertura. Permitir registrar atraso, saída antecipada, falta em análise, justificada ou injustificada e correção de ponto. Exigir revisão humana antes de classificar a ausência.
3. Para cobrir a lacuna, buscar primeiro pessoas habilitadas presentes cuja realocação preserve o setor de origem. Depois avaliar alternativas disponíveis respeitando jornada, descanso e permissões. Mostrar impacto, horas adicionais e conflitos.
4. Registrar solicitação, aceite quando necessário, aprovação e período efetivamente coberto. Revalidar os dois setores. Sem alternativa, manter alerta visível. Nunca alterar o turno original para ocultar um atraso.
5. Não automatizar punição, desconto, envio à folha ou convocação. O módulo de acompanhamento não substitui um sistema oficial de registro de ponto.

### Indicadores com cálculo reproduzível

- Cobertura mínima (%) = 100 × soma dos minutos de postos atendidos, limitados à demanda de cada faixa, dividida pelos minutos de postos exigidos. Exibir planejado e realizado separadamente.
- Pontualidade (%) = 100 × entradas no prazo conforme tolerância vigente divididas pelas entradas avaliáveis com registro validado. Exibir pendências à parte.
- Faltas injustificadas = jornadas distintas com decisão final injustificada. Separar justificadas, parciais e pendentes. Mostrar também minutos descobertos e tempo até a substituição.
- Exibir período, filtros e denominadores. Sem base válida, mostrar “Sem dados”. Não esconder lacunas com excesso de pessoal em outra faixa.

## Entregas sugeridas

1. **Primeira entrega vertical** — acesso por empresa e unidade, equipe fictícia, turnos, demanda, grade manual, validação de sobreposição e cobertura, rascunho e testes de isolamento.
2. **Operação do piloto** — regras com vigência, transição 6×1 para 5×2, geração assistida, revisão, publicação, mural e consulta individual.
3. **Assiduidade** — tela Hoje, ocorrências, cobertura emergencial, trocas, histórico e indicadores.
4. **Evolução comercial** — avaliar integração com SysOrdem ERP e ponto mediante documentação real. Usar vendas agregadas por faixa para sugerir demanda somente após validação do gestor. Prever importação repetível sem duplicar dados. Não tornar o ERP obrigatório.

## Testes de aceitação indispensáveis

| Cenário | Resultado esperado |
| --- | --- |
| Usuário da empresa A usa ID, arquivo ou exportação da B | Acesso negado sem revelar dados da B |
| Outra empresa abre uma unidade | Não herda equipe, horários ou CCT do Cristal |
| Mudança em 16/12 com histórico incompleto | Permite simular e sinaliza o histórico necessário antes da publicação |
| Saída às 22h e retorno às 06h com mínimo de 11h | Detecta 8h de descanso e bloqueia |
| Jornada 06h–15h48 com 60 min de pausa | Calcula 528 minutos líquidos |
| Dois caixas exigidos e um operador em pausa por 30 min sem substituto | Aponta 30 minutos de posto descoberto |
| Um único funcionário habilitado para dois setores simultâneos | Conta em apenas um e aponta a outra lacuna |
| Regra local ativa em 24 ou 31/12 e saída às 22h | Bloqueia e informa o limite das 21h |
| Natal ou Ano-Novo sem acordo exigido confirmado | Impede publicar a alocação afetada |
| Falta de marcação seguida de sincronização repetida | Resolve a pendência sem duplicar evento nem criar falta automática |
| Substituição deixa outro setor abaixo do mínimo | Rejeita a mudança e explica o impacto |
| Dois gestores editam a mesma versão | Evita sobrescrita e solicita revisão das diferenças |
| Publicação corrigida e impressão do mural | Preserva revisão anterior e omite informações privadas |

**Critério de conclusão por entrega** — demonstrar o fluxo com dados sintéticos, testar permissões e casos de erro, validar celular e desktop quando houver interface, documentar alterações e informar o que não foi verificado. Não declarar o piloto pronto com cadastros fictícios.
