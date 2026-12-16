import { useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";

import { ErrorBox, Loaded, Secao, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { useUser } from "../../lib/auth";
import { newClientKey } from "../../lib/countQueue";
import { dataBR, hhmm, podeEditarEscalas } from "../../lib/escalas";
import {
  AVISO_PONTO, DECISOES, hojeISO, minutoDe, ROTULO_MARCACAO, somaDias,
  type Ocorrencia, type Ocorrencias, type Pendencia, type TipoMarcacao,
} from "../../lib/ponto";

import { AbasEscalas, ComLoja, useAcao, useLoja } from "../escalas/comum";

import { PedidosDaLoja } from "./AjustesPage";

/** PON-03: marcações para conferir e decisões do gestor (atraso, falta, correção de ponto), com histórico. */
export function OcorrenciasPage() {
  const loja = useLoja();
  const [busca, setBusca] = useSearchParams();
  const fim = busca.get("fim") ?? hojeISO();
  const inicio = busca.get("inicio") ?? somaDias(fim, -6);
  return (
    <Shell title="Ocorrências" subtitle="Conferir marcações e registrar decisões" back="/escalas/hoje" icon="escalas">
      <AbasEscalas atual="ocorrencias" />
      <ComLoja estado={loja}>
        {(lojaId) => (
          <>
            <div className="row">
              <label className="grow">De<input type="date" value={inicio} max={fim}
                onChange={(e) => e.target.value && setBusca({ inicio: e.target.value, fim })} /></label>
              <label className="grow">Até<input type="date" value={fim} min={inicio}
                onChange={(e) => e.target.value && setBusca({ inicio, fim: e.target.value })} /></label>
            </div>
            <Lista lojaId={lojaId} inicio={inicio} fim={fim} />
          </>
        )}
      </ComLoja>
      <p className="muted small">
        {AVISO_PONTO} Nada é classificado sozinho e nada vai para a folha daqui. Decisões não apagam marcações: mudar uma
        decisão guarda a anterior.
      </p>
    </Shell>
  );
}

function Lista({ lojaId, inicio, fim }: { lojaId: string; inicio: string; fim: string }) {
  const user = useUser();
  const pode = podeEditarEscalas(user);
  const dados = useLoad(
    () => api<Ocorrencias>(`/stores/${lojaId}/workforce/occurrences?start=${inicio}&end=${fim}`),
    [lojaId, inicio, fim],
  );
  const [aberta, setAberta] = useState<string | null>(null);
  return (
    <Loaded state={dados}>
      {(o) => (
        <>
          <PedidosDaLoja lojaId={lojaId} aoDecidir={dados.reload} />
          <Secao marca="sino" titulo="Para conferir" aberta resumo={o.pending.length ? `${o.pending.length} marcação(ões)` : "Nada pendente"}>
            {o.pending.length === 0 && <p className="muted">Nenhuma marcação esperando decisão neste período.</p>}
            <ul className="plain">
              {o.pending.map((p) => {
                const k = `${p.employee_id}${p.day}${p.reason}`;
                return (
                  <li key={k} className="item">
                    <div className="row between">
                      <span className="item__nome grow"><span className="break">{p.full_name}</span><small>{dataBR(p.day)} · {p.text}</small></span>
                      {pode && aberta !== k && <button className="pequeno" onClick={() => setAberta(k)}>Decidir</button>}
                    </div>
                    {aberta === k && (
                      <Decisao lojaId={lojaId} employeeId={p.employee_id} day={p.day} pendencia={p}
                        aoFechar={() => setAberta(null)} aoSalvar={async () => { setAberta(null); await dados.reload(); }} />
                    )}
                  </li>
                );
              })}
            </ul>
          </Secao>

          <Secao marca="ok" titulo="Decisões registradas" resumo={`${o.decisions.filter((d) => !d.superseded).length} em vigor`}>
            {o.decisions.length === 0 && <p className="muted">Nenhuma decisão neste período.</p>}
            <ul className="plain">
              {o.decisions.map((d) => (
                <li key={d.id} className="item">
                  <div className="row between">
                    <span className="item__nome grow">
                      <span className="break">{o.names[d.employee_id] ?? "Pessoa"}</span>
                      <small>
                        {dataBR(d.day)} · {d.superseded ? <s>{textoDecisao(d)}</s> : textoDecisao(d)}
                        {d.superseded ? " (alterada)" : ""}
                      </small>
                    </span>
                    {pode && !d.superseded && aberta !== d.id && (
                      <button className="pequeno" onClick={() => setAberta(d.id)}>Alterar decisão</button>
                    )}
                  </div>
                  {d.note && <span className="small">Justificativa: {d.note}</span>}
                  <span className="small muted">Registrada em {new Date(d.decided_at).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" })}</span>
                  {aberta === d.id && (
                    <Decisao lojaId={lojaId} employeeId={d.employee_id} day={d.day} anterior={d}
                      aoFechar={() => setAberta(null)} aoSalvar={async () => { setAberta(null); await dados.reload(); }} />
                  )}
                </li>
              ))}
            </ul>
          </Secao>
        </>
      )}
    </Loaded>
  );
}

function textoDecisao(d: Ocorrencia): string {
  if (d.kind === "correcao_ponto" && d.corrected_kind && d.corrected_minute !== null) {
    return `${d.label}: ${ROTULO_MARCACAO[d.corrected_kind].toLowerCase()} às ${hhmm(d.corrected_minute)}`;
  }
  return d.label + (d.minutes ? ` (${d.minutes} min)` : "");
}

const TODAS = [
  { kind: "atraso", label: "Atraso" },
  { kind: "saida_antecipada", label: "Saída antecipada" },
  { kind: "falta_em_analise", label: "Falta em análise" },
  { kind: "falta_justificada", label: "Falta justificada" },
  { kind: "falta_injustificada", label: "Falta injustificada" },
  { kind: "correcao_ponto", label: "Correção de ponto" },
  { kind: "sem_ocorrencia", label: "Sem ocorrência" },
];

function Decisao({ lojaId, employeeId, day, pendencia, anterior, aoFechar, aoSalvar }: {
  lojaId: string; employeeId: string; day: string; pendencia?: Pendencia; anterior?: Ocorrencia;
  aoFechar: () => void; aoSalvar: () => Promise<void>;
}) {
  const opcoes = pendencia ? DECISOES[pendencia.reason] : TODAS;
  const [kind, setKind] = useState(opcoes[0].kind);
  const [minutos, setMinutos] = useState(String(pendencia?.minutes ?? anterior?.minutes ?? ""));
  const marcacaoPadrao: TipoMarcacao = pendencia?.reason === "saida_antecipada" ? "saida" : "entrada";
  const [marcacao, setMarcacao] = useState<TipoMarcacao>(marcacaoPadrao);
  const [hora, setHora] = useState("");
  const [nota, setNota] = useState("");
  const [pedido] = useState(newClientKey);
  const acao = useAcao();

  function enviar(e: FormEvent) {
    e.preventDefault();
    void acao.rodar(async () => {
      const corrigido = kind === "correcao_ponto" ? minutoDe(hora) : null;
      if (kind === "correcao_ponto" && corrigido === null) throw new Error("Informe o horário correto no formato 06:30.");
      await api(`/stores/${lojaId}/workforce/occurrences`, {
        method: "POST",
        body: {
          employee_id: employeeId, day, kind, client_request_id: pedido,
          minutes: kind === "atraso" || kind === "saida_antecipada" ? Number(minutos) || null : null,
          corrected_kind: kind === "correcao_ponto" ? marcacao : null,
          corrected_minute: corrigido,
          note: nota.trim() || null,
          supersedes_id: anterior?.id ?? null,
        },
      });
      await aoSalvar();
    });
  }

  return (
    <form className="stack" onSubmit={enviar}>
      <label>
        Decisão
        <select value={kind} onChange={(e) => setKind(e.target.value)}>
          {opcoes.map((o) => <option key={o.kind} value={o.kind}>{o.label}</option>)}
        </select>
      </label>
      {(kind === "atraso" || kind === "saida_antecipada") && (
        <label>Minutos<input type="number" inputMode="numeric" min={1} max={1440} required value={minutos}
          onChange={(e) => setMinutos(e.target.value)} /></label>
      )}
      {kind === "correcao_ponto" && (
        <div className="row">
          <label className="grow">
            Marcação
            <select value={marcacao} onChange={(e) => setMarcacao(e.target.value as TipoMarcacao)}>
              {(Object.keys(ROTULO_MARCACAO) as TipoMarcacao[]).map((k) => <option key={k} value={k}>{ROTULO_MARCACAO[k]}</option>)}
            </select>
          </label>
          <label className="grow">Horário correto<input inputMode="numeric" placeholder="06:30" required value={hora}
            onChange={(e) => setHora(e.target.value)} /></label>
        </div>
      )}
      <label>
        {kind === "falta_justificada" ? "Justificativa (obrigatória)" : "Observação (opcional)"}
        <textarea rows={2} maxLength={500} required={kind === "falta_justificada"} value={nota}
          onChange={(e) => setNota(e.target.value)} />
      </label>
      {acao.erro && <ErrorBox message={acao.erro} />}
      <div className="row">
        <button type="button" className="voltar" onClick={aoFechar}>Cancelar</button>
        <button className="primary grow" disabled={acao.ocupado}>{anterior ? "Salvar nova decisão" : "Registrar decisão"}</button>
      </div>
    </form>
  );
}
