# Padrão visual SysOrdem (telas)

Aprovado pelo dono em 2026-12-17 para todos os sistemas SysOrdem. Implementação de referência: MercadoPilot
(`frontend/src/components/ui.tsx`, `frontend/src/styles.css`, `frontend/src/lib/menu.ts`). As cores vêm só de `tokens.css`,
copiado sem alteração do `sysordem-dashbord`: não invente cores.

## Princípios
1. **A pessoa sabe onde está e o que falta.** Toda tela diz o nome dela, tem saída (Voltar ou menu) e mostra a situação com selos
   (**Pronto**, **Falta**, **Opcional**) em vez de parágrafos.
2. **Um botão principal por tela ou cartão.** Verde SysOrdem (`button.primary`). O resto é botão contornado ou link.
3. **Pouco texto.** Título curto, uma linha de subtítulo e, quando precisa, uma dica de uma ou duas frases no começo da tela.
   Explicação longa vai para dentro da seção que a pessoa abre.
4. **Celular primeiro, computador de verdade.** O mesmo código serve aos dois: no celular o menu fica embaixo; a partir de
   1024 px vira menu lateral fixo, e o conteúdo usa até 1040 px.
5. **Nada decorativo.** Todo botão funciona; nada de cor sem significado.

## Moldura (`Shell`)
- **Barra do topo branca e compacta** (64 px; 72 px no computador), fixa ao rolar: Voltar (ou o símbolo da marca na tela
  inicial), ícone da tela num quadrado com a cor do assunto a 12%, título (20 px; 24 px no computador) e subtítulo de uma linha.
  Botões da tela, quando houver, à direita (`acoes`).
- **Dica** (`help`): linha cinza com ícone de ajuda, no começo do conteúdo.
- **Menu de baixo (celular):** Início, Configuração (só administrador) e Minha conta. A aba fica marcada em todas as telas
  daquele grupo (ex.: Configuração › Automação marca Configuração).
- **Menu lateral (computador):** fundo verde institucional, símbolo e nome do app, módulos agrupados (Estoque, Equipe e ponto,
  Contabilidade, Conta), item atual em verde SysOrdem, e no rodapé a pessoa logada com o botão Sair. Os itens saem da mesma
  lista dos atalhos da tela Início (`lib/menu.ts`), para os dois nunca divergirem.
- Rodapé de toda tela: selo com o código da tela e a versão (suporte).

## Peças
| Peça | Uso |
|---|---|
| Cartão (`.card`) | Fundo branco, borda 1 px `--borda`, cantos 14 px, sombra mínima |
| Seção que abre (`Secao`) | Assunto com resumo de uma linha; com `estado`, mostra o selo e o visto verde quando pronto |
| Progresso (`Passos`) | Lista de passos de preparo: "N de M passos prontos", barra e botão **Continuar** para o próximo que falta |
| Selo (`.badge`) | Situação curta: ok (verde claro), warn (âmbar), danger (vermelho claro), neutral (cinza) |
| Aviso (`.notice`) | Caixa com fundo claro da cor do significado; nunca só cor: sempre texto |
| Campo | Rótulo em negrito pequeno acima; caixa de 48 px, borda 1,5 px; foco com borda verde-escura e halo verde |
| Botão | 48 px, cantos 10 px; principal verde SysOrdem com texto verde profundo; perigo vermelho |
| Filtros (`FilterChips`) | Botões em pílula no lugar de lista suspensa |
| Ficha (`.ficha`) | Dados de um cadastro em pares rótulo/valor; o que falta aparece em âmbar |
| Atalho da Início | Cartão com ícone num quadrado claro da cor do assunto, título e uma linha do que a pessoa vai fazer |

## Dados que vêm de outro sistema
Quando o dado já existe no ERP (ex.: nome, CNPJ e endereço da loja), a tela **traz do ERP** e mostra de onde veio
("Dados trazidos do SysOrdem ERP. Confira e toque em Salvar."). Nada é gravado sem a pessoa conferir e salvar.

## Ao aplicar em outro sistema SysOrdem
1. Copie `tokens.css` do `sysordem-dashbord`.
2. Copie a moldura (`Shell`, `MenuLateral`, `BottomNav`), `Secao`/`Passos` e o trecho de `styles.css` de moldura e peças.
3. Monte a lista de módulos por perfil num único arquivo (como `lib/menu.ts`) e use-a no menu e na tela inicial.
4. Confira em 375 px e em 1280 px antes de declarar pronto.
