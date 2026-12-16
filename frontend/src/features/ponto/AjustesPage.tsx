import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { Badge, EmptyState, ErrorBox, Loaded, Secao, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { newClientKey } from "../../lib/countQueue";
import { dataBR } from "../../lib/escalas";
import {
  AVISO_PONTO, hojeISO, minutoPedido, ROTULO_MARCACAO, SITUACAO_AJUSTE, somaDias,
  type Ajuste, type TipoMarcacao,
} from "../../lib/ponto";

import { useAcao } from "../escalas/comum";

const quando = (iso: string) => new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });

/** PON-08: a própria pessoa pede ajuste (marcação esquecida ou errada, falta a justificar) e acompanha. */
export function MeusAjustesPage() {
  const [busca] = useSearchParams();
  const lista = useLoad(() => api<Ajuste[]>("/workforce/me/adjustments"), []);
  return (
    <Shell title="Pedidos de ajuste" subtitle="Corrigir marcação ou justificar falta" back="/ponto/espelho" icon="escalas">
      <section className="card stack">
        <strong>Novo pedido</strong>
        <NovoPedido diaInicial={busca.get("dia") ?? hojeISO()} aoEnviar={lista.reload} />
      </section>
      <section className="card">
        <strong>Meus pedidos</strong>
        <Loaded state={lista}>
          {(itens) => itens.length === 0
            ? <EmptyState icon="escalas" title="Nenhum pedido" text="Quando você pedir um ajuste, ele aparece aqui com a resposta." />
            : <ul className="plain">{itens.map((a) => <LinhaMeu key={a.id} a={a} aoMudar={lista.reload} />)}</ul>}
        </Loaded>
      </section>
      <p className="muted small">
        {AVISO_PONTO} A sua marcação nunca é apagada nem mudada: aprovado, o pedido vira uma decisão do gestor ou do DP.
      </p>
      <Link to="/ponto/espelho">Ver meu espelho do mês</Link>
    </Shell>
  );
}

function NovoPedido({ diaInicial, aoEnviar }: { diaInicial: string; aoEnviar: () => Promise<void> | void }) {
  const [dia, setDia] = useState(diaInicial);
  const [tipo, setTipo] = useState<"corrigir_marcacao" | "justificar_falta">("corrigir_marcacao");
  const [marcacao, setMarcacao] = useState<TipoMarcacao>("entrada");
  const [hora, setHora] = useState("");
  const [diaSeguinte, setDiaSeguinte] = useState(false);
  const [motivo, setMotivo] = useState("");
  const [pedido, setPedido] = useState(newClientKey);
  const [enviado, setEnviado] = useState(false);
  const acao = useAcao();

  function enviar(e: FormEvent) {
    e.preventDefault();
    setEnviado(false);
    void acao.rodar(async () => {
      const minuto = tipo === "corrigir_marcacao" ? minutoPedido(hora, diaSeguinte) : null;
      if (tipo === "corrigir_marcacao" && minuto === null) throw new Error("Informe o horário certo no formato 06:30.");
      await api("/workforce/me/adjustments", {
        method: "POST",
        body: {
          day: dia, kind: tipo, reason: motivo, client_request_id: pedido,
          punch_kind: tipo === "corrigir_marcacao" ? marcacao : null, minute: minuto,
        },
      });
      setHora(""); setMotivo(""); setDiaSeguinte(false); setPedido(newClientKey()); setEnviado(true);
      await aoEnviar();
    });
  }

  return (
    <form className="stack" onSubmit={enviar}>
      <div className="row">
        <label className="grow">Dia<input type="date" required value={dia} max={hojeISO()} min={somaDias(hojeISO(), -45)}
          onChange={(e) => setDia(e.target.value)} /></label>
        <label className="grow">
          O que aconteceu
          <select value={tipo} onChange={(e) => setTipo(e.target.value as typeof tipo)}>
            <option value="corrigir_marcacao">Esqueci ou marquei errado</option>
            <option value="justificar_falta">Quero justificar uma falta</option>
          </select>
        </label>
      </div>
      {tipo === "corrigir_marcacao" && (
        <>
          <div className="row">
            <label className="grow">
              Marcação
              <select value={marcacao} onChange={(e) => setMarcacao(e.target.value as TipoMarcacao)}>
                {(Object.keys(ROTULO_MARCACAO) as TipoMarcacao[]).map((k) => <option key={k} value={k}>{ROTULO_MARCACAO[k]}</option>)}
              </select>
            </label>
            <label className="grow">Horário certo<input inputMode="numeric" placeholder="06:30" required value={hora}
              onChange={(e) => setHora(e.target.value)} /></label>
          </div>
          <label className="check">
            <input type="checkbox" checked={diaSeguinte} onChange={(e) => setDiaSeguinte(e.target.checked)} />
            Foi depois da meia-noite (jornada que começou neste dia)
          </label>
        </>
      )}
      <label>
        Motivo (o gestor e o DP leem)
        <textarea rows={2} required minLength={5} maxLength={500} value={motivo} onChange={(e) => setMotivo(e.target.value)}
          placeholder={tipo === "justificar_falta" ? "Ex.: consulta médica, levo o atestado" : "Ex.: o celular estava sem internet"} />
      </label>
      {acao.erro && <ErrorBox message={acao.erro} />}
      {enviado && <span className="notice ok">Pedido enviado. Acompanhe a resposta aqui embaixo.</span>}
      <button className="primary" disabled={acao.ocupado}>Enviar pedido</button>
    </form>
  );
}

function LinhaMeu({ a, aoMudar }: { a: Ajuste; aoMudar: () => Promise<void> | void }) {
  const acao = useAcao();
  const s = SITUACAO_AJUSTE[a.status];
  return (
    <li className="item">
      <div className="row between">
        <span className="item__nome grow"><span>{dataBR(a.day)} · {a.label}</span><small className="break">{a.reason}</small></span>
        <Badge status={s.tom} label={s.label} />
      </div>
      {a.decision_note && <span className="small">Resposta: {a.decision_note}</span>}
      <span className="small muted">Pedido em {quando(a.created_at)}{a.decided_at ? ` · resposta em ${quando(a.decided_at)}` : ""}</span>
      {acao.erro && <ErrorBox message={acao.erro} />}
      {a.can_cancel && (
        <button className="pequeno" disabled={acao.ocupado}
          onClick={() => void acao.rodar(async () => {
            await api(`/workforce/me/adjustments/${a.id}/cancel`, { method: "POST" });
            await aoMudar();
          })}>Cancelar pedido</button>
      )}
    </li>
  );
}

/** Na tela Ocorrências (PON-03): pedidos das pessoas esperando o gestor ou o DP. */
export function PedidosDaLoja({ lojaId, aoDecidir }: { lojaId: string; aoDecidir?: () => Promise<void> | void }) {
  const lista = useLoad(() => api<Ajuste[]>("/workforce/adjustments?status=pendente"), []);
  const [aberto, setAberto] = useState<string | null>(null);
  return (
    <Loaded state={lista}>
      {(todos) => {
        const itens = todos.filter((a) => a.store_id === lojaId);
        return (
          <Secao marca="sino" titulo="Pedidos das pessoas" aberta={itens.length > 0}
            resumo={itens.length ? `${itens.length} esperando decisão` : "Nenhum pedido"}>
            {itens.length === 0 && <p className="muted">Nenhum pedido de ajuste esperando decisão nesta loja.</p>}
            <ul className="plain">
              {itens.map((a) => (
                <li key={a.id} className="item">
                  <div className="row between">
                    <span className="item__nome grow">
                      <span className="break">{a.full_name}</span>
                      <small>{dataBR(a.day)} · {a.label}</small>
                    </span>
                    {a.can_decide && aberto !== a.id && <button className="pequeno" onClick={() => setAberto(a.id)}>Decidir</button>}
                  </div>
                  <span className="small break">Motivo: {a.reason}</span>
                  <span className="small muted">Pedido em {quando(a.created_at)}</span>
                  {!a.can_decide && <span className="small muted">Outra pessoa decide este pedido.</span>}
                  {aberto === a.id && (
                    <DecidirPedido a={a} aoFechar={() => setAberto(null)}
                      aoSalvar={async () => { setAberto(null); await lista.reload(); await aoDecidir?.(); }} />
                  )}
                </li>
              ))}
            </ul>
          </Secao>
        );
      }}
    </Loaded>
  );
}

function DecidirPedido({ a, aoFechar, aoSalvar }: { a: Ajuste; aoFechar: () => void; aoSalvar: () => Promise<void> }) {
  const [nota, setNota] = useState("");
  const acao = useAcao();
  const decidir = (approve: boolean) => void acao.rodar(async () => {
    if (!approve && !nota.trim()) throw new Error("Escreva o motivo da recusa: a pessoa vê esse texto.");
    await api(`/workforce/adjustments/${a.id}/decide`, { method: "POST", body: { approve, note: nota.trim() || null } });
    await aoSalvar();
  });
  return (
    <div className="stack">
      <p className="small muted">
        Aprovar registra {a.kind === "corrigir_marcacao" ? "a correção de ponto" : "a falta justificada"} em seu nome, com o
        motivo da pessoa. A marcação recebida não muda.
      </p>
      <label>Resposta para a pessoa (obrigatória para recusar)
        <textarea rows={2} maxLength={300} value={nota} onChange={(e) => setNota(e.target.value)} /></label>
      {acao.erro && <ErrorBox message={acao.erro} />}
      <div className="row">
        <button type="button" className="voltar" onClick={aoFechar}>Fechar</button>
        <button type="button" className="grow" disabled={acao.ocupado} onClick={() => decidir(false)}>Recusar</button>
        <button type="button" className="primary grow" disabled={acao.ocupado} onClick={() => decidir(true)}>Aprovar</button>
      </div>
    </div>
  );
}
