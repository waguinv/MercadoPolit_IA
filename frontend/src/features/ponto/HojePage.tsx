import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { Badge, ErrorBox, Loaded, Loading, Secao, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { useUser } from "../../lib/auth";
import { newClientKey } from "../../lib/countQueue";
import { dataBR, duracao, hhmm, hhmmFim, podeEditarEscalas } from "../../lib/escalas";
import {
  AVISO_PONTO, horaJornada, ROTULO_LOCAL, ROTULO_MARCACAO, SITUACAO,
  type Candidatos, type DiaLoja, type Lacuna, type PessoaDia,
} from "../../lib/ponto";

import { AbasEscalas, ComLoja, useAcao, useLoja } from "../escalas/comum";

/** PON-02: o dia da loja — quem entra, quem está, entradas pendentes, faltas decididas e faixas em risco. */
export function HojePage() {
  const loja = useLoja();
  const [busca, setBusca] = useSearchParams();
  const dia = busca.get("dia") ?? "";
  return (
    <Shell title="Hoje" subtitle="Presença, pendências e cobertura do dia" back="/escalas/periodos" icon="escalas">
      <AbasEscalas atual="hoje" />
      <ComLoja estado={loja}>
        {(lojaId) => (
          <Dia lojaId={lojaId} dia={dia} mudarDia={(d) => setBusca(d ? { dia: d } : {})} />
        )}
      </ComLoja>
      <p className="muted small">{AVISO_PONTO} Marcação que falta é pendência, não falta: só o gestor decide.</p>
    </Shell>
  );
}

function Dia({ lojaId, dia, mudarDia }: { lojaId: string; dia: string; mudarDia: (d: string) => void }) {
  const estado = useLoad(
    () => api<DiaLoja>(`/stores/${lojaId}/workforce/day${dia ? `?day=${dia}` : ""}`),
    [lojaId, dia],
  );
  const [cobrir, setCobrir] = useState<Lacuna | null>(null);
  return (
    <Loaded state={estado}>
      {(d) => {
        const conta = (s: string) => d.people.filter((p) => p.status === s).length;
        const risco = d.gaps.filter((g) => g.when !== "passado");
        const decidir = d.people.filter((p) => p.needs_decision.length > 0).length;
        return (
          <>
            <label>
              Dia
              <input type="date" value={d.day} onChange={(e) => e.target.value && mudarDia(e.target.value)} />
            </label>
            <p className="muted small">
              {d.day === d.today ? `Hoje, ${dataBR(d.day)}` : dataBR(d.day)}
              {d.now_minute !== null ? ` · atualizado às ${hhmm(d.now_minute)}` : ""}
              {d.published ? ` · escala publicada, revisão ${d.revision}` : ""}
              {` · tolerância de ${d.tolerance_minutes} min por marcação`}
              {" · "}<button type="button" className="link" onClick={() => void estado.reload()}>Atualizar</button>
            </p>
            {!d.published && (
              <p className="notice warn">
                Não há escala publicada para este dia.{" "}
                <Link to="/escalas/periodos">Ir para Escalas</Link>
              </p>
            )}
            {d.published && (
              <section className="card grade-resumo" aria-label="Resumo do dia">
                <div className={`grade-resumo__item ${conta("entrada_pendente") ? "atencao" : "bom"}`}><strong>{conta("entrada_pendente")}</strong><span>entradas pendentes</span></div>
                <div className="grade-resumo__item"><strong>{conta("trabalhando") + conta("em_intervalo")}</strong><span>na loja agora</span></div>
                <div className={`grade-resumo__item ${conta("falta") ? "ruim" : "bom"}`}><strong>{conta("falta")}</strong><span>faltas decididas</span></div>
                <div className={`grade-resumo__item ${risco.length ? "atencao" : "bom"}`}><strong>{risco.length}</strong><span>faixas em risco</span></div>
              </section>
            )}
            {decidir > 0 && (
              <p className="notice warn">
                {decidir} pessoa(s) com marcação para conferir.{" "}
                <Link to={`/escalas/ocorrencias?inicio=${d.day}&fim=${d.day}`}>Ir para Ocorrências</Link>
              </p>
            )}

            {d.gaps.length > 0 && (
              <Secao marca="sino" titulo="Faixas abaixo do mínimo" aberta={risco.length > 0}
                resumo={risco.length ? `${risco.length} agora ou mais tarde` : "Só no que já passou"}>
                <ul className="plain">
                  {d.gaps.map((g) => (
                    <li key={`${g.sector_id}${g.start_minute}`} className="item item--linha">
                      <span className="item__nome">
                        {g.sector_name} · {hhmm(g.start_minute)} às {hhmmFim(g.end_minute)}
                        <small>mínimo {g.required}, presentes {g.present}{g.when === "agora" ? " · agora" : g.when === "passado" ? " · já passou" : ""}</small>
                      </span>
                      {g.when !== "passado" && d.day >= d.today && (
                        <button className="pequeno" onClick={() => setCobrir(g)}>Buscar cobertura</button>
                      )}
                    </li>
                  ))}
                </ul>
              </Secao>
            )}
            {cobrir && (
              <Cobertura lojaId={lojaId} dia={d} lacuna={cobrir} aoFechar={() => setCobrir(null)}
                aoRegistrar={async () => { setCobrir(null); await estado.reload(); }} />
            )}

            {d.people.length > 0 && (
              <section className="card">
                <strong>Equipe do dia</strong>
                <ul className="plain">
                  {d.people.map((p) => <LinhaPessoa key={p.employee_id} p={p} />)}
                </ul>
              </section>
            )}

            {d.substitutions.length > 0 && (
              <section className="card">
                <strong>Coberturas registradas</strong>
                <ul className="plain">
                  {d.substitutions.map((s) => (
                    <li key={s.id} className="line">
                      {s.substitute_name} cobre {s.sector_name} das {hhmm(s.start_minute)} às {hhmmFim(s.end_minute)}
                      {s.kind === "chamar_de_folga" ? ` (de folga, ${duracao(s.extra_minutes)} a mais)` : " (remanejada)"}
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </>
        );
      }}
    </Loaded>
  );
}

function LinhaPessoa({ p }: { p: PessoaDia }) {
  const s = SITUACAO[p.status];
  const fora = p.punches.some((m) => m.location_status === "fora");
  return (
    <li className="item">
      <div className="row between">
        <span className="item__nome grow">
          <span className="break">{p.full_name}</span>
          <small>
            {p.sector_name ?? ""}
            {p.start_minute !== null && p.end_minute !== null ? ` · ${p.shift_code} ${hhmm(p.start_minute)}–${hhmmFim(p.end_minute)}` : ""}
          </small>
        </span>
        <Badge status={s.tom} label={s.label} />
      </div>
      <span className="small">{p.status_text}</span>
      {p.punches.length > 0 && (
        <span className="small muted">
          {p.punches.map((m) => `${ROTULO_MARCACAO[m.kind]} ${horaJornada(m.minute)}`).join(" · ")}
          {fora ? " · uma marcação fora do raio da loja" : ""}
          {p.punches.some((m) => m.location_status === "sem_localizacao") ? ` · ${ROTULO_LOCAL.sem_localizacao}` : ""}
        </span>
      )}
      {p.occurrences.length > 0 && (
        <span className="small">Decisão: {p.occurrences.map((o) => o.label + (o.minutes ? ` (${o.minutes} min)` : "")).join(", ")}</span>
      )}
    </li>
  );
}

function Cobertura({ lojaId, dia, lacuna, aoFechar, aoRegistrar }: {
  lojaId: string; dia: DiaLoja; lacuna: Lacuna; aoFechar: () => void; aoRegistrar: () => Promise<void>;
}) {
  const user = useUser();
  const pode = podeEditarEscalas(user);
  const q = `day=${dia.day}&sector_id=${lacuna.sector_id}&start=${lacuna.start_minute}&end=${lacuna.end_minute}`;
  const cands = useLoad(() => api<Candidatos>(`/stores/${lojaId}/workforce/coverage-candidates?${q}`), [q]);
  const acao = useAcao();
  const [aceito, setAceito] = useState<string | null>(null);
  const [pedido] = useState(newClientKey);
  const ausente = dia.people.find((p) =>
    (p.status === "entrada_pendente" || p.status === "falta") && p.sector_id === lacuna.sector_id);

  return (
    <section className="card stack" aria-label="Buscar cobertura">
      <div className="row between">
        <strong className="grow">Cobrir {lacuna.sector_name}, {hhmm(lacuna.start_minute)} às {hhmmFim(lacuna.end_minute)}</strong>
        <button className="pequeno" onClick={aoFechar}>Fechar</button>
      </div>
      {cands.data === null && !cands.error && <Loading />}
      {cands.error && <ErrorBox message={cands.error} retry={cands.reload} />}
      {cands.data && (
        <>
          {cands.data.candidates.length === 0 && (
            <p className="muted">Ninguém habilitado em {lacuna.sector_name} está livre nesse horário.</p>
          )}
          <ul className="plain">
            {cands.data.candidates.map((c) => (
              <li key={c.employee_id} className="item">
                <div className="row between">
                  <span className="item__nome grow break">{c.full_name}</span>
                  <Badge status={c.ok ? "approved" : "rejected"} label={c.ok ? (c.kind === "remanejar" ? "Pode remanejar" : "Pode vir de folga") : "Não pode"} />
                </div>
                <span className="small">{c.text}</span>
                {c.ok && pode && (
                  <>
                    <label className="check">
                      <input type="checkbox" checked={aceito === c.employee_id}
                        onChange={(e) => setAceito(e.target.checked ? c.employee_id : null)} />
                      Combinei com a pessoa e ela aceitou
                    </label>
                    <button className="primary pequeno" disabled={aceito !== c.employee_id || acao.ocupado}
                      onClick={() => void acao.rodar(async () => {
                        await api(`/stores/${lojaId}/workforce/substitutions`, {
                          method: "POST",
                          body: {
                            day: dia.day, sector_id: lacuna.sector_id, start_minute: lacuna.start_minute,
                            end_minute: lacuna.end_minute, substitute_id: c.employee_id,
                            absent_employee_id: ausente?.employee_id ?? null, accepted: true, client_request_id: pedido,
                          },
                        });
                        await aoRegistrar();
                      })}>
                      Registrar cobertura
                    </button>
                  </>
                )}
              </li>
            ))}
          </ul>
          {acao.erro && <ErrorBox message={acao.erro} />}
          <p className="muted small">{cands.data.note}</p>
        </>
      )}
    </section>
  );
}
