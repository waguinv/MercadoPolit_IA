import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { Badge, ErrorBox, Loaded, Secao, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { gerePessoal, useUser } from "../../lib/auth";
import { newClientKey } from "../../lib/countQueue";
import { podeEditarEscalas } from "../../lib/escalas";
import { AVISO_PONTO, hojeISO, horas, mesAnterior, mesDe, nomeMes, type Fechamento, type Mes } from "../../lib/ponto";

import { AbasEscalas, ComLoja, useAcao, useLoja } from "../escalas/comum";
import { ResumoTotais } from "./EspelhoPage";

/** PON-05: totais do mês por pessoa, o que falta para fechar, fechar, reabrir e baixar a planilha de conferência. */
export function FechamentoPage() {
  const loja = useLoja();
  const [busca, setBusca] = useSearchParams();
  const mes = busca.get("mes") ?? mesAnterior(mesDe(hojeISO()));
  return (
    <Shell title="Fechamento do mês" subtitle="Conferir os totais e fechar o ponto" back="/escalas/hoje" icon="escalas">
      <AbasEscalas atual="mes" />
      <ComLoja estado={loja}>
        {(lojaId) => (
          <>
            <label>Mês<input type="month" value={mes} max={mesDe(hojeISO())} onChange={(e) => e.target.value && setBusca({ mes: e.target.value })} /></label>
            <Conteudo lojaId={lojaId} mes={mes} />
          </>
        )}
      </ComLoja>
      <p className="muted small">
        {AVISO_PONTO} O fechamento guarda os totais com uma assinatura; reabrir pede motivo e fechar de novo gera outra versão.
        Percentuais de hora extra, descontos e banco de horas ficam com a contabilidade.
      </p>
    </Shell>
  );
}

function Conteudo({ lojaId, mes }: { lojaId: string; mes: string }) {
  const user = useUser();
  const pode = podeEditarEscalas(user);
  const admin = gerePessoal(user);
  const dados = useLoad(() => api<Mes>(`/stores/${lojaId}/workforce/months/${mes}`), [lojaId, mes]);
  const acao = useAcao();
  const [conferi, setConferi] = useState(false);
  const [pedido, setPedido] = useState(newClientKey);
  const [motivo, setMotivo] = useState("");
  const [reabrindo, setReabrindo] = useState(false);

  async function baixar() {
    await acao.rodar(async () => {
      const texto = await api<string>(`/stores/${lojaId}/workforce/months/${mes}/csv`, { texto: true });
      const url = URL.createObjectURL(new Blob([texto], { type: "text/csv;charset=utf-8" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `ponto_${mes}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    });
  }

  return (
    <Loaded state={dados}>
      {(m) => (
        <>
          <section className="card stack-tight">
            <div className="row between">
              <strong className="grow">{nomeMes(m.month)} · {m.store_name}</strong>
              <Badge status={m.closing ? "approved" : m.can_close ? "open" : "in_review"}
                label={m.closing ? `Fechado (versão ${m.closing.version})` : m.can_close ? "Pronto para fechar" : "Aberto"} />
            </div>
            {m.blockers.map((b) => (
              <span key={b} className="notice warn">
                {b}{" "}
                {b.includes("Ocorrências") && <Link to={`/escalas/ocorrencias?inicio=${m.month}-01&fim=${fimDoMes(m.month)}`}>Ir para Ocorrências</Link>}
              </span>
            ))}
            {m.warnings.map((w) => <span key={w} className="notice warn">{w}</span>)}
            {m.closing && (
              <span className="small muted break">
                Fechado em {new Date(m.closing.closed_at).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" })} ·
                assinatura {m.closing.content_hash.slice(0, 16)}…
              </span>
            )}
          </section>

          {acao.erro && <ErrorBox message={acao.erro} />}

          {!m.closing && m.can_close && pode && (
            <section className="card stack">
              <label className="check">
                <input type="checkbox" checked={conferi} onChange={(e) => setConferi(e.target.checked)} />
                Conferi os totais de cada pessoa
              </label>
              <button className="primary" disabled={!conferi || acao.ocupado}
                onClick={() => void acao.rodar(async () => {
                  await api(`/stores/${lojaId}/workforce/closings`, { method: "POST", body: { month: mes, client_request_id: pedido } });
                  setPedido(newClientKey());
                  setConferi(false);
                  await dados.reload();
                })}>
                Fechar {nomeMes(m.month)}
              </button>
            </section>
          )}

          {m.closing && (
            <section className="card stack">
              <button className="primary" disabled={acao.ocupado} onClick={() => void baixar()}>Baixar planilha de conferência (CSV)</button>
              {admin && !reabrindo && <button onClick={() => setReabrindo(true)}>Reabrir o mês</button>}
              {admin && reabrindo && (
                <>
                  <label>
                    Motivo da reabertura (fica guardado)
                    <textarea rows={2} maxLength={300} value={motivo} onChange={(e) => setMotivo(e.target.value)} />
                  </label>
                  <div className="row">
                    <button type="button" className="voltar" onClick={() => setReabrindo(false)}>Cancelar</button>
                    <button className="grow" disabled={motivo.trim().length < 5 || acao.ocupado}
                      onClick={() => void acao.rodar(async () => {
                        await api(`/stores/${lojaId}/workforce/months/${mes}/reopen`, {
                          method: "POST", body: { reason: motivo.trim(), client_request_id: pedido },
                        });
                        setPedido(newClientKey());
                        setMotivo("");
                        setReabrindo(false);
                        await dados.reload();
                      })}>
                      Confirmar reabertura
                    </button>
                  </div>
                </>
              )}
              {!admin && <p className="muted small">Para mudar algo deste mês, o administrador ou o DP reabre o fechamento.</p>}
            </section>
          )}

          <section className="card">
            <strong>Totais da loja</strong>
            <ResumoTotais t={m.totals} />
          </section>

          <Secao marca="usuarios" titulo="Por pessoa" aberta resumo={`${m.people.length} pessoa(s)`}>
            <ul className="plain">
              {m.people.map((p) => (
                <li key={p.employee_id} className="item">
                  <div className="row between">
                    <span className="item__nome grow">
                      <span className="break">{p.full_name}</span>
                      <small>
                        Trabalhado {horas(p.totals.worked_minutes)} de {horas(p.totals.planned_minutes)} ·
                        além do previsto {horas(p.totals.extra_minutes)} · folga/feriado {horas(p.totals.special_minutes)} ·
                        noturno {horas(p.totals.night_minutes)}
                        {p.totals.faltas_injustificadas + p.totals.faltas_justificadas + p.totals.faltas_em_analise > 0
                          ? ` · ${p.totals.faltas_injustificadas + p.totals.faltas_justificadas + p.totals.faltas_em_analise} falta(s)` : ""}
                      </small>
                    </span>
                    {p.totals.pending > 0 && <Badge status="in_review" label={`${p.totals.pending} p/ decidir`} />}
                  </div>
                  <Link className="small" to={`/escalas/espelho?pessoa=${p.employee_id}&mes=${m.month}`}>Ver espelho</Link>
                </li>
              ))}
            </ul>
          </Secao>

          {m.history.length > 0 && (
            <Secao marca="ok" titulo="Histórico de fechamentos" resumo={`${m.history.length} versão(ões)`}>
              <ul className="plain">{m.history.map((h) => <LinhaHistorico key={h.id} h={h} />)}</ul>
            </Secao>
          )}
        </>
      )}
    </Loaded>
  );
}

function LinhaHistorico({ h }: { h: Fechamento }) {
  const quando = (iso: string) => new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
  return (
    <li className="line">
      Versão {h.version}: fechada em {quando(h.closed_at)} com {h.people} pessoa(s)
      {h.state === "reaberto" && h.reopened_at ? `; reaberta em ${quando(h.reopened_at)} (${h.reopen_reason})` : ""}.
    </li>
  );
}

function fimDoMes(mes: string): string {
  const [a, m] = mes.split("-").map(Number);
  return `${mes}-${String(new Date(a, m, 0).getDate()).padStart(2, "0")}`;
}
