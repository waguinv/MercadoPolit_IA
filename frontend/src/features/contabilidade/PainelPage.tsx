import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";

import { Badge, EmptyState, ErrorBox, Icon, Loaded, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { isAdmin, useUser } from "../../lib/auth";
import {
  AVISO_CONTABILIDADE, ESTADO_ENTREGA, SITUACAO_COMPETENCIA, dataCurta, ehContador, podeIrPara, quando, rotaDoCaminho, textoPrazo,
  type EstadoEntrega, type Painel,
} from "../../lib/contabilidade";
import { newClientKey } from "../../lib/countQueue";
import { hojeISO, mesDe, nomeMes } from "../../lib/ponto";

import { useAcao } from "../escalas/comum";

import { IndicadoresFolha } from "./IndicadoresFolha";

/** Navegação do módulo (o perfil Contabilidade não vê "Códigos e acesso"). */
export function AbasContabilidade({ atual }: { atual: "painel" | "competencia" | "codigos" }) {
  const user = useUser();
  const abas = [
    { id: "painel", to: "/contabilidade", label: "Painel" },
    ...(isAdmin(user) ? [{ id: "codigos", to: "/contabilidade/codigos", label: "Códigos e acesso" }] : []),
  ];
  return (
    <nav className="chips" aria-label="Contabilidade">
      {abas.map((a) => (
        <Link key={a.id} to={a.to} className="chip" aria-current={a.id === atual ? "page" : undefined}>{a.label}</Link>
      ))}
    </nav>
  );
}

const ORDEM: EstadoEntrega[] = ["em_preparacao", "em_conferencia", "pronta", "baixada", "confirmada"];

/** CTB-01: competência do mês, cartões por área, pendências, bloqueios e histórico de arquivos. */
export function PainelPage() {
  const user = useUser();
  const [busca, setBusca] = useSearchParams();
  const mes = busca.get("mes") ?? "";
  const dados = useLoad(() => api<Painel>(`/accounting/dashboard${mes ? `?month=${mes}` : ""}`), [mes]);
  const acao = useAcao();
  const [pedido, setPedido] = useState(newClientKey);
  const navegar = useNavigate();

  return (
    <Shell title="Contabilidade" subtitle={ehContador(user) ? "Entregas da empresa para o escritório" : "Entregas ao escritório contábil"}
      icon="contabilidade" back={ehContador(user) ? undefined : "/"}>
      <AbasContabilidade atual="painel" />
      <Loaded state={dados}>
        {(p) => (
          <div className="painel-ctb">
            <section className="card stack-tight faixa-competencia">
              <div className="row between">
                <label className="grow">
                  Competência
                  <input type="month" value={p.month} max={mesDe(hojeISO())}
                    onChange={(e) => e.target.value && setBusca({ mes: e.target.value })} />
                </label>
              </div>
              <div className="row between">
                <strong className="grow">{nomeMes(p.month)}</strong>
                {p.period
                  ? <Badge status={p.period.situation === "fechada" || p.period.situation === "entregue" ? "approved" : "in_review"}
                      label={SITUACAO_COMPETENCIA[p.period.situation] ?? p.period.situation} />
                  : <Badge status="draft" label="Não aberta" />}
              </div>
              {p.period && (
                <Link className="botao pequeno" to={`/contabilidade/competencias/${p.month}`}>Ver as entregas da competência</Link>
              )}
              {!p.period && p.can_open && (
                <>
                  {acao.erro && <ErrorBox message={acao.erro} />}
                  <button className="primary" disabled={acao.ocupado} onClick={() => void acao.rodar(async () => {
                    await api("/accounting/periods", { method: "POST", body: { month: p.month, client_request_id: pedido } });
                    setPedido(newClientKey());
                    navegar(`/contabilidade/competencias/${p.month}`);
                  })}>
                    Abrir a competência {nomeMes(p.month)}
                  </button>
                  <p className="muted small">Cria uma entrega de Folha para cada loja ativa.</p>
                </>
              )}
              {!p.period && !p.can_open && (
                <p className="muted small">
                  {ehContador(user)
                    ? "A empresa ainda não abriu esta competência."
                    : "Quem administra ou gerencia a loja abre a competência."}
                </p>
              )}
            </section>

            <div className="cartoes-area">
              {p.cards.map((c) => (
                <section key={c.area} className={`card stack-tight cartao-area${c.available ? "" : " cartao-area--breve"}`}>
                  <div className="row between">
                    <strong className="grow">{c.label}</strong>
                    {!c.available && <Badge status="closed" label="Em breve" />}
                    {c.available && c.due_date && (
                      <Badge status={c.days_left !== null && c.days_left < 0 ? "rejected" : c.days_left !== null && c.days_left <= 3 ? "in_review" : "open"}
                        label={`Prazo ${dataCurta(c.due_date)}`} />
                    )}
                  </div>
                  {!c.available && <p className="muted small">Esta área entra numa próxima etapa, com a contabilidade.</p>}
                  {c.available && (
                    <>
                      <p className="small">{c.due_date ? textoPrazo(c.days_left) : "Prazo não definido."}{" "}
                        {!c.due_date && isAdmin(user) && <Link to="/contabilidade/codigos">Definir o prazo</Link>}
                      </p>
                      {Object.keys(c.counts).length > 0 && (
                        <ul className="plain contagem-estados">
                          {ORDEM.filter((e) => c.counts[e]).map((e) => (
                            <li key={e}><strong>{c.counts[e]}</strong> {ESTADO_ENTREGA[e].toLowerCase()}</li>
                          ))}
                        </ul>
                      )}
                      {c.missing.map((m) => <span key={m} className="notice warn">{m}</span>)}
                      {c.missing.length === 0 && p.period && (
                        <p className="pendencias__ok"><Icon name="ok" size={20} /> Tudo confirmado.</p>
                      )}
                    </>
                  )}
                </section>
              ))}
            </div>

            <IndicadoresFolha mes={p.month} />

            <div className="colunas-ctb">
              <section className="card stack-tight">
                <strong>Pendências abertas</strong>
                {p.issues.length === 0 && <p className="muted small">Nenhuma pendência aberta nesta competência.</p>}
                <ul className="plain">
                  {p.issues.map((i) => (
                    <li key={i.id}>
                      <Link to={`/contabilidade/entregas/${i.delivery_id}`} className="pendencia">
                        <Icon name="sino" size={20} />
                        <span className="grow">{i.title}<small className="muted"> · {i.store_name} · {quando(i.opened_at)}</small></span>
                        <Icon name="seta" size={18} />
                      </Link>
                    </li>
                  ))}
                </ul>
              </section>

              <section className="card stack-tight">
                <strong>O que falta resolver</strong>
                {p.blockers.length === 0 && <p className="muted small">Nada travando as entregas em preparação.</p>}
                <ul className="plain stack-tight">
                  {p.blockers.map((b, n) => (
                    <li key={n} className="notice warn">
                      <span><strong>{b.store_name}:</strong> {b.message}</span>{" "}
                      {b.link && podeIrPara(user, b.link) && <Link to={rotaDoCaminho(b.link, p.month, b.delivery_id)}>{b.link.texto}</Link>}
                      {" "}<Link to={`/contabilidade/entregas/${b.delivery_id}`}>Abrir a entrega</Link>
                    </li>
                  ))}
                </ul>
              </section>
            </div>

            <section className="card stack-tight">
              <strong>Últimos arquivos gerados</strong>
              {p.history.length === 0 && (
                <EmptyState icon="contabilidade" title="Nenhum arquivo ainda"
                  text="Os arquivos aparecem aqui quando a empresa gera a planilha de uma entrega." />
              )}
              <ul className="plain">
                {p.history.map((h) => (
                  <li key={h.file.id} className="item">
                    <Link to={`/contabilidade/entregas/${h.delivery_id}`} className="item__nome">
                      <span className="break">{h.store_name} · {nomeMes(h.month)} · versão {h.file.version}
                        {!h.file.current && " (substituída)"}</span>
                      <small>
                        Gerada em {quando(h.file.generated_at)} por {h.file.generated_by.name} ·{" "}
                        {h.file.downloads.length === 0 ? "ainda não baixada"
                          : `baixada por ${[...new Set(h.file.downloads.map((d) => d.user.name))].join(", ")}`}
                      </small>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>

            {p.periods.length > 0 && (
              <section className="card stack-tight">
                <strong>Competências</strong>
                <ul className="plain">
                  {p.periods.map((c) => (
                    <li key={c.month} className="item item--linha">
                      <Link to={`/contabilidade/competencias/${c.month}`} className="grow">{nomeMes(c.month)}</Link>
                      <Badge status={c.situation === "fechada" || c.situation === "entregue" ? "approved" : "in_review"}
                        label={SITUACAO_COMPETENCIA[c.situation] ?? c.situation} />
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </div>
        )}
      </Loaded>
      <p className="muted small">{AVISO_CONTABILIDADE}</p>
    </Shell>
  );
}
