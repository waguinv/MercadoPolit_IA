import { useState } from "react";
import { Link } from "react-router-dom";

import { Badge, Loaded, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { useUser } from "../../lib/auth";
import {
  ehContador, MEDIDAS_TENDENCIA, somaLojas, ultimoDiaDoMes, valorMedida,
  type IndicadoresFolha as Dados, type MedidaTendencia, type MesFolha, type TotaisFolha,
} from "../../lib/contabilidade";
import { podeVerEscalas } from "../../lib/escalas";
import { horas, nomeMes } from "../../lib/ponto";

const TODAS = "todas";
const mesCurto = (m: string) => nomeMes(m).split(" ")[0].slice(0, 3);

/** CTB-01, etapa 7.3: indicadores da folha do mês e tendência de 6 meses, por loja (só quantidades). */
export function IndicadoresFolha({ mes }: { mes: string }) {
  const dados = useLoad(() => api<Dados>(`/accounting/indicators?month=${mes}`), [mes]);
  return (
    <section className="card stack-tight">
      <strong>Indicadores da folha</strong>
      <Loaded state={dados}>{(d) => <Conteudo d={d} />}</Loaded>
    </section>
  );
}

function Conteudo({ d }: { d: Dados }) {
  const user = useUser();
  const [loja, setLoja] = useState(d.stores.length > 1 ? TODAS : d.stores[0]?.store_id ?? TODAS);
  const [medida, setMedida] = useState<MedidaTendencia>("extra_minutes");
  if (d.stores.length === 0) return <p className="muted small">Nenhuma loja ativa.</p>;
  const escolhida = d.stores.find((s) => s.store_id === loja);
  const atual: MesFolha = escolhida ? escolhida.current : d.total;
  const tendencia = escolhida ? escolhida.trend : somaLojas(d.stores);
  const pedidos = escolhida ? escolhida.adjustments_pending : d.stores.reduce((n, s) => n + s.adjustments_pending, 0);
  const vaiAoPonto = podeVerEscalas(user) && !ehContador(user);
  return (
    <>
      {d.stores.length > 1 && (
        <nav className="chips" aria-label="Loja dos indicadores">
          {[{ id: TODAS, nome: "Todas as lojas" }, ...d.stores.map((s) => ({ id: s.store_id, nome: s.store_name }))].map((o) => (
            <button key={o.id} type="button" className="chip" aria-pressed={o.id === loja} onClick={() => setLoja(o.id)}>{o.nome}</button>
          ))}
        </nav>
      )}
      <div className="row between">
        <span className="grow">{nomeMes(d.month)}</span>
        <SeloMes m={atual} />
      </div>
      {atual.totals ? <Quadros t={atual.totals} /> : (
        <p className="muted small">{atual.state === "nao_iniciado" ? "Este mês ainda não começou." : "Sem números deste mês."}</p>
      )}
      {(atual.totals?.pending_days ?? 0) > 0 && (
        <span className="notice warn">
          {atual.totals!.pending_days} dia(s) de {atual.totals!.people_pending} pessoa(s) para decidir: ficam fora das horas até a decisão.{" "}
          {vaiAoPonto && <Link to={`/escalas/ocorrencias?inicio=${d.month}-01&fim=${ultimoDiaDoMes(d.month)}`}>Ir para Ocorrências</Link>}
        </span>
      )}
      {pedidos > 0 && (
        <span className="notice warn">
          {pedidos} pedido(s) de ajuste das pessoas esperando decisão.{" "}
          {vaiAoPonto && <Link to={`/escalas/ocorrencias?inicio=${d.month}-01&fim=${ultimoDiaDoMes(d.month)}`}>Ir para Pedidos de ajuste</Link>}
        </span>
      )}
      <Tendencia meses={tendencia} medida={medida} mudar={setMedida} />
      <ul className="plain muted small">{d.notes.map((n) => <li key={n}>{n}</li>)}</ul>
    </>
  );
}

function SeloMes({ m }: { m: MesFolha }) {
  if (m.state === "fechado") return <Badge status="approved" label={m.version ? `Ponto fechado (versão ${m.version})` : "Ponto fechado"} />;
  if (m.state === "nao_iniciado") return <Badge status="closed" label="Não começou" />;
  return <Badge status="in_review" label="Parcial: ponto aberto" />;
}

function Quadros({ t }: { t: TotaisFolha }) {
  const quadros: [string, string, string?][] = [
    ["Além do previsto (dia normal)", horas(t.extra_minutes)],
    ["Em folga ou feriado", horas(t.special_minutes)],
    ["Noturno", horas(t.night_minutes), `hora reduzida ${horas(t.night_reduced_minutes)}`],
    ["Faltas", String(t.faltas_injustificadas + t.faltas_justificadas + t.faltas_em_analise),
      `${t.faltas_injustificadas} injust. · ${t.faltas_justificadas} just. · ${t.faltas_em_analise} em análise`],
    ["Atrasos registrados", String(t.atrasos)],
    ["Saldo do período", horas(t.balance_minutes), `${t.people} pessoa(s)`],
  ];
  return (
    <ul className="plain quadros-folha">
      {quadros.map(([rotulo, valor, detalhe]) => (
        <li key={rotulo} className="quadro-folha">
          <span className="small muted">{rotulo}</span>
          <strong>{valor}</strong>
          {detalhe && <small className="muted">{detalhe}</small>}
        </li>
      ))}
    </ul>
  );
}

function Tendencia({ meses, medida, mudar }: { meses: MesFolha[]; medida: MedidaTendencia; mudar: (m: MedidaTendencia) => void }) {
  const def = MEDIDAS_TENDENCIA.find((m) => m.id === medida)!;
  const valores = meses.map((m) => (m.totals ? valorMedida(m.totals, medida) : null));
  const maior = Math.max(1, ...valores.map((v) => v ?? 0));
  const fmt = (v: number) => (def.horas ? horas(v) : String(v));
  return (
    <div className="stack-tight">
      <label>
        Tendência de 6 meses
        <select value={medida} onChange={(e) => mudar(e.target.value as MedidaTendencia)}>
          {MEDIDAS_TENDENCIA.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
        </select>
      </label>
      <ul className="plain tendencia" aria-label={`Tendência: ${def.label}`}>
        {meses.map((m, i) => {
          const v = valores[i];
          const texto = v === null
            ? (m.state === "nao_iniciado" ? "não começou" : "ponto não fechado")
            : `${fmt(v)}${m.state === "fechado" ? "" : " (parcial)"}`;
          return (
            <li key={m.month} className="tendencia__linha" title={`${nomeMes(m.month)}: ${texto}`}>
              <span className="tendencia__mes">{mesCurto(m.month)}</span>
              <span className="tendencia__trilho">
                {v !== null && v > 0 && (
                  <span className={`tendencia__barra${m.state === "fechado" ? "" : " tendencia__barra--parcial"}`}
                    style={{ width: `${(v / maior) * 100}%` }} />
                )}
              </span>
              <span className={`tendencia__valor${v === null ? " muted" : ""}`}>{texto}</span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
