import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { EmptyState, ErrorBox, Icon, Loaded, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { useUser } from "../../lib/auth";
import { newClientKey } from "../../lib/countQueue";
import { dataBR, DIA_LONGO, podeEditarEscalas, type Escala, type Faixa, type Pessoa, type Setor, type Turno } from "../../lib/escalas";

import { AbasEscalas, ComLoja, useAcao, useLoja } from "./comum";

/** ESC-03: escalas da loja (rascunhos nesta etapa) e o que falta cadastrar para montar uma. */
export function PeriodosPage() {
  const loja = useLoja();
  return (
    <Shell title="Escalas" subtitle="Quem trabalha em cada dia" back="/" icon="escalas"
      help="Monte a escala de um período na grade. O sistema confere as regras da CLT e a cobertura de cada setor enquanto você preenche.">
      <AbasEscalas atual="escalas" />
      <ComLoja estado={loja}>{(lojaId) => <Periodos lojaId={lojaId} />}</ComLoja>
    </Shell>
  );
}

function Periodos({ lojaId }: { lojaId: string }) {
  const user = useUser();
  const escalas = useLoad(() => api<Escala[]>(`/stores/${lojaId}/workforce/schedules`), [lojaId]);
  const [nova, setNova] = useState(false);
  return (
    <>
      <Pendencias lojaId={lojaId} />
      {podeEditarEscalas(user) && (nova
        ? <NovaEscala lojaId={lojaId} aoFechar={() => setNova(false)} />
        : <button className="primary block grande" onClick={() => setNova(true)}>+ Nova escala</button>)}
      <Loaded state={escalas}>
        {(lista) => (
          <>
            <ul className="list">
              {lista.map((e) => (
                <li key={e.id}>
                  <Link to={`/escalas/periodos/${e.id}`} className="card link-card">
                    <div className="row between">
                      <strong>{dataBR(e.starts_on)} a {dataBR(e.ends_on)}</strong>
                      <span className="badge warn">{e.status === "rascunho" ? "Rascunho" : e.status}</span>
                    </div>
                    <span className="muted small">Semana começa {e.week_start >= 5 ? "no" : "na"} {DIA_LONGO[e.week_start]}{e.note ? ` · ${e.note}` : ""}</span>
                  </Link>
                </li>
              ))}
            </ul>
            {lista.length === 0 && !nova && <EmptyState icon="escalas" title="Nenhuma escala ainda."
              text="Toque em Nova escala e escolha o período, por exemplo de 16/12 a 05/01." />}
          </>
        )}
      </Loaded>
    </>
  );
}

/** O que falta cadastrar, com o caminho até cada coisa. */
function Pendencias({ lojaId }: { lojaId: string }) {
  const dados = useLoad(async () => {
    const [setores, turnos, pessoas, faixas] = await Promise.all([
      api<Setor[]>(`/stores/${lojaId}/workforce/sectors`),
      api<Turno[]>(`/stores/${lojaId}/workforce/shifts`),
      api<Pessoa[]>(`/stores/${lojaId}/workforce/employees`),
      api<Faixa[]>(`/stores/${lojaId}/workforce/demands`),
    ]);
    return [
      { ok: setores.some((s) => s.is_active), texto: "Setores da loja", to: "/escalas" },
      { ok: turnos.some((t) => t.is_active), texto: "Turnos", to: "/escalas" },
      { ok: pessoas.some((p) => p.contracts.length > 0), texto: "Equipe com vínculo", to: "/escalas/equipe" },
      { ok: faixas.length > 0, texto: "Cobertura mínima por setor", to: "/escalas" },
    ];
  }, [lojaId]);
  const faltam = dados.data?.filter((p) => !p.ok) ?? [];
  if (!dados.data || faltam.length === 0) return null;
  return (
    <section className="card">
      <strong>Antes de montar a escala, falta cadastrar:</strong>
      <ul className="plain">
        {faltam.map((p) => (
          <li key={p.texto}>
            <Link to={p.to} className="pendencia"><Icon name="seta" size={18} /> <span className="grow">{p.texto}</span></Link>
          </li>
        ))}
      </ul>
      <p className="muted small">Sem cobertura mínima a grade funciona, mas não confere se cada setor fica coberto.</p>
    </section>
  );
}

function NovaEscala({ lojaId, aoFechar }: { lojaId: string; aoFechar: () => void }) {
  const navegar = useNavigate();
  const acao = useAcao();
  const [chave] = useState(newClientKey);
  const [inicio, setInicio] = useState("");
  const [fim, setFim] = useState("");
  const [obs, setObs] = useState("");
  const diaInicio = inicio ? (new Date(`${inicio}T12:00:00`).getDay() + 6) % 7 : null;
  return (
    <form className="card stack" onSubmit={(e: FormEvent) => {
      e.preventDefault();
      void acao.rodar(async () => {
        const criada = await api<Escala>(`/stores/${lojaId}/workforce/schedules`, {
          method: "POST", body: { client_request_id: chave, starts_on: inicio, ends_on: fim, note: obs || null },
        });
        navegar(`/escalas/periodos/${criada.id}`);
      });
    }}>
      <h3>Nova escala</h3>
      <div className="fields">
        <label>
          De
          <input type="date" required value={inicio} onChange={(e) => setInicio(e.target.value)} />
        </label>
        <label>
          Até
          <input type="date" required min={inicio || undefined} value={fim} onChange={(e) => setFim(e.target.value)} />
        </label>
      </div>
      {diaInicio !== null && (
        <p className="muted small">
          As semanas da escala vão de {DIA_LONGO[diaInicio]} a {DIA_LONGO[(diaInicio + 6) % 7]}: é nelas que o sistema conta os 5 dias de
          trabalho do 5x2 e a carga semanal. Período de até 62 dias.
        </p>
      )}
      <label>
        Observação (opcional)
        <input maxLength={300} value={obs} onChange={(e) => setObs(e.target.value)} />
      </label>
      {acao.erro && <ErrorBox message={acao.erro} />}
      <div className="row">
        <button className="voltar" type="button" onClick={aoFechar}><span aria-hidden>←</span> Voltar</button>
        <button className="primary grow" disabled={acao.ocupado}>Criar e abrir a grade</button>
      </div>
    </form>
  );
}
