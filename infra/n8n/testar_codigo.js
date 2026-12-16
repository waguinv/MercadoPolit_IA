// Testa a lógica dos nós de código fora do n8n (node infra/n8n/testar_codigo.js). Dados fictícios.
const fs = require('fs');
const path = require('path');
const assert = require('assert');
function roda(arquivo, entrada, memoria) {
  const corpo = fs.readFileSync(path.join(__dirname, 'codigo', arquivo), 'utf8');
  const fn = new Function('$input', '$getWorkflowStaticData', corpo);
  return fn({ first: () => ({ json: entrada }) }, () => memoria);
}
const mem = {};
const pend = { entries: [
  { store_id: 's1', store_name: 'Loja Centro', full_name: 'Pessoa Teste', sector_name: 'Caixa', shift: '06:00–14:20', late_minutes: 15 },
  { store_id: 's1', store_name: 'Loja Centro', full_name: 'Pessoa Dois', sector_name: null, shift: '07:00–15:20', late_minutes: 12 },
] };
let s = roda('entrada_pendente.js', pend, mem);
assert.strictEqual(s.length, 1);
assert.ok(s[0].json.texto.includes('Pessoa Teste (Caixa)') && s[0].json.texto.includes('Pessoa Dois, turno'));
assert.deepStrictEqual(roda('entrada_pendente.js', pend, mem), []); // não repete
assert.deepStrictEqual(roda('entrada_pendente.js', { entries: [] }, mem), []);
const m2 = {};
s = roda('avisos.js', { next_after: 7, events: [
  { seq: 6, kind: 'escala_publicada', data: { loja: 'Loja Centro', inicio: '2026-12-21', fim: '2026-12-27', revisao: 2, correcao: true, pessoas: 9 } },
  { seq: 7, kind: 'entrega_contabil_pronta', data: { loja: 'Loja Centro', competencia: '2026-12', area: 'folha', caminho: '/contabilidade/entregas/abc' } },
] }, m2);
assert.strictEqual(m2.after, 7);
assert.strictEqual(s[0].json.canal, 'telegram');
assert.ok(s[0].json.texto.startsWith('Escala corrigida na Loja Centro: 21/12/2026 a 27/12/2026'));
assert.strictEqual(s[1].json.canal, 'email');
assert.ok(s[1].json.assunto === 'Folha 12/2026 da Loja Centro pronta para baixar');
assert.ok(s[1].json.texto.includes('https://gestor.sysordemsistemas.com.br/contabilidade/entregas/abc'));
s = roda('resumo_semanal.js', { start: '2026-12-07', end: '2026-12-13', stores: [{ store_name: 'Loja Centro', data: {
  cobertura_planejada: { valor_pct: 98.5 }, cobertura_realizada: { valor_pct: null }, pontualidade: { valor_pct: 91 },
  atrasos: 3, faltas_injustificadas: 1, faltas_justificadas: 0, faltas_em_analise: 2, pendencias: 4 } }] }, {});
assert.ok(s[0].json.texto.includes('Cobertura planejada: 98,5%; realizada: sem dado'));
assert.strictEqual(s[0].json.assunto, 'Resumo da semana 07/12/2026 a 13/12/2026');
console.log('OK: 3 nós de código conferidos');
