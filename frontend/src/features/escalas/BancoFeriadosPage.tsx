import { useState } from "react";

import { EmptyState, FilterChips, Loaded, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { DIA_CURTO, dataBR, type BancoFeriados, type PessoaBanco } from "../../lib/escalas";
import { horas } from "../../lib/ponto";

import { AbasEscalas, ComLoja, useLoja } from "./comum";

/** ESC-08: banco de feriados da loja. Quem tem folga a receber e quem tirou folga antes de trabalhar o feriado. */
export function BancoFeriadosPage() {
  const loja = useLoja();
  return (
    <Shell title="Banco de feriados" subtitle="Horas de feriado trabalhado e folgas tiradas" back="/" icon="escalas"
      help="Cada feriado trabalhado vale as horas trabalhadas naquele dia; cada folga do feriado (FF) desconta um dia de trabalho do vínculo. Conta só as escalas publicadas; os rascunhos aparecem como previsão.">
      <AbasEscalas atual="banco" />
      <ComLoja estado={loja}>{(lojaId) => <Banco lojaId={lojaId} />}</ComLoja>
    </Shell>
  );
}

const dias = (n: number) => `${Math.abs(n)} ${Math.abs(n) === 1 ? "dia" : "dias"}`;
const diaSemana = (iso: string) => DIA_CURTO[(new Date(`${iso}T12:00:00`).getDay() + 6) % 7];

function situacao(min: number, d: number) {
  if (min > 0) return { classe: "ok", texto: `A receber: ${horas(min)} (${dias(d)})` };
  if (min < 0) return { classe: "danger", texto: `Deve: ${horas(-min)}` };
  return { classe: "", texto: "Em dia" };
}

function Banco({ lojaId }: { lojaId: string }) {
  const [filtro, setFiltro] = useState("todos");
  const banco = useLoad(() => api<BancoFeriados>(`/stores/${lojaId}/workforce/holiday-bank`), [lojaId]);
  return (
    <Loaded state={banco}>
      {(b) => {
        const lista = b.people.filter((p) =>
          filtro === "receber" ? p.balance_minutes > 0
          : filtro === "deve" ? p.balance_minutes < 0 || p.planned_balance_minutes < 0
          : filtro === "aprovar" ? p.pending_approval > 0
          : true);
        const aReceber = b.people.filter((p) => p.balance_minutes > 0).length;
        const devem = b.people.filter((p) => p.balance_minutes < 0).length;
        const pendentes = b.people.reduce((t, p) => t + p.pending_approval, 0);
        return (
          <>
            <div className="row" style={{ flexWrap: "wrap", gap: 8 }}>
              <span className="badge ok">{aReceber} com folga a receber</span>
              <span className="badge danger">{devem} devendo horas</span>
              {pendentes > 0 && <span className="badge warn">{pendentes} folga(s) aguardando o gerente</span>}
            </div>
            <FilterChips value={filtro} onChange={setFiltro} options={[
              { value: "todos", label: "Todos" },
              { value: "receber", label: "A receber" },
              { value: "deve", label: "Devem" },
              { value: "aprovar", label: "Aguardando aprovação" },
            ]} />
            {b.people.length === 0
              ? <EmptyState icon="escalas" title="Nenhum feriado trabalhado ainda" text="O banco aparece quando alguém trabalha num feriado ou tira folga de feriado numa escala." />
              : lista.length === 0
                ? <p className="muted">Ninguém nesta situação.</p>
                : <ul className="list">{lista.map((p) => <li key={p.employee_id}><CartaoPessoa p={p} /></li>)}</ul>}
          </>
        );
      }}
    </Loaded>
  );
}

function CartaoPessoa({ p }: { p: PessoaBanco }) {
  const agora = situacao(p.balance_minutes, p.balance_days);
  const previsto = situacao(p.planned_balance_minutes, p.planned_balance_days);
  const temRascunho = p.entries.some((e) => !e.published);
  return (
    <details className="card">
      <summary className="row between" style={{ cursor: "pointer" }}>
        <strong className="break">{p.full_name}</strong>
        <span className={`badge ${agora.classe}`}>{agora.texto}</span>
      </summary>
      {temRascunho && <p className="small">Contando os rascunhos: <span className={`badge ${previsto.classe}`}>{previsto.texto}</span></p>}
      <ul className="list small">
        {p.entries.map((e) => (
          <li key={`${e.day}-${e.kind}`} className="row between">
            <span>
              {diaSemana(e.day)} {dataBR(e.day)} · {e.kind === "feriado" ? `trabalhou no feriado (${e.holiday_name})` : "folga do feriado (FF)"}
              {!e.published && <span className="muted"> · rascunho</span>}
              {e.approved === false && <span className="badge warn"> aguardando o gerente</span>}
            </span>
            <strong style={{ color: e.minutes >= 0 ? "var(--positivo)" : "var(--negativo)" }}>{e.minutes >= 0 ? "+" : "-"}{horas(Math.abs(e.minutes))}</strong>
          </li>
        ))}
      </ul>
    </details>
  );
}
