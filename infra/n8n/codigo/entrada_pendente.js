// Monta UM aviso por pessoa e por dia (não repete a cada 10 minutos). Entrada: resposta de /automation/pending-entries.
const memoria = $getWorkflowStaticData('global');
const hoje = new Date().toISOString().slice(0, 10);
if (memoria.dia !== hoje) { memoria.dia = hoje; memoria.avisados = []; }
const resposta = $input.first().json;
const novos = (resposta.entries || []).filter((e) => {
  const chave = `${e.store_id}|${e.full_name}|${e.shift}`;
  if (memoria.avisados.includes(chave)) return false;
  memoria.avisados.push(chave);
  return true;
});
if (novos.length === 0) return [];
const porLoja = {};
for (const e of novos) (porLoja[e.store_name] = porLoja[e.store_name] || []).push(e);
return Object.entries(porLoja).map(([loja, lista]) => ({
  json: {
    texto: `Entrada pendente na ${loja}:\n` + lista.map((e) =>
      `- ${e.full_name}${e.sector_name ? ` (${e.sector_name})` : ''}, turno ${e.shift}, ${e.late_minutes} min de atraso`
    ).join('\n') + '\nConfira na tela Hoje do MercadoPilot. Controle interno: não substitui o registro de ponto oficial.',
  },
}));
