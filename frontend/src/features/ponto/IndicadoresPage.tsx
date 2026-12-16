import { useSearchParams } from "react-router-dom";

import { AssistenteIA } from "../../components/AssistenteIA";
import { Loaded, Secao, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import type { RespostaIA } from "../../lib/assistente";
import { dataBR } from "../../lib/escalas";
import { hojeISO, horas, somaDias, valorIndicador, type Indicador, type Indicadores } from "../../lib/ponto";

import { AbasEscalas, ComLoja, useLoja } from "../escalas/comum";
import { ResumoTotais } from "./EspelhoPage";

/** PON-06: indicadores do período com a fórmula e os números de cada um à vista. */
export function IndicadoresPage() {
  const loja = useLoja();
  const [busca, setBusca] = useSearchParams();
  const fim = busca.get("fim") ?? hojeISO();
  const inicio = busca.get("inicio") ?? somaDias(fim, -6);
  return (
    <Shell title="Indicadores" subtitle="Cobertura, pontualidade, faltas e horas" back="/escalas/hoje" icon="escalas">
      <AbasEscalas atual="indicadores" />
      <ComLoja estado={loja}>
        {(lojaId) => (
          <>
            <div className="row">
              <label className="grow">De<input type="date" value={inicio} max={fim}
                onChange={(e) => e.target.value && setBusca({ inicio: e.target.value, fim })} /></label>
              <label className="grow">Até<input type="date" value={fim} min={inicio}
                onChange={(e) => e.target.value && setBusca({ inicio, fim: e.target.value })} /></label>
            </div>
            <Conteudo lojaId={lojaId} inicio={inicio} fim={fim} />
          </>
        )}
      </ComLoja>
    </Shell>
  );
}

function Cartao({ titulo, i, unidade }: { titulo: string; i: Indicador; unidade: string }) {
  return (
    <div className={`grade-resumo__item ${i.value === null ? "" : i.value >= 95 ? "bom" : i.value >= 80 ? "atencao" : "ruim"}`}>
      <strong>{valorIndicador(i)}</strong>
      <span>{titulo}</span>
      <small className="muted">{i.denominator ? `${i.numerator} de ${i.denominator} ${unidade}` : "sem base no período"}</small>
    </div>
  );
}

function Conteudo({ lojaId, inicio, fim }: { lojaId: string; inicio: string; fim: string }) {
  const dados = useLoad(
    () => api<Indicadores>(`/stores/${lojaId}/workforce/indicators?start=${inicio}&end=${fim}`),
    [lojaId, inicio, fim],
  );
  return (
    <Loaded state={dados}>
      {(d) => {
        const t = d.totals;
        return (
          <>
            <p className="muted small">
              {dataBR(d.start)} a {dataBR(d.end)} · {d.closed_days} dia(s) encerrado(s) com escala publicada
            </p>
            <AssistenteIA titulo="Resumo com IA" botao="Resumir o período"
              explicacao="A IA lê só os números abaixo (sem nomes) e aponta o que mais pede atenção. Não sugere punição nem desconto."
              pedir={() => api<RespostaIA>(`/assistant/stores/${lojaId}/weekly-summary?start=${inicio}&end=${fim}`, { method: "POST" })} />
            <section className="card grade-resumo" aria-label="Indicadores principais">
              <Cartao titulo="cobertura planejada" i={d.coverage_planned} unidade="min" />
              <Cartao titulo="cobertura realizada" i={d.coverage_actual} unidade="min" />
              <Cartao titulo="pontualidade" i={d.punctuality} unidade="entradas" />
            </section>
            <section className="card">
              <ul className="plain">
                <li className="line row between"><span>Minutos de posto descobertos (realizado)</span><strong>{horas(d.uncovered_minutes)}</strong></li>
                <li className="line row between"><span>Faltas injustificadas</span><strong>{t.faltas_injustificadas}</strong></li>
                <li className="line row between"><span>Faltas justificadas</span><strong>{t.faltas_justificadas}</strong></li>
                <li className="line row between"><span>Faltas em análise</span><strong>{t.faltas_em_analise}</strong></li>
                <li className="line row between"><span>Entradas pendentes sem decisão</span><strong>{d.pending}</strong></li>
                <li className="line row between"><span>Coberturas registradas</span><strong>{d.substitutions}</strong></li>
              </ul>
            </section>

            {d.sectors.length > 0 && (
              <Secao marca="loja" titulo="Por setor" aberta resumo={`${d.sectors.length} setor(es)`}>
                <ul className="plain">
                  {d.sectors.map((s) => (
                    <li key={s.sector_id} className="line">
                      <strong>{s.sector_name}</strong>: planejada {valorIndicador(s.coverage_planned)} · realizada{" "}
                      {valorIndicador(s.coverage_actual)} · descoberto {horas(s.uncovered_minutes)}
                    </li>
                  ))}
                </ul>
              </Secao>
            )}

            <Secao marca="escalas" titulo="Horas do período" resumo={`Trabalhado ${horas(t.worked_minutes)}`}>
              <ResumoTotais t={t} />
            </Secao>

            <Secao marca="ajuda" titulo="Como cada número é calculado" resumo="Fórmulas e limites">
              <ul className="plain small">
                <li className="line"><strong>Cobertura planejada:</strong> {d.coverage_planned.formula}.</li>
                <li className="line"><strong>Cobertura realizada:</strong> {d.coverage_actual.formula}.</li>
                <li className="line"><strong>Pontualidade:</strong> {d.punctuality.formula}.</li>
                {d.notes.map((n) => <li key={n} className="line">{n}</li>)}
              </ul>
            </Secao>
          </>
        );
      }}
    </Loaded>
  );
}
