// Resumo da semana anterior por loja, em texto simples (os números vêm prontos do MercadoPilot).
const r = $input.first().json;
const pct = (x) => (x && x.valor_pct !== null && x.valor_pct !== undefined ? `${String(x.valor_pct).replace('.', ',')}%` : 'sem dado');
const data = (s) => s.split('-').reverse().join('/');
const linhas = (r.stores || []).map((s) => {
  const d = s.data;
  return `${s.store_name}\n` +
    `- Cobertura planejada: ${pct(d.cobertura_planejada)}; realizada: ${pct(d.cobertura_realizada)}\n` +
    `- Pontualidade: ${pct(d.pontualidade)}; atrasos: ${d.atrasos}\n` +
    `- Faltas: ${d.faltas_injustificadas} injustificadas, ${d.faltas_justificadas} justificadas, ${d.faltas_em_analise} em análise\n` +
    `- Pendências para decidir: ${d.pendencias}`;
});
return [{ json: {
  assunto: `Resumo da semana ${data(r.start)} a ${data(r.end)}`,
  texto: `Resumo da semana ${data(r.start)} a ${data(r.end)}\n\n${linhas.join('\n\n')}\n\n` +
    'Controle interno: não substitui o registro de ponto oficial. Mensagem automática: não responda.',
} }];
