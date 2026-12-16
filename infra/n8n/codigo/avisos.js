// Lê os avisos novos (escala publicada, entrega pronta) e separa por canal. Guarda até onde já leu.
const memoria = $getWorkflowStaticData('global');
const resposta = $input.first().json;
memoria.after = resposta.next_after;
const site = 'https://gestor.sysordemsistemas.com.br';
const saida = [];
for (const ev of resposta.events || []) {
  const d = ev.data || {};
  if (ev.kind === 'escala_publicada') {
    const ini = (d.inicio || '').split('-').reverse().join('/');
    const fim = (d.fim || '').split('-').reverse().join('/');
    saida.push({ json: { canal: 'telegram', texto:
      `${d.correcao ? 'Escala corrigida' : 'Escala publicada'} na ${d.loja}: ${ini} a ${fim}` +
      ` (revisão ${d.revisao}, ${d.pessoas} pessoas). Cada pessoa vê a sua em Minha escala.` } });
  } else if (ev.kind === 'entrega_contabil_pronta') {
    const [a, m] = (d.competencia || '').split('-');
    saida.push({ json: { canal: 'email',
      assunto: `Folha ${m}/${a} da ${d.loja} pronta para baixar`,
      texto: `A entrega da folha ${m}/${a} da ${d.loja} está pronta no MercadoPilot.\n` +
        `Abra: ${site}${d.caminho}\n\nMensagem automática: não responda este e-mail.` } });
  }
}
return saida;
