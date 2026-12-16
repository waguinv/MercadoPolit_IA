import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { Badge, ErrorBox, Loaded, Secao, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { useUser } from "../../lib/auth";
import {
  AVISO_CONTABILIDADE, ESTADO_ENTREGA, PAPEL_MENSAGEM, TOM_ENTREGA, baixarArquivo, dataCurta, ehContador, quando,
  podeIrPara, podePrepararEntrega, rotaDoCaminho, tamanho, textoPrazo,
  type Arquivo, type Bloqueio, type ConferenciaDominio, type Entrega, type EstadoEntrega, type Pendencia,
} from "../../lib/contabilidade";
import { newClientKey } from "../../lib/countQueue";
import { nomeMes } from "../../lib/ponto";

import { useAcao } from "../escalas/comum";

const PASSOS: EstadoEntrega[] = ["em_preparacao", "em_conferencia", "pronta", "baixada", "confirmada"];

/** CTB-03: a entrega de uma loja na competência: o que falta, arquivos com versões, pendências e histórico. */
export function EntregaPage() {
  const { entregaId = "" } = useParams();
  const dados = useLoad(() => api<Entrega>(`/accounting/deliveries/${entregaId}`), [entregaId]);
  return (
    <Loaded state={dados}>
      {(d) => <Conteudo d={d} recarregar={dados.reload} />}
    </Loaded>
  );
}

function Conteudo({ d, recarregar }: { d: Entrega; recarregar: () => Promise<void> }) {
  const user = useUser();
  const contador = ehContador(user);
  const acao = useAcao();
  const [pedido, setPedido] = useState(newClientKey);
  const [conferi, setConferi] = useState(false);
  const [motivo, setMotivo] = useState("");
  const [reabrindo, setReabrindo] = useState(false);

  async function enviar(caminho: string, corpo: object = {}): Promise<boolean> {
    return acao.rodar(async () => {
      await api(caminho, { method: "POST", body: { ...corpo, client_request_id: pedido } });
      setPedido(newClientKey());
      setConferi(false);
      setMotivo("");
      setReabrindo(false);
      await recarregar();
    });
  }
  const mudar = (to: string, reason?: string) => enviar(`/accounting/deliveries/${d.id}/transition`, { to, reason });
  const atual = d.files.find((f) => f.current) ?? null;
  const passo = PASSOS.indexOf(d.state);

  return (
    <Shell title={`Folha · ${d.store_name}`} subtitle={`Competência ${nomeMes(d.month)}`}
      back={`/contabilidade/competencias/${d.month}`} icon="contabilidade">
      <section className="card stack-tight">
        <div className="row between">
          <strong className="grow">{ESTADO_ENTREGA[d.state]}</strong>
          <Badge status={TOM_ENTREGA[d.state]} label={d.due_date ? `Prazo ${dataCurta(d.due_date)}` : "Sem prazo"} />
        </div>
        <ol className="passos" aria-label="Andamento da entrega">
          {PASSOS.map((p, i) => (
            <li key={p} className={i < passo ? "feito" : i === passo ? "atual" : ""} aria-current={i === passo ? "step" : undefined}>
              {ESTADO_ENTREGA[p]}
            </li>
          ))}
        </ol>
        {d.due_date && <span className="small muted">{textoPrazo(d.days_left)}</span>}
        {d.period_state === "fechada" && (
          <span className="notice">A competência está fechada: nada muda nesta entrega até o administrador reabri-la.</span>
        )}
      </section>

      {acao.erro && <ErrorBox message={acao.erro} />}

      {d.area === "folha" && <ArquivoDominio d={d} />}

      {(d.blockers_list.length > 0 || d.warnings.length > 0) && (
        <section className="card stack-tight">
          <strong>
            {d.blockers_list.length > 0 ? (contador ? "A empresa ainda precisa resolver" : "Antes de marcar como pronta") : "Para conferir"}
          </strong>
          {[...d.blockers_list, ...d.warnings].map((b) => <Aviso key={b.message} b={b} mes={d.month} contador={contador} />)}
        </section>
      )}

      <section className="card stack">
        <strong>Arquivo para a contabilidade</strong>
        {atual ? <LinhaArquivo a={atual} onBaixar={() => void acao.rodar(async () => { await baixarArquivo(atual); await recarregar(); })} ocupado={acao.ocupado} />
          : <p className="muted small">Nenhum arquivo gerado ainda.</p>}
        {d.actions.generate && (
          <button className={atual ? "" : "primary"} disabled={acao.ocupado} onClick={() => void enviar(`/accounting/deliveries/${d.id}/files`)}>
            {atual ? "Gerar de novo a planilha de conferência" : "Gerar a planilha de conferência"}
          </button>
        )}
        {d.actions.generate && (
          <p className="muted small">
            A planilha sai do fechamento do ponto da loja. Gerar de novo cria outra versão; a anterior fica guardada.
          </p>
        )}
        {d.actions.ready && (
          <>
            <label className="check">
              <input type="checkbox" checked={conferi} onChange={(e) => setConferi(e.target.checked)} />
              Conferi a planilha desta loja
            </label>
            <button className="primary" disabled={!conferi || acao.ocupado} onClick={() => void mudar("pronta")}>
              Marcar como pronta para a contabilidade
            </button>
          </>
        )}
        {d.actions.downloaded && (
          <button disabled={acao.ocupado} onClick={() => void mudar("baixada")}>Marcar como baixada</button>
        )}
        {d.actions.confirm && (
          <button className="primary" disabled={acao.ocupado} onClick={() => void mudar("confirmada")}>
            Confirmar: importamos esta folha
          </button>
        )}
        {contador && (d.state === "pronta" || d.state === "baixada") && !d.actions.confirm && d.open_issues > 0 && (
          <p className="muted small">Resolva as pendências abertas para confirmar.</p>
        )}
        {d.actions.reopen && !reabrindo && (
          <button onClick={() => setReabrindo(true)}>Reabrir a entrega para correção</button>
        )}
        {d.actions.reopen && reabrindo && (
          <>
            <label>
              Motivo da reabertura (fica guardado)
              <textarea rows={2} maxLength={300} value={motivo} onChange={(e) => setMotivo(e.target.value)} />
            </label>
            {d.state !== "pronta" && (
              <p className="notice warn small">
                Se a contabilidade já importou esta folha, ela precisa excluir os lançamentos antes de importar a nova versão.
              </p>
            )}
            <div className="row">
              <button type="button" className="voltar" onClick={() => setReabrindo(false)}>Cancelar</button>
              <button className="grow" disabled={motivo.trim().length < 5 || acao.ocupado}
                onClick={() => void mudar("em_conferencia", motivo.trim())}>
                Confirmar reabertura
              </button>
            </div>
          </>
        )}
      </section>

      <Pendencias d={d} enviar={enviar} ocupado={acao.ocupado} />

      {d.files.length > 1 && (
        <Secao marca="contabilidade" titulo="Versões anteriores" resumo={`${d.files.length - 1} versão(ões) guardada(s)`}>
          <ul className="plain stack-tight">
            {d.files.filter((f) => !f.current).map((f) => (
              <li key={f.id}>
                <LinhaArquivo a={f} ocupado={acao.ocupado}
                  onBaixar={() => void acao.rodar(async () => { await baixarArquivo(f); await recarregar(); })} />
              </li>
            ))}
          </ul>
        </Secao>
      )}

      {d.events.length > 0 && (
        <Secao marca="escalas" titulo="Histórico da entrega" resumo={`${d.events.length} mudança(s)`}>
          <ul className="plain">
            {d.events.map((e, i) => (
              <li key={i} className="line small">
                {quando(e.at)} · {e.actor.name}: {ESTADO_ENTREGA[e.from_state as EstadoEntrega] ?? e.from_state} →{" "}
                {ESTADO_ENTREGA[e.to_state as EstadoEntrega] ?? e.to_state}{e.note ? ` (${e.note})` : ""}
              </li>
            ))}
          </ul>
        </Secao>
      )}

      <p className="muted small">{AVISO_CONTABILIDADE}</p>
    </Shell>
  );
}

/** Arquivo de lançamentos no layout do Domínio: o botão já existe e diz o que falta; o layout oficial vem da contabilidade. */
function ArquivoDominio({ d }: { d: Entrega }) {
  const user = useUser();
  const conf = useLoad(() => api<ConferenciaDominio>(`/accounting/deliveries/${d.id}/dominio`), [d.id, d.state, d.files.length]);
  const acao = useAcao();
  const [pedido] = useState(newClientKey);
  const prepara = podePrepararEntrega(user) && (d.state === "em_preparacao" || d.state === "em_conferencia");
  return (
    <section className="card stack-tight">
      <strong>Arquivo para importar no Domínio</strong>
      <Loaded state={conf}>
        {(c) => (
          <>
            <ul className="plain stack-tight">
              {c.items.map((i) => (
                <li key={i.label} className="row dominio-item">
                  <Badge status={i.ok ? "approved" : "in_review"} label={i.ok ? "Pronto" : "Falta"} />
                  <span className="grow"><strong>{i.label}:</strong> {i.message}{" "}
                    {i.link && podeIrPara(user, i.link) && <Link to={rotaDoCaminho(i.link, d.month)}>{i.link.texto}</Link>}
                  </span>
                </li>
              ))}
            </ul>
            {prepara && (
              <button className={c.can_generate ? "primary" : ""} disabled={acao.ocupado}
                onClick={() => void acao.rodar(async () => {
                  await api(`/accounting/deliveries/${d.id}/dominio`, { method: "POST", body: { client_request_id: pedido } });
                  await conf.reload();
                })}>
                Gerar arquivo do Domínio
              </button>
            )}
            {acao.erro && <ErrorBox message={acao.erro} />}
            {!c.layout_installed && (
              <p className="muted small">
                Enquanto o layout oficial não chega, a contabilidade usa a planilha de conferência abaixo. O sistema não inventa
                o formato do Domínio: ele é instalado a partir do layout e de um arquivo de exemplo enviados pela contabilidade.
              </p>
            )}
          </>
        )}
      </Loaded>
    </section>
  );
}

function Aviso({ b, mes, contador }: { b: Bloqueio; mes: string; contador: boolean }) {
  const user = useUser();
  return (
    <span className="notice warn">
      {b.message}{" "}
      {b.link && !contador && podeIrPara(user, b.link) && <Link to={rotaDoCaminho(b.link, mes)}>{b.link.texto}</Link>}
    </span>
  );
}

function LinhaArquivo({ a, onBaixar, ocupado }: { a: Arquivo; onBaixar: () => void; ocupado: boolean }) {
  const quem = [...new Set(a.downloads.map((x) => x.user.name))];
  return (
    <div className="arquivo stack-tight">
      <div className="row between">
        <span className="grow break"><strong>{a.kind_label}</strong> · versão {a.version}{a.current ? "" : " (substituída)"}</span>
        <button className="pequeno" disabled={ocupado} onClick={onBaixar}>Baixar</button>
      </div>
      <small className="muted break">
        {a.filename} · {tamanho(a.size_bytes)} · {a.source_label} · gerada em {quando(a.generated_at)} por {a.generated_by.name}
      </small>
      <small className="muted break">Assinatura {a.content_hash.slice(0, 16)}…</small>
      <small className={quem.length ? "" : "muted"}>
        {quem.length === 0 ? "Ainda não baixada." : `Baixada por ${quem.join(", ")} (última em ${quando(a.downloads[a.downloads.length - 1]!.at)}).`}
      </small>
    </div>
  );
}

function Pendencias({ d, enviar, ocupado }: {
  d: Entrega; enviar: (caminho: string, corpo?: object) => Promise<boolean>; ocupado: boolean;
}) {
  const [abrindo, setAbrindo] = useState(false);
  const [titulo, setTitulo] = useState("");
  const [texto, setTexto] = useState("");
  const abertas = d.issues.filter((i) => i.state === "aberta").length;
  return (
    <section className="card stack">
      <div className="row between">
        <strong className="grow">Pendências</strong>
        {abertas > 0 && <Badge status="in_review" label={`${abertas} aberta(s)`} />}
      </div>
      {d.issues.length === 0 && <p className="muted small">Nenhuma pendência. Dúvidas sobre esta entrega ficam registradas aqui.</p>}
      {d.issues.map((i) => <Conversa key={i.id} i={i} enviar={enviar} ocupado={ocupado} pode={d.actions.open_issue} />)}
      {d.actions.open_issue && !abrindo && <button onClick={() => setAbrindo(true)}>+ Abrir pendência</button>}
      {d.actions.open_issue && abrindo && (
        <form className="stack" onSubmit={(e) => {
          e.preventDefault();
          void enviar(`/accounting/deliveries/${d.id}/issues`, { title: titulo.trim(), text: texto.trim() }).then((ok) => {
            if (!ok) return;
            setTitulo("");
            setTexto("");
            setAbrindo(false);
          });
        }}>
          <label>Assunto<input required minLength={3} maxLength={200} value={titulo} onChange={(e) => setTitulo(e.target.value)} /></label>
          <label>Mensagem<textarea required minLength={3} maxLength={1000} rows={3} value={texto} onChange={(e) => setTexto(e.target.value)} /></label>
          {(d.state === "pronta" || d.state === "baixada") && (
            <p className="muted small">A entrega volta para conferência até a pendência ser resolvida.</p>
          )}
          <div className="row">
            <button type="button" className="voltar" onClick={() => setAbrindo(false)}>Cancelar</button>
            <button className="primary grow" disabled={ocupado || titulo.trim().length < 3 || texto.trim().length < 3}>Abrir pendência</button>
          </div>
        </form>
      )}
    </section>
  );
}

function Conversa({ i, enviar, ocupado, pode }: {
  i: Pendencia; enviar: (caminho: string, corpo?: object) => Promise<boolean>; ocupado: boolean; pode: boolean;
}) {
  const [resposta, setResposta] = useState("");
  return (
    <div className={`conversa${i.state === "aberta" ? "" : " conversa--resolvida"}`}>
      <div className="row between">
        <strong className="grow break">{i.title}</strong>
        <Badge status={i.state === "aberta" ? "in_review" : "resolved"} label={i.state === "aberta" ? "Aberta" : "Resolvida"} />
      </div>
      <ul className="plain">
        {i.messages.map((m) => (
          <li key={m.id} className="mensagem">
            <small className="muted">{m.author.name} ({PAPEL_MENSAGEM[m.author_role] ?? "Empresa"}) · {quando(m.at)}</small>
            <span className="break">{m.text}</span>
          </li>
        ))}
      </ul>
      {i.state === "resolvida" && i.resolved_by && i.resolved_at && (
        <small className="muted">Resolvida por {i.resolved_by.name} em {quando(i.resolved_at)}.</small>
      )}
      {i.state === "aberta" && pode && (
        <div className="stack-tight">
          <label>Responder<textarea rows={2} maxLength={1000} value={resposta} onChange={(e) => setResposta(e.target.value)} /></label>
          <div className="row">
            <button className="grow" disabled={ocupado || !resposta.trim()}
              onClick={() => void enviar(`/accounting/issues/${i.id}/messages`, { text: resposta.trim() }).then((ok) => ok && setResposta(""))}>
              Enviar resposta
            </button>
            <button className="grow" disabled={ocupado} onClick={() => void enviar(`/accounting/issues/${i.id}/resolve`)}>
              Marcar como resolvida
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
