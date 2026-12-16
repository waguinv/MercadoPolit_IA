import { Link, useSearchParams } from "react-router-dom";

import { Badge, EmptyState, Loaded, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { useUser } from "../../lib/auth";
import { dataBR, podeVerEscalas, type Pessoa } from "../../lib/escalas";
import {
  AVISO_PONTO, hojeISO, horas, mesAnterior, mesDe, nomeMes, SITUACAO_ESPELHO,
  type DiaEspelho, type Espelho, type Totais,
} from "../../lib/ponto";

import { AbasEscalas, ComLoja, useLoja } from "../escalas/comum";

const SEMANA = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
const diaSemana = (iso: string) => SEMANA[new Date(`${iso}T12:00:00`).getDay()];

/** PON-04: espelho do mês de uma pessoa, para o gestor conferir. */
export function EspelhoPage() {
  const loja = useLoja();
  const [busca, setBusca] = useSearchParams();
  const mes = busca.get("mes") ?? mesDe(hojeISO());
  const pessoa = busca.get("pessoa") ?? "";
  const mudar = (p: string, m: string) => setBusca(p ? { pessoa: p, mes: m } : { mes: m });
  return (
    <Shell title="Espelho de ponto" subtitle="Dia a dia do mês de uma pessoa" back="/escalas/fechamento" icon="escalas">
      <AbasEscalas atual="mes" />
      <ComLoja estado={loja}>
        {(lojaId) => <Escolha lojaId={lojaId} pessoa={pessoa} mes={mes} mudar={mudar} />}
      </ComLoja>
    </Shell>
  );
}

function Escolha({ lojaId, pessoa, mes, mudar }: {
  lojaId: string; pessoa: string; mes: string; mudar: (p: string, m: string) => void;
}) {
  const equipe = useLoad(() => api<Pessoa[]>(`/stores/${lojaId}/workforce/employees?include_inactive=true`), [lojaId]);
  return (
    <>
      <div className="row">
        <label className="grow">
          Pessoa
          <select value={pessoa} onChange={(e) => mudar(e.target.value, mes)}>
            <option value="">Escolha…</option>
            {(equipe.data ?? []).map((p) => <option key={p.id} value={p.id}>{p.full_name}</option>)}
          </select>
        </label>
        <label className="grow">Mês<input type="month" value={mes} onChange={(e) => e.target.value && mudar(pessoa, e.target.value)} /></label>
      </div>
      {pessoa
        ? <Carrega caminho={`/stores/${lojaId}/workforce/timesheet/${pessoa}?month=${mes}`} />
        : <EmptyState icon="escalas" title="Escolha a pessoa" text="O espelho mostra, dia a dia, o previsto na escala, as marcações e as horas apuradas." />}
    </>
  );
}

function Carrega({ caminho, meu }: { caminho: string; meu?: boolean }) {
  const dados = useLoad(() => api<Espelho>(caminho), [caminho]);
  return <Loaded state={dados}>{(e) => <VerEspelho e={e} meu={meu} />}</Loaded>;
}

/** PON-07: o próprio espelho, no celular. */
export function MeuEspelhoPage() {
  const [busca, setBusca] = useSearchParams();
  const mes = busca.get("mes") ?? mesDe(hojeISO());
  return (
    <Shell title="Meu espelho" subtitle="Minhas marcações e horas do mês" back="/ponto" icon="escalas">
      <div className="row">
        <label className="grow">Mês<input type="month" value={mes} onChange={(e) => e.target.value && setBusca({ mes: e.target.value })} /></label>
        <button className="pequeno" onClick={() => setBusca({ mes: mesAnterior(mes) })}>Mês anterior</button>
      </div>
      <Carrega caminho={`/workforce/me/timesheet?month=${mes}`} meu />
      <Link to="/ponto/ajustes">Meus pedidos de ajuste</Link>
    </Shell>
  );
}

export function ResumoTotais({ t }: { t: Totais }) {
  const linhas: [string, string][] = [
    ["Previsto", horas(t.planned_minutes)],
    ["Trabalhado", horas(t.worked_minutes)],
    ["Além do previsto (dia normal)", horas(t.extra_minutes)],
    ["Em folga ou feriado", horas(t.special_minutes)],
    ["Noturno (relógio · hora reduzida)", `${horas(t.night_minutes)} · ${horas(t.night_reduced_minutes)}`],
    ["A menos que o previsto", horas(t.short_minutes)],
    ["Saldo do período", horas(t.balance_minutes)],
    ["Dias trabalhados", String(t.days_worked)],
    ["Faltas (injustificadas · justificadas · em análise)", `${t.faltas_injustificadas} · ${t.faltas_justificadas} · ${t.faltas_em_analise}`],
    ["Atrasos registrados", String(t.atrasos)],
  ];
  return (
    <ul className="plain">
      {linhas.map(([k, v]) => <li key={k} className="line row between"><span>{k}</span><strong>{v}</strong></li>)}
    </ul>
  );
}

function VerEspelho({ e, meu }: { e: Espelho; meu?: boolean }) {
  const user = useUser();
  const visiveis = e.days.filter((d) => d.status !== "sem_escala" || d.punches.length > 0);
  const semEscala = e.days.length - visiveis.length;
  return (
    <>
      <section className="card stack-tight">
        <strong className="break">{e.full_name} · {e.store_name}</strong>
        <span>{nomeMes(e.month)} · tolerância de {e.tolerance_minutes} min por marcação</span>
        {e.closed && <span className="notice ok">Mês fechado: estes números estão na versão entregue.</span>}
        {e.totals.pending > 0 && (
          <span className="notice warn">
            {e.totals.pending} dia(s) para decidir ou corrigir: ficam fora das horas até a decisão.{" "}
            {podeVerEscalas(user) && !meu
              ? <Link to={`/escalas/ocorrencias?inicio=${e.month}-01&fim=${ultimoDia(e.month)}`}>Ir para Ocorrências</Link>
              : <>O gestor ou o DP decide esses dias; depois eles entram nas horas.{" "}
                {meu && <Link to="/ponto/ajustes">Pedir ajuste</Link>}</>}
          </span>
        )}
      </section>
      <section className="card">
        <strong>Totais do mês</strong>
        <ResumoTotais t={e.totals} />
      </section>
      <section className="card">
        <strong>Dia a dia</strong>
        {semEscala > 0 && <p className="muted small">{semEscala} dia(s) sem escala publicada e sem marcação não aparecem.</p>}
        <ul className="plain">
          {visiveis.map((d) => <LinhaDia key={d.day} d={d} meu={meu && !e.closed} />)}
        </ul>
      </section>
      <ul className="plain muted small">{e.notes.map((n) => <li key={n}>{n}</li>)}</ul>
      {!e.notes.includes(AVISO_PONTO) && <p className="muted small">{AVISO_PONTO}</p>}
    </>
  );
}

function ultimoDia(mes: string): string {
  const [a, m] = mes.split("-").map(Number);
  return `${mes}-${String(new Date(a, m, 0).getDate()).padStart(2, "0")}`;
}

function LinhaDia({ d, meu }: { d: DiaEspelho; meu?: boolean }) {
  const s = SITUACAO_ESPELHO[d.status];
  return (
    <li className="item">
      <div className="row between">
        <span className="item__nome grow">
          <span>{dataBR(d.day)} · {diaSemana(d.day)}{d.holiday ? ` · ${d.holiday}` : ""}</span>
          <small>{d.planned}</small>
        </span>
        <Badge status={s.tom} label={s.label} />
      </div>
      {d.punches.length > 0 && <span className="small">{d.punches.join(" · ")}</span>}
      {d.worked_minutes !== null && d.status !== "falta" && (
        <span className="small">
          Trabalhado {horas(d.worked_minutes)}
          {d.extra_minutes ? ` · além do previsto ${horas(d.extra_minutes)}` : ""}
          {d.special_minutes ? ` · em ${d.special_reason} ${horas(d.special_minutes)}` : ""}
          {d.short_minutes ? ` · a menos ${horas(d.short_minutes)}` : ""}
          {d.night_minutes ? ` · noturno ${horas(d.night_minutes)} (reduzida ${horas(d.night_reduced_minutes)})` : ""}
        </span>
      )}
      {d.status_text && <span className="small muted">{d.status_text}</span>}
      {d.decisions.length > 0 && <span className="small">Decisão: {d.decisions.join(", ")}</span>}
      {d.alerts.map((a) => <span key={a} className="small notice warn">{a}</span>)}
      {meu && (d.status === "pendente" || d.status === "falta") && (
        <Link className="small" to={`/ponto/ajustes?dia=${d.day}`}>Pedir ajuste deste dia</Link>
      )}
    </li>
  );
}
