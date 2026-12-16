import { useState, type FormEvent } from "react";

import { ErrorBox, Loaded, Secao, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { gerePessoal, useUser } from "../../lib/auth";
import { dataBR, FONTE, ORIGEM, valorRegra, type Regra } from "../../lib/escalas";

import { AbasEscalas, ComLoja, useAcao, useLoja } from "./comum";

/** ESC-02: regras trabalhistas em vigor na loja, de onde vêm e, para o administrador e o DP, a troca por outra vigência. */
export function RegrasPage() {
  const loja = useLoja();
  return (
    <Shell title="Regras da escala" subtitle="O que o sistema confere" back="/" icon="escalas"
      help="Valores da CLT até chegar a convenção coletiva. O sistema aponta conflitos; quem decide é o Departamento Pessoal.">
      <AbasEscalas atual="regras" />
      <ComLoja estado={loja}>{(lojaId) => <Regras lojaId={lojaId} />}</ComLoja>
    </Shell>
  );
}

function Regras({ lojaId }: { lojaId: string }) {
  const user = useUser();
  const regras = useLoad(() => api<Regra[]>(`/stores/${lojaId}/workforce/rules`), [lojaId]);
  const historico = useLoad(() => api<Regra[]>(`/stores/${lojaId}/workforce/rules/history`), [lojaId]);
  const [trocando, setTrocando] = useState<Regra | null>(null);
  const recarregar = async () => { await regras.reload(); await historico.reload(); };

  return (
    <>
      <p className="notice warn">
        Este é um controle interno de apoio. Ele não substitui a análise do Departamento Pessoal nem garante conformidade com a lei.
      </p>
      {trocando && <TrocarRegra lojaId={lojaId} regra={trocando} aoFechar={() => setTrocando(null)} aoSalvar={recarregar} />}
      <Loaded state={regras}>
        {(lista) => (
          <ul className="list">
            {lista.map((r) => (
              <li key={r.key} className="card">
                <div className="row between">
                  <strong className="grow">{r.label}</strong>
                  <strong>{valorRegra(r)}</strong>
                </div>
                <span className="muted small">
                  {r.severity === "obrigatoria" ? "Obrigatória: bloqueia" : "Alerta: avisa sem bloquear"}
                  {" · "}{FONTE[r.source] ?? r.source}{" · "}{ORIGEM[r.origin] ?? r.origin}: {r.reference}
                  {r.valid_from ? ` · desde ${dataBR(r.valid_from)}` : ""}
                  {r.source !== "padrao" && !r.validated ? " · ainda não validada" : ""}
                </span>
                {gerePessoal(user) && !trocando && (
                  <button className="pequeno fit" onClick={() => setTrocando(r)}>Trocar valor</button>
                )}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
      <Historico estado={historico} aoMudar={recarregar} />
    </>
  );
}

function TrocarRegra({ lojaId, regra, aoFechar, aoSalvar }: {
  lojaId: string; regra: Regra; aoFechar: () => void; aoSalvar: () => Promise<void>;
}) {
  const acao = useAcao();
  const [valor, setValor] = useState(regra.kind === "bool" ? String(regra.value) : String(regra.value));
  const [escopo, setEscopo] = useState("loja");
  const [origem, setOrigem] = useState("cct");
  const [referencia, setReferencia] = useState("");
  const [desde, setDesde] = useState("");
  return (
    <form className="card stack" onSubmit={(e: FormEvent) => {
      e.preventDefault();
      void acao.rodar(async () => {
        await api("/workforce/rules", {
          method: "POST",
          body: {
            key: regra.key, value: regra.kind === "bool" ? valor === "true" : Number(valor),
            store_id: escopo === "loja" ? lojaId : null, origin: origem, reference: referencia, valid_from: desde,
          },
        });
        await aoSalvar();
        aoFechar();
      });
    }}>
      <h3>{regra.label}</h3>
      <p className="muted small">Valor atual: {valorRegra(regra)}. O valor antigo fica no histórico; nada é apagado.</p>
      {regra.kind === "bool" ? (
        <label>
          Novo valor
          <select value={valor} onChange={(e) => setValor(e.target.value)}>
            <option value="true">Sim</option>
            <option value="false">Não</option>
          </select>
        </label>
      ) : (
        <label>
          Novo valor {regra.kind === "minutes" ? "(em minutos)" : ""}
          <input type="number" inputMode="numeric" required value={valor} onChange={(e) => setValor(e.target.value)} />
        </label>
      )}
      <div className="fields">
        <label>
          Vale para
          <select value={escopo} onChange={(e) => setEscopo(e.target.value)}>
            <option value="loja">Só esta loja</option>
            <option value="organizacao">Toda a empresa</option>
          </select>
        </label>
        <label>
          Origem
          <select value={origem} onChange={(e) => setOrigem(e.target.value)}>
            {Object.entries(ORIGEM).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
      </div>
      <label>
        Fonte (documento e cláusula)
        <input required minLength={3} maxLength={200} placeholder="CCT 2026/2027, cláusula 12" value={referencia}
          onChange={(e) => setReferencia(e.target.value)} />
      </label>
      <label>
        Vale a partir de
        <input type="date" required value={desde} onChange={(e) => setDesde(e.target.value)} />
      </label>
      {acao.erro && <ErrorBox message={acao.erro} />}
      <div className="row">
        <button className="voltar" type="button" onClick={aoFechar}><span aria-hidden>←</span> Voltar</button>
        <button className="primary grow" disabled={acao.ocupado}>Salvar nova vigência</button>
      </div>
    </form>
  );
}

function Historico({ estado, aoMudar }: {
  estado: { data: Regra[] | null; error: string | null; reload: () => Promise<void> }; aoMudar: () => Promise<void>;
}) {
  const user = useUser();
  const acao = useAcao();
  const [fim, setFim] = useState<Record<string, string>>({});
  const total = estado.data?.length;
  return (
    <Secao marca="catalogo" titulo="Histórico de mudanças" resumo={total === undefined ? "Carregando…" : total === 0 ? "Só os valores da CLT" : `${total} mudança(s)`}>
      <Loaded state={estado}>
        {(lista) => (
          <ul className="plain">
            {lista.length === 0 && <li className="muted small">Nenhuma regra trocada até agora: valem os padrões da CLT.</li>}
            {lista.map((r) => (
              <li key={r.id} className="item">
                <span className="item__nome">
                  {r.label}: {valorRegra(r)}
                  <small>
                    {FONTE[r.source]} · {ORIGEM[r.origin] ?? r.origin}: {r.reference} · de {dataBR(r.valid_from)}
                    {r.valid_to ? ` até ${dataBR(r.valid_to)}` : " em diante"} · {r.validated ? "validada" : "não validada"}
                  </small>
                </span>
                {gerePessoal(user) && r.id && (
                  <div className="acoes">
                    {!r.validated && (
                      <button className="pequeno" disabled={acao.ocupado} onClick={() => void acao.rodar(async () => {
                        await api(`/workforce/rules/${r.id}/validate`, { method: "POST" });
                        await aoMudar();
                      })}>Marcar como validada</button>
                    )}
                    {!r.valid_to && (
                      <span className="row">
                        <input type="date" aria-label="Encerrar em" value={fim[r.id] ?? ""}
                          onChange={(e) => setFim({ ...fim, [r.id!]: e.target.value })} />
                        <button className="pequeno" disabled={acao.ocupado || !fim[r.id]} onClick={() => void acao.rodar(async () => {
                          await api(`/workforce/rules/${r.id}/end`, { method: "POST", body: { valid_to: fim[r.id!] } });
                          await aoMudar();
                        })}>Encerrar</button>
                      </span>
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
      {acao.erro && <ErrorBox message={acao.erro} />}
    </Secao>
  );
}
