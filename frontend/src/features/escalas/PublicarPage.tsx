import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { ErrorBox, Loaded, Secao, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { useUser } from "../../lib/auth";
import {
  dataBR, diaMes, duracao, escalaEditavel, ESTADO_ESCALA, podeEditarEscalas, type Grade, type Revisoes,
} from "../../lib/escalas";

import { AbasEscalas, useAcao } from "./comum";

const dataHora = (iso: string) => new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });

/** ESC-05: conferir, comparar com a revisão publicada e publicar (tudo ou nada). */
export function PublicarPage() {
  const { scheduleId } = useParams();
  const dados = useLoad(async () => {
    const [grade, rev] = await Promise.all([
      api<Grade>(`/workforce/schedules/${scheduleId}`),
      api<Revisoes>(`/workforce/schedules/${scheduleId}/revisions`),
    ]);
    return { grade, rev };
  }, [scheduleId]);
  return (
    <Shell title="Conferir e publicar" subtitle="A escala só vale para a equipe depois de publicada"
      back={`/escalas/periodos/${scheduleId}`} icon="escalas">
      <AbasEscalas atual="escalas" />
      <Loaded state={dados}>{({ grade, rev }) => <Conteudo grade={grade} rev={rev} recarregar={dados.reload} />}</Loaded>
    </Shell>
  );
}

function Conteudo({ grade, rev, recarregar }: { grade: Grade; rev: Revisoes; recarregar: () => Promise<void> }) {
  const user = useUser();
  const navegar = useNavigate();
  const acao = useAcao();
  const [decisao, setDecisao] = useState("");
  const [motivo, setMotivo] = useState("");
  const r = grade.report;
  const alertas = r.issues.length - r.blocking;
  const descoberto = r.gaps.reduce((s, g) => s + g.minutes, 0);
  const editavel = escalaEditavel(grade.schedule.status);
  const correcao = rev.revisions.length > 0;
  const nome = (id: string) => grade.people.find((p) => p.id === id)?.full_name ?? "Pessoa";
  const voltar = `/escalas/periodos/${grade.schedule.id}`;
  const pedeDecisao = alertas > 0 || r.gaps.length > 0;

  return (
    <>
      <section className="card stack-tight">
        <strong>{dataBR(grade.schedule.starts_on)} a {dataBR(grade.schedule.ends_on)} · {ESTADO_ESCALA[grade.schedule.status]}</strong>
        <ul className="plain stack-tight">
          <li className={r.blocking ? "notice danger" : "notice ok"}>
            {r.blocking ? `${r.blocking} conflito(s) que bloqueiam: resolva na grade antes de publicar.` : "Nenhum conflito que bloqueia."}
          </li>
          <li className={alertas ? "notice warn" : "notice ok"}>{alertas ? `${alertas} alerta(s) (carga semanal e outros).` : "Nenhum alerta."}</li>
          <li className={r.gaps.length ? "notice warn" : "notice ok"}>
            {r.gaps.length ? `${r.gaps.length} faixa(s) abaixo da cobertura mínima (${duracao(descoberto)} somando as faixas).` : "Cobertura mínima atendida."}
          </li>
        </ul>
        {r.blocking > 0 && <Link className="botao pequeno" to={voltar}>Voltar à grade para resolver</Link>}
      </section>

      {correcao && editavel && (
        <Secao marca="escalas" titulo="O que muda em relação à revisão publicada" aberta
          resumo={rev.changes.length ? `${rev.changes.length} célula(s)` : "Nada mudou ainda"}>
          {rev.changes.length === 0 ? <p className="muted small">A grade está igual à revisão {rev.revisions[0].number}.</p> : (
            <div className="grade-rolagem">
              <table className="mudancas">
                <thead><tr><th>Pessoa</th><th>Dia</th><th>Antes</th><th>Agora</th></tr></thead>
                <tbody>
                  {rev.changes.map((c) => (
                    <tr key={`${c.employee_id}${c.day}`}>
                      <td className="break">{nome(c.employee_id)}</td><td>{diaMes(c.day)}</td><td>{c.before}</td><td><strong>{c.after}</strong></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Secao>
      )}

      {editavel && podeEditarEscalas(user) && (
        <form className="card stack" onSubmit={(e: FormEvent) => {
          e.preventDefault();
          void acao.rodar(async () => {
            await api(`/workforce/schedules/${grade.schedule.id}/publish`, {
              method: "POST",
              body: {
                version: grade.schedule.version,
                alert_decision: pedeDecisao ? decisao.trim() : null,
                reason: correcao ? motivo.trim() : null,
              },
            });
            navegar(voltar);
          });
        }}>
          <h3>{correcao ? `Publicar a revisão ${rev.revisions[0].number + 1}` : "Publicar a escala"}</h3>
          {pedeDecisao && (
            <label>
              Decisão sobre os alertas e a cobertura (fica registrada)
              <textarea required minLength={5} maxLength={500} rows={3} value={decisao} onChange={(e) => setDecisao(e.target.value)}
                placeholder="Ex.: a falta no intervalo do almoço é coberta pela fiscal de caixa." />
            </label>
          )}
          {correcao && (
            <label>
              Motivo da correção
              <textarea required minLength={5} maxLength={500} rows={2} value={motivo} onChange={(e) => setMotivo(e.target.value)}
                placeholder="Ex.: troca de folga pedida pela pessoa." />
            </label>
          )}
          <p className="muted small">
            Publicar grava tudo de uma vez. Depois de publicada a escala não muda: uma correção gera nova revisão e a anterior fica guardada.
          </p>
          {acao.erro && <ErrorBox message={acao.erro} retry={recarregar} />}
          <div className="row">
            <button type="button" className="voltar" onClick={() => navegar(voltar)}><span aria-hidden>←</span> Voltar</button>
            <button className="primary grow" disabled={acao.ocupado || r.blocking > 0}>Publicar</button>
          </div>
        </form>
      )}

      <Secao marca="sino" titulo="Revisões publicadas" aberta={!editavel}
        resumo={rev.revisions.length ? `${rev.revisions.length} revisão(ões)` : "Nenhuma ainda"}>
        <ul className="plain">
          {rev.revisions.map((x) => (
            <li key={x.number} className="item item--linha">
              <span className="item__nome">
                Revisão {x.number} · {dataHora(x.published_at)}
                <small>
                  {x.reason ? `Motivo: ${x.reason}. ` : ""}
                  {x.alert_decision ? `Decisão: ${x.alert_decision}` : "Sem alertas."}
                </small>
              </span>
              <Link className="botao pequeno" to={`${voltar}/mural?versao=${x.number}`}>Mural</Link>
            </li>
          ))}
        </ul>
      </Secao>
    </>
  );
}
