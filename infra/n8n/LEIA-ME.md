# Fluxos do n8n para o MercadoPilot

Três fluxos prontos para importar no n8n que já roda na VPS. O n8n só **lê** avisos do MercadoPilot com uma chave de serviço; quem manda
a mensagem é o próprio n8n. Nada é decidido nem alterado pelo n8n.

| Arquivo | O que faz | Canal sugerido |
|---|---|---|
| `1_entrada_pendente.json` | A cada 10 minutos, avisa quem ainda não marcou a entrada depois da tolerância. Um aviso por pessoa e por dia, sem repetir. | Grupo do Telegram dos gestores e do DP |
| `2_avisos.json` | A cada 5 minutos: escala publicada ou corrigida (Telegram) e folha pronta para a contabilidade baixar (e-mail). | Telegram e e-mail noreply |
| `3_resumo_semanal.json` | Toda segunda às 7h: números da semana anterior por loja (cobertura, pontualidade, faltas, pendências). | E-mail noreply para o dono |

**Por que Telegram para os gestores:** é gratuito, o n8n já tem o nó pronto, o aviso chega no celular na hora e não depende de aprovação
de empresa. WhatsApp exige a API oficial do WhatsApp Business (conta Meta verificada, modelos de mensagem aprovados e custo por
conversa); pode substituir o Telegram depois, trocando só o último nó. **E-mail noreply** fica para o que não é urgente (contabilidade e
resumo da semana).

**Dados pessoais:** o aviso de entrada pendente traz o nome da pessoa. Use um grupo **fechado**, só com gestores e DP. Os outros avisos não
trazem nomes de funcionários.

## Antes de importar (uma vez)
1. **Chave do MercadoPilot:** no app, como administrador, **Configuração › Automação e IA › Chave do n8n › Criar**. A chave aparece uma vez:
   no n8n, crie uma credencial do tipo **Header Auth** com nome `X-Chave-Servico` e cole a chave no valor. Não mande a chave por chat.
2. **Telegram:**
   1. No Telegram, fale com **@BotFather**, envie `/newbot` e siga os passos. Ele entrega o token do robô.
   2. No n8n, crie uma credencial **Telegram API** e cole o token.
   3. Crie o grupo dos gestores, adicione o robô e mande uma mensagem qualquer no grupo.
   4. Descubra o número do grupo (começa com `-`): abra no navegador `https://api.telegram.org/bot<TOKEN>/getUpdates` e procure
      `"chat":{"id":-...`. Esse é o ID do grupo.
3. **E-mail noreply:** no n8n, crie uma credencial **SMTP** com os dados da conta noreply (servidor, porta, usuário e senha do seu
   provedor de e-mail).

## Importar e ligar
1. No n8n: **Workflows › Import from File** e escolha cada arquivo `.json` desta pasta.
2. Em cada fluxo, abra os nós e:
   - no nó HTTP, escolha a credencial **Header Auth** do passo 1;
   - no nó do Telegram, escolha a credencial e troque `COLOQUE_AQUI_O_ID_DO_GRUPO_DOS_GESTORES` pelo ID do grupo;
   - no nó de e-mail, escolha a credencial SMTP e troque `COLOQUE_AQUI_...` pelos e-mails certos.
3. No MercadoPilot, em **Configuração › Automação e IA**, ligue as automações que for usar (entrada pendente, escala publicada, resumo
   da semana, entrega pronta). Desligada, o endereço responde 409 e o fluxo para com erro: ligue antes de ativar o fluxo.
4. No n8n, ative (publique) cada fluxo. "Até onde já leu" e "sem repetir" só funcionam com o fluxo ativo; num teste manual eles não são
   guardados, então o teste manual pode repetir avisos.

## Para conferir
- Publique uma escala de teste: em até 5 minutos chega "Escala publicada" no grupo.
- Num dia com turno, deixe uma pessoa sem marcar a entrada: depois da tolerância, em até 10 minutos chega "Entrada pendente".
- Chave vazada ou n8n desligado: **Revogar** a chave na mesma tela do MercadoPilot.

## Para quem mexe no código
A lógica dos nós de código fica em `codigo/` e é conferida com dados fictícios por `node infra/n8n/testar_codigo.js`. Se mudar um
arquivo de `codigo/`, gere de novo os `.json` (o texto do código vai dentro do nó) e rode o teste.
