import { useEffect, useState, type FormEvent } from "react";

import { EmptyState, ErrorBox, Loaded, Secao, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { useUser } from "../../lib/auth";
import {
  ABRANGENCIA, dataBR, duracao, hhmm, paraMinutos, podeEditarEscalas,
  type ConferenciaTurno, type Feriado, type Setor, type Turno,
} from "../../lib/escalas";

import { CoberturaSecao, LimitesSecao } from "./CoberturaSecoes";
import { AbasEscalas, ComLoja, Problemas, useAcao, useLoja } from "./comum";

/** ESC-01: o que a escala usa — setores, turnos e feriados da loja. */
export function EscalasPage() {
  const loja = useLoja();
  return (
    <Shell title="Turnos e calendário" subtitle="Turnos, setores, cobertura e feriados" back="/" icon="escalas"
      help="Cadastre aqui os horários de trabalho da loja. O sistema confere cada turno com as regras da CLT.">
      <AbasEscalas atual="base" />
      <ComLoja estado={loja}>
        {(lojaId) => (
          <>
            <TurnosSecao lojaId={lojaId} />
            <SetoresSecao lojaId={lojaId} />
            <CoberturaSecao lojaId={lojaId} />
            <FeriadosSecao lojaId={lojaId} />
            <LimitesSecao lojaId={lojaId} />
          </>
        )}
      </ComLoja>
    </Shell>
  );
}

// ---------------- Turnos ----------------
function TurnosSecao({ lojaId }: { lojaId: string }) {
  const user = useUser();
  const turnos = useLoad(() => api<Turno[]>(`/stores/${lojaId}/workforce/shifts`), [lojaId]);
  const [novo, setNovo] = useState(false);
  const [editando, setEditando] = useState<string | null>(null);
  const ativos = turnos.data?.filter((t) => t.is_active).length;
  return (
    <Secao marca="escalas" titulo="Turnos" aberta
      resumo={ativos === undefined ? "Carregando…" : ativos === 0 ? "Nenhum turno ainda" : `${ativos} turno(s) em uso`}>
      <Loaded state={turnos}>
        {(lista) => (
          <ul className="plain">
            {lista.length === 0 && <EmptyState icon="escalas" title="Nenhum turno cadastrado."
              text="Exemplo: Abertura, das 06:00 às 15:48, com 1h de intervalo." />}
            {lista.map((t) => editando === t.id ? (
              <li key={t.id} className="item">
                <TurnoForm lojaId={lojaId} turno={t} aoFechar={() => setEditando(null)} aoSalvar={turnos.reload} />
              </li>
            ) : (
              <li key={t.id} className="item">
                <div className="item__topo">
                  <span className="item__nome">
                    {t.code} · {t.name}
                    <small>
                      {hhmm(t.start_minute)} às {hhmm(t.end_minute)}{t.crosses_midnight ? " (termina no dia seguinte)" : ""}
                      {" · "}intervalo {duracao(t.break_minutes)}{t.break_start_minute !== null ? ` às ${hhmm(t.break_start_minute)}` : ""}
                      {" · "}trabalho {duracao(t.worked_minutes)}
                    </small>
                  </span>
                  {!t.is_active && <span className="badge neutral">Fora de uso</span>}
                </div>
                <Problemas lista={t.problems} />
                {podeEditarEscalas(user) && (
                  <div className="acoes">
                    <button className="pequeno" onClick={() => setEditando(t.id)}>Alterar</button>
                    <AtivarTurno turno={t} aoMudar={turnos.reload} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
      {podeEditarEscalas(user) && (novo
        ? <TurnoForm lojaId={lojaId} aoFechar={() => setNovo(false)} aoSalvar={turnos.reload} />
        : <button onClick={() => setNovo(true)}>+ Novo turno</button>)}
    </Secao>
  );
}

function AtivarTurno({ turno, aoMudar }: { turno: Turno; aoMudar: () => Promise<void> }) {
  const acao = useAcao();
  return (
    <>
      <button className="pequeno" disabled={acao.ocupado} onClick={() => void acao.rodar(async () => {
        await api(`/workforce/shifts/${turno.id}`, { method: "PATCH", body: { is_active: !turno.is_active } });
        await aoMudar();
      })}>{turno.is_active ? "Tirar de uso" : "Voltar a usar"}</button>
      {acao.erro && <ErrorBox message={acao.erro} />}
    </>
  );
}

function TurnoForm({ lojaId, turno, aoFechar, aoSalvar }: {
  lojaId: string; turno?: Turno; aoFechar: () => void; aoSalvar: () => Promise<void>;
}) {
  const acao = useAcao();
  const [codigo, setCodigo] = useState(turno?.code ?? "");
  const [nome, setNome] = useState(turno?.name ?? "");
  const [inicio, setInicio] = useState(turno ? hhmm(turno.start_minute) : "");
  const [fim, setFim] = useState(turno ? hhmm(turno.end_minute) : "");
  const [intervalo, setIntervalo] = useState(String(turno?.break_minutes ?? 60));
  const [inicioIntervalo, setInicioIntervalo] = useState(turno?.break_start_minute != null ? hhmm(turno.break_start_minute) : "");
  const [conferencia, setConferencia] = useState<ConferenciaTurno | null>(null);

  const ini = paraMinutos(inicio);
  const f = paraMinutos(fim);
  const brk = Number(intervalo);
  const brkIni = inicioIntervalo ? paraMinutos(inicioIntervalo) : null;
  const pronto = ini !== null && f !== null && ini !== f && Number.isInteger(brk) && brk >= 0 && (!inicioIntervalo || brkIni !== null);

  // Confere com o servidor enquanto a pessoa digita: o resultado é o mesmo validador que vai gravar.
  useEffect(() => {
    if (!pronto) { setConferencia(null); return; }
    let ativo = true;
    const t = setTimeout(() => {
      api<ConferenciaTurno>(`/stores/${lojaId}/workforce/shifts/check`, {
        method: "POST",
        body: { code: codigo || "X", name: nome || "X", start_minute: ini, end_minute: f, break_minutes: brk, break_start_minute: brkIni },
      }).then((c) => { if (ativo) setConferencia(c); }).catch(() => { if (ativo) setConferencia(null); });
    }, 300);
    return () => { ativo = false; clearTimeout(t); };
  }, [lojaId, ini, f, brk, brkIni, pronto, codigo, nome]);

  const bloqueado = conferencia?.problems.some((p) => p.severity === "obrigatoria") ?? false;
  return (
    <form className="stack" onSubmit={(e: FormEvent) => {
      e.preventDefault();
      void acao.rodar(async () => {
        const corpo = { start_minute: ini, end_minute: f, break_minutes: brk, break_start_minute: brkIni };
        if (turno) await api(`/workforce/shifts/${turno.id}`, { method: "PATCH", body: { ...corpo, name: nome } });
        else await api(`/stores/${lojaId}/workforce/shifts`, { method: "POST", body: { ...corpo, code: codigo, name: nome } });
        await aoSalvar();
        aoFechar();
      });
    }}>
      <h3>{turno ? `Alterar turno ${turno.code}` : "Novo turno"}</h3>
      <div className="fields">
        {!turno && (
          <label>
            Código
            <input required maxLength={10} pattern="[0-9A-Za-z]+" placeholder="A" value={codigo}
              onChange={(e) => setCodigo(e.target.value.toUpperCase())} />
          </label>
        )}
        <label className={turno ? "" : undefined}>
          Nome
          <input required maxLength={100} placeholder="Abertura" value={nome} onChange={(e) => setNome(e.target.value)} />
        </label>
        <label>
          Entrada
          <input type="time" required value={inicio} onChange={(e) => setInicio(e.target.value)} />
        </label>
        <label>
          Saída
          <input type="time" required value={fim} onChange={(e) => setFim(e.target.value)} />
        </label>
        <label>
          Intervalo (minutos)
          <input type="number" inputMode="numeric" min={0} max={600} required value={intervalo}
            onChange={(e) => setIntervalo(e.target.value)} />
        </label>
        <label>
          Início do intervalo
          <input type="time" value={inicioIntervalo} onChange={(e) => setInicioIntervalo(e.target.value)} />
        </label>
      </div>
      {conferencia && (
        <p className="notice ok" role="status">
          Permanência {duracao(conferencia.span_minutes)} · trabalho {duracao(conferencia.worked_minutes)}
          {conferencia.crosses_midnight ? " · termina no dia seguinte" : ""}
        </p>
      )}
      {conferencia && <Problemas lista={conferencia.problems} />}
      {acao.erro && <ErrorBox message={acao.erro} />}
      <div className="row">
        <button className="voltar" type="button" onClick={aoFechar}><span aria-hidden>←</span> Voltar</button>
        <button className="primary grow" disabled={acao.ocupado || !pronto || bloqueado}>Salvar turno</button>
      </div>
    </form>
  );
}

// ---------------- Setores ----------------
function SetoresSecao({ lojaId }: { lojaId: string }) {
  const user = useUser();
  const setores = useLoad(() => api<Setor[]>(`/stores/${lojaId}/workforce/sectors`), [lojaId]);
  const acao = useAcao();
  const [nome, setNome] = useState("");
  const ativos = setores.data?.filter((s) => s.is_active);
  return (
    <Secao marca="usuarios" titulo="Setores"
      resumo={ativos === undefined ? "Carregando…" : ativos.length === 0 ? "Nenhum setor ainda" : ativos.map((s) => s.name).join(", ")}>
      <p className="muted small">Onde cada pessoa trabalha: caixa, padaria, reposição… A escala confere a cobertura de cada setor.</p>
      <Loaded state={setores}>
        {(lista) => (
          <ul className="plain">
            {lista.map((s) => (
              <li key={s.id} className="item item--linha">
                <span className="item__nome">{s.name}</span>
                {!s.is_active && <span className="badge neutral">Desativado</span>}
                {podeEditarEscalas(user) && (
                  <button className="pequeno" disabled={acao.ocupado} onClick={() => void acao.rodar(async () => {
                    await api(`/workforce/sectors/${s.id}`, { method: "PATCH", body: { is_active: !s.is_active } });
                    await setores.reload();
                  })}>{s.is_active ? "Desativar" : "Reativar"}</button>
                )}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
      {acao.erro && <ErrorBox message={acao.erro} />}
      {podeEditarEscalas(user) && (
        <form className="row" onSubmit={(e: FormEvent) => {
          e.preventDefault();
          void acao.rodar(async () => {
            await api(`/stores/${lojaId}/workforce/sectors`, { method: "POST", body: { name: nome } });
            setNome("");
            await setores.reload();
          });
        }}>
          <label className="grow">
            Novo setor
            <input required maxLength={100} placeholder="Padaria" value={nome} onChange={(e) => setNome(e.target.value)} />
          </label>
          <button className="primary" disabled={acao.ocupado}>Adicionar</button>
        </form>
      )}
    </Secao>
  );
}

// ---------------- Feriados ----------------
function FeriadosSecao({ lojaId }: { lojaId: string }) {
  const user = useUser();
  const [ano, setAno] = useState(new Date().getFullYear());
  const feriados = useLoad(() => api<Feriado[]>(`/stores/${lojaId}/workforce/holidays?year=${ano}`), [lojaId, ano]);
  const acao = useAcao();
  const [dia, setDia] = useState("");
  const [nome, setNome] = useState("");
  const [abrangencia, setAbrangencia] = useState("municipal");
  const total = feriados.data?.length;
  return (
    <Secao marca="sino" titulo="Feriados" resumo={total === undefined ? "Carregando…" : `${total} em ${ano}`}>
      <p className="muted small">
        Sem convenção coletiva, a loja não deve escalar ninguém em feriado (Lei 10.101/2000, art. 6º-A).
        Os nacionais de data fixa são carregados de uma vez; os da cidade e do estado, a loja cadastra.
      </p>
      <div className="row">
        <button className="pequeno" onClick={() => setAno(ano - 1)}>← {ano - 1}</button>
        <strong className="grow" style={{ textAlign: "center" }}>{ano}</strong>
        <button className="pequeno" onClick={() => setAno(ano + 1)}>{ano + 1} →</button>
      </div>
      <Loaded state={feriados}>
        {(lista) => (
          <ul className="plain card">
            {lista.length === 0 && <li className="muted small">Nenhum feriado cadastrado em {ano}.</li>}
            {lista.map((h) => (
              <li key={h.id} className="item item--linha">
                <span className="item__nome">{dataBR(h.day)} · {h.name}<small>{ABRANGENCIA[h.scope] ?? h.scope}</small></span>
                {podeEditarEscalas(user) && (
                  <button className="pequeno danger-text" disabled={acao.ocupado} onClick={() => void acao.rodar(async () => {
                    await api(`/workforce/holidays/${h.id}`, { method: "DELETE" });
                    await feriados.reload();
                  })}>Remover</button>
                )}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
      {acao.erro && <ErrorBox message={acao.erro} />}
      {podeEditarEscalas(user) && (
        <>
          <button disabled={acao.ocupado} onClick={() => void acao.rodar(async () => {
            await api(`/stores/${lojaId}/workforce/holidays/national`, { method: "POST", body: { year: ano } });
            await feriados.reload();
          })}>Carregar feriados nacionais de {ano}</button>
          <form className="stack" onSubmit={(e: FormEvent) => {
            e.preventDefault();
            void acao.rodar(async () => {
              await api(`/stores/${lojaId}/workforce/holidays`, { method: "POST", body: { day: dia, name: nome, scope: abrangencia } });
              setDia("");
              setNome("");
              await feriados.reload();
            });
          }}>
            <h3>Outro feriado</h3>
            <div className="fields">
              <label>
                Data
                <input type="date" required value={dia} onChange={(e) => setDia(e.target.value)} />
              </label>
              <label>
                Abrangência
                <select value={abrangencia} onChange={(e) => setAbrangencia(e.target.value)}>
                  {Object.entries(ABRANGENCIA).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                </select>
              </label>
            </div>
            <label>
              Nome
              <input required maxLength={100} placeholder="Aniversário da cidade" value={nome} onChange={(e) => setNome(e.target.value)} />
            </label>
            <button className="primary" disabled={acao.ocupado}>Adicionar feriado</button>
          </form>
        </>
      )}
    </Secao>
  );
}
