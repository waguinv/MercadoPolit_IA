import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { Badge, ErrorBox, Loaded, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { isAdmin, useUser } from "../../lib/auth";
import {
  AVISO_CONTABILIDADE, ESTADO_ENTREGA, SITUACAO_COMPETENCIA, TOM_ENTREGA, dataCurta, podePrepararEntrega, quando, textoPrazo,
  type Competencia,
} from "../../lib/contabilidade";
import { newClientKey } from "../../lib/countQueue";
import { nomeMes } from "../../lib/ponto";

import { useAcao } from "../escalas/comum";
import { AbasContabilidade } from "./PainelPage";

/** CTB-02: entregas da competência por loja; o admin fecha (tudo confirmado) ou reabre com motivo. */
export function CompetenciaPage() {
  const { mes = "" } = useParams();
  const user = useUser();
  const dados = useLoad(() => api<Competencia>(`/accounting/periods/${mes}`), [mes]);
  const acao = useAcao();
  const [pedido, setPedido] = useState(newClientKey);
  const [motivo, setMotivo] = useState("");
  const [reabrindo, setReabrindo] = useState(false);

  async function enviar(caminho: string, corpo: object) {
    await acao.rodar(async () => {
      await api(`/accounting/periods/${mes}/${caminho}`, { method: "POST", body: { ...corpo, client_request_id: pedido } });
      setPedido(newClientKey());
      setMotivo("");
      setReabrindo(false);
      await dados.reload();
    });
  }

  return (
    <Shell title={`Competência ${nomeMes(mes)}`} subtitle="Entregas de cada loja" back="/contabilidade" icon="contabilidade">
      <AbasContabilidade atual="competencia" />
      <Loaded state={dados}>
        {(c) => (
          <>
            <section className="card stack-tight">
              <div className="row between">
                <strong className="grow">{nomeMes(c.month)}</strong>
                <Badge status={c.situation === "fechada" || c.situation === "entregue" ? "approved" : "in_review"}
                  label={SITUACAO_COMPETENCIA[c.situation] ?? c.situation} />
              </div>
              {c.closed_at && c.state === "fechada" && <span className="small muted">Fechada em {quando(c.closed_at)}.</span>}
              {c.reopened_at && c.state === "reaberta" && (
                <span className="small muted break">Reaberta em {quando(c.reopened_at)}: {c.reopen_reason}</span>
              )}
            </section>

            {acao.erro && <ErrorBox message={acao.erro} />}

            <div className="lista-entregas">
              {c.deliveries.map((d) => (
                <Link key={d.id} to={`/contabilidade/entregas/${d.id}`} className="card stack-tight entrega-cartao">
                  <div className="row between">
                    <strong className="grow">Folha · {d.store_name}</strong>
                    <Badge status={TOM_ENTREGA[d.state]} label={ESTADO_ENTREGA[d.state]} />
                  </div>
                  <span className="small muted">
                    {d.due_date ? `Prazo ${dataCurta(d.due_date)} (${textoPrazo(d.days_left)})` : "Prazo não definido"}
                    {d.latest_file ? ` · planilha versão ${d.latest_file.version}` : " · sem planilha"}
                  </span>
                  {(d.blockers > 0 || d.open_issues > 0) && (
                    <span className="small aviso-texto">
                      {d.blockers > 0 && `${d.blockers} item(ns) para resolver`}
                      {d.blockers > 0 && d.open_issues > 0 && " · "}
                      {d.open_issues > 0 && `${d.open_issues} pendência(s) aberta(s)`}
                    </span>
                  )}
                </Link>
              ))}
              {c.deliveries.length === 0 && <p className="muted">Nenhuma entrega visível para você nesta competência.</p>}
            </div>

            {podePrepararEntrega(user) && c.state !== "fechada" && (
              <button disabled={acao.ocupado} onClick={() => void acao.rodar(async () => {
                await api("/accounting/periods", { method: "POST", body: { month: c.month, client_request_id: pedido } });
                setPedido(newClientKey());
                await dados.reload();
              })}>
                Incluir lojas novas nesta competência
              </button>
            )}

            {isAdmin(user) && c.state !== "fechada" && (
              <section className="card stack-tight">
                <strong>Fechar a competência</strong>
                {c.close_blockers.map((b) => <span key={b} className="notice warn">{b}</span>)}
                <button className="primary" disabled={!c.can_close || acao.ocupado} onClick={() => void enviar("close", {})}>
                  Fechar {nomeMes(c.month)}
                </button>
                <p className="muted small">Fechada, nada muda nas entregas: nem arquivos, nem pendências, nem situação.</p>
              </section>
            )}

            {isAdmin(user) && c.state === "fechada" && (
              <section className="card stack-tight">
                {!reabrindo && <button onClick={() => setReabrindo(true)}>Reabrir a competência</button>}
                {reabrindo && (
                  <>
                    <label>
                      Motivo da reabertura (fica guardado)
                      <textarea rows={2} maxLength={300} value={motivo} onChange={(e) => setMotivo(e.target.value)} />
                    </label>
                    <div className="row">
                      <button type="button" className="voltar" onClick={() => setReabrindo(false)}>Cancelar</button>
                      <button className="grow" disabled={motivo.trim().length < 5 || acao.ocupado}
                        onClick={() => void enviar("reopen", { reason: motivo.trim() })}>
                        Confirmar reabertura
                      </button>
                    </div>
                  </>
                )}
              </section>
            )}
          </>
        )}
      </Loaded>
      <p className="muted small">{AVISO_CONTABILIDADE}</p>
    </Shell>
  );
}
