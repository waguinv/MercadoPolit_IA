import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";

import { EmptyState, ErrorBox, Icon, Loaded, Secao, SecaoPlanaContext, Shell, useLoad, type IconName } from "../../components/ui";
import { api } from "../../lib/api";
import { useUser } from "../../lib/auth";
import {
  ABRANGENCIA, duracao, hhmm, paraMinutos, podeEditarEscalas,
  type ConferenciaTurno, type Feriado, type Setor, type SugestaoFeriado, type Turno,
} from "../../lib/escalas";

import { CoberturaSecao, LimitesSecao } from "./CoberturaSecoes";
import { AbasEscalas, ComLoja, Problemas, useAcao, useLoja } from "./comum";

type Parte = "turnos" | "setores" | "cobertura" | "feriados" | "limites";
const PARTES: { id: Parte; label: string; icon: IconName }[] = [
  { id: "turnos", label: "Turnos", icon: "relogio" },
  { id: "setores", label: "Setores", icon: "usuarios" },
  { id: "cobertura", label: "Cobertura", icon: "cobertura" },
  { id: "feriados", label: "Feriados", icon: "bandeira" },
  { id: "limites", label: "Saída antecipada", icon: "sino" },
];

/** ESC-01: o que a escala usa — turnos, setores, cobertura e feriados da loja, uma parte de cada vez. */
export function EscalasPage() {
  const loja = useLoja();
  return (
    <Shell title="Turnos e calendário" subtitle="Turnos, setores, cobertura e feriados" back="/" icon="escalas"
      help="Cadastre aqui os horários de trabalho da loja. O sistema confere cada turno com as regras da CLT e já traz os feriados nacionais.">
      <AbasEscalas atual="base" />
      <ComLoja estado={loja}>{(lojaId) => <Base lojaId={lojaId} />}</ComLoja>
    </Shell>
  );
}

function Base({ lojaId }: { lojaId: string }) {
  const [params, setParams] = useSearchParams();
  const pedida = params.get("parte") as Parte | null;
  const parte: Parte = PARTES.some((p) => p.id === pedida) ? pedida! : "turnos";
  const ir = (p: Parte) => setParams(p === "turnos" ? {} : { parte: p }, { replace: true });

  const ano = new Date().getFullYear();
  const turnos = useLoad(() => api<Turno[]>(`/stores/${lojaId}/workforce/shifts`), [lojaId]);
  const setores = useLoad(() => api<Setor[]>(`/stores/${lojaId}/workforce/sectors`), [lojaId]);
  const feriados = useLoad(() => api<Feriado[]>(`/stores/${lojaId}/workforce/holidays?year=${ano}`), [lojaId, ano]);

  const hoje = isoHoje();
  const proximo = feriados.data?.find((f) => f.is_active && f.day >= hoje);
  const contagem: Partial<Record<Parte, number | undefined>> = {
    turnos: turnos.data?.filter((t) => t.is_active).length,
    setores: setores.data?.filter((s) => s.is_active).length,
    feriados: feriados.data?.filter((f) => f.is_active).length,
  };

  return (
    <>
      <section className="painel" aria-label="Resumo">
        <button type="button" className="painel__item" onClick={() => ir("turnos")}>
          <span className="painel__icone"><Icon name="relogio" size={22} /></span>
          <span><strong>{contagem.turnos ?? "…"}</strong><small>turnos em uso</small></span>
        </button>
        <button type="button" className="painel__item" onClick={() => ir("setores")}>
          <span className="painel__icone"><Icon name="usuarios" size={22} /></span>
          <span><strong>{contagem.setores ?? "…"}</strong><small>setores</small></span>
        </button>
        <button type="button" className="painel__item" onClick={() => ir("feriados")}>
          <span className="painel__icone"><Icon name="bandeira" size={22} /></span>
          <span><strong>{contagem.feriados ?? "…"}</strong><small>feriados em {ano}</small></span>
        </button>
        <button type="button" className="painel__item painel__item--largo" onClick={() => ir("feriados")}>
          <span className="painel__icone"><Icon name="escalas" size={22} /></span>
          <span>
            <strong className="painel__texto">{proximo ? `${dataCurta(proximo.day)} · ${proximo.name}` : feriados.data ? "Nenhum até o fim do ano" : "…"}</strong>
            <small>próximo feriado{proximo ? ` (${diaDaSemana(proximo.day)})` : ""}</small>
          </span>
        </button>
      </section>

      <nav className="partes" role="tablist" aria-label="Partes do cadastro">
        {PARTES.map((p) => (
          <button key={p.id} type="button" role="tab" aria-selected={p.id === parte} className="partes__aba" onClick={() => ir(p.id)}>
            <Icon name={p.icon} size={18} />
            <span>{p.label}</span>
            {contagem[p.id] !== undefined && <span className="partes__num">{contagem[p.id]}</span>}
          </button>
        ))}
      </nav>

      <SecaoPlanaContext.Provider value={true}>
        {parte === "turnos" && <TurnosSecao lojaId={lojaId} turnos={turnos} />}
        {parte === "setores" && <SetoresSecao lojaId={lojaId} setores={setores} />}
        {parte === "cobertura" && <CoberturaSecao lojaId={lojaId} />}
        {parte === "feriados" && <FeriadosSecao lojaId={lojaId} anoAtual={ano} aoMudar={feriados.reload} />}
        {parte === "limites" && <LimitesSecao lojaId={lojaId} />}
      </SecaoPlanaContext.Provider>
    </>
  );
}

type Carga<T> = ReturnType<typeof useLoad<T>>;

// ---------------- Turnos ----------------
function TurnosSecao({ lojaId, turnos }: { lojaId: string; turnos: Carga<Turno[]> }) {
  const user = useUser();
  const [novo, setNovo] = useState(false);
  const [editando, setEditando] = useState<string | null>(null);
  const ativos = turnos.data?.filter((t) => t.is_active).length;
  const pode = podeEditarEscalas(user);
  return (
    <Secao marca="relogio" titulo="Turnos"
      resumo={ativos === undefined ? "Carregando…" : ativos === 0 ? "Nenhum turno ainda" : `${ativos} turno(s) em uso · a barra mostra o dia de 0h a 24h`}>
      {pode && !novo && <button className="primary" onClick={() => { setNovo(true); setEditando(null); }}>+ Novo turno</button>}
      {novo && <TurnoForm lojaId={lojaId} existentes={turnos.data ?? []} aoFechar={() => setNovo(false)} aoSalvar={turnos.reload} />}
      <Loaded state={turnos}>
        {(lista) => (
          <ul className="plain turnos">
            {lista.length === 0 && !novo && <EmptyState icon="relogio" title="Nenhum turno cadastrado."
              text="Toque em + Novo turno: escolha a entrada e a jornada, e o sistema calcula a saída e o intervalo." />}
            {lista.map((t) => editando === t.id ? (
              <li key={t.id} className="turno turno--editando">
                <TurnoForm lojaId={lojaId} turno={t} existentes={lista} aoFechar={() => setEditando(null)} aoSalvar={turnos.reload} />
              </li>
            ) : (
              <li key={t.id} className={t.is_active ? "turno" : "turno turno--fora"}>
                <div className="turno__topo">
                  <span className="turno__codigo">{t.code}</span>
                  <span className="turno__nome">
                    <strong>{t.name}</strong>
                    <small>{hhmm(t.start_minute)} às {hhmm(t.end_minute)}{t.crosses_midnight ? " (dia seguinte)" : ""}</small>
                  </span>
                  {t.is_active
                    ? <span className="turno__total">{duracao(t.worked_minutes)}<small>trabalho</small></span>
                    : <span className="badge neutral">Fora de uso</span>}
                </div>
                <LinhaDoTempo inicio={t.start_minute} fim={t.end_minute} intervalo={t.break_minutes} inicioIntervalo={t.break_start_minute} />
                <p className="turno__intervalo">
                  Intervalo de {duracao(t.break_minutes)}
                  {t.break_start_minute !== null ? `, das ${hhmm(t.break_start_minute)} às ${hhmm((t.break_start_minute + t.break_minutes) % 1440)}` : ", sem horário fixo"}
                </p>
                <Problemas lista={t.problems} />
                {pode && (
                  <div className="acoes">
                    <button className="pequeno" onClick={() => { setEditando(t.id); setNovo(false); }}>Alterar</button>
                    <AtivarTurno turno={t} aoMudar={turnos.reload} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </Secao>
  );
}

/** Barra de 24 horas: trabalho em verde, intervalo em claro. Turno que vira a noite aparece nas duas pontas. */
function LinhaDoTempo({ inicio, fim, intervalo, inicioIntervalo }: {
  inicio: number; fim: number; intervalo: number; inicioIntervalo: number | null;
}) {
  const faixas = (a: number, b: number): [number, number][] => (b > a ? [[a, b]] : [[a, 1440], [0, b]]);
  const pct = (m: number) => `${(m / 1440) * 100}%`;
  const trabalho = faixas(inicio, fim);
  const pausa = inicioIntervalo !== null && intervalo > 0 ? faixas(inicioIntervalo, (inicioIntervalo + intervalo) % 1440 || 1440) : [];
  return (
    <div className="linha" aria-hidden>
      <div className="linha__trilho">
        {trabalho.map(([a, b]) => <span key={`t${a}`} className="linha__trabalho" style={{ left: pct(a), width: pct(b - a) }} />)}
        {pausa.map(([a, b]) => <span key={`p${a}`} className="linha__pausa" style={{ left: pct(a), width: pct(b - a) }} />)}
      </div>
      <div className="linha__horas"><span>0h</span><span>6h</span><span>12h</span><span>18h</span><span>24h</span></div>
    </div>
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

/** Jornadas comuns: escolhida a entrada, o sistema calcula a saída e sugere o intervalo no meio do turno. */
const JORNADAS = [
  { id: "7h20", label: "7h20 + 1h intervalo (6 dias/sem.)", trabalho: 440, intervalo: 60 },
  { id: "8h48", label: "8h48 + 1h intervalo (5 dias/sem.)", trabalho: 528, intervalo: 60 },
  { id: "8h", label: "8h + 1h intervalo", trabalho: 480, intervalo: 60 },
  { id: "8h-2h", label: "8h + 2h intervalo", trabalho: 480, intervalo: 120 },
  { id: "6h", label: "6h + 15 min intervalo", trabalho: 360, intervalo: 15 },
  { id: "4h", label: "4h sem intervalo", trabalho: 240, intervalo: 0 },
  { id: "outro", label: "Outro horário (digitar)", trabalho: 0, intervalo: 0 },
] as const;

/** Código curto gerado do nome e da entrada (Abertura às 06:00 → A600); se já existir, ganha uma letra no fim. */
export function codigoSugerido(nome: string, entrada: number | null, usados: string[]): string {
  const letra = (nome.trim().match(/[A-Za-zÀ-ÿ]/)?.[0] ?? "T").normalize("NFD").replace(/[̀-ͯ]/g, "").toUpperCase();
  const base = entrada === null ? letra : `${letra}${Math.floor(entrada / 60)}${String(entrada % 60).padStart(2, "0")}`;
  const ocupados = new Set(usados.map((u) => u.toUpperCase()));
  if (!ocupados.has(base)) return base;
  for (const extra of "BCDEFGHJKLMNPQRSTUVWXYZ") if (!ocupados.has(base + extra)) return base + extra;
  return base;
}

const arredonda30 = (m: number) => Math.round(m / 30) * 30;

function TurnoForm({ lojaId, turno, existentes, aoFechar, aoSalvar }: {
  lojaId: string; turno?: Turno; existentes: Turno[]; aoFechar: () => void; aoSalvar: () => Promise<void>;
}) {
  const acao = useAcao();
  const [nome, setNome] = useState(turno?.name ?? "");
  const [codigo, setCodigo] = useState(turno?.code ?? "");
  const [codigoManual, setCodigoManual] = useState(!!turno);
  const [inicio, setInicio] = useState(turno ? hhmm(turno.start_minute) : "");
  const [jornada, setJornada] = useState<string>(turno ? "outro" : "7h20");
  const [fim, setFim] = useState(turno ? hhmm(turno.end_minute) : "");
  const [intervalo, setIntervalo] = useState(String(turno?.break_minutes ?? 60));
  const [inicioIntervalo, setInicioIntervalo] = useState(turno?.break_start_minute != null ? hhmm(turno.break_start_minute) : "");
  const [conferencia, setConferencia] = useState<ConferenciaTurno | null>(null);

  const ini = paraMinutos(inicio);
  const preset = JORNADAS.find((j) => j.id === jornada) ?? JORNADAS[JORNADAS.length - 1];
  const automatico = preset.id !== "outro";

  // Jornada escolhida: saída, intervalo e início do intervalo calculados, sem digitar.
  useEffect(() => {
    if (!automatico || ini === null) return;
    setFim(hhmm((ini + preset.trabalho + preset.intervalo) % 1440));
    setIntervalo(String(preset.intervalo));
    setInicioIntervalo(preset.intervalo > 0 ? hhmm((ini + arredonda30(preset.trabalho / 2)) % 1440) : "");
  }, [automatico, ini, preset]);

  const usados = useMemo(() => existentes.filter((t) => t.id !== turno?.id).map((t) => t.code), [existentes, turno]);
  useEffect(() => {
    if (!codigoManual) setCodigo(codigoSugerido(nome, ini, usados));
  }, [codigoManual, nome, ini, usados]);

  const f = paraMinutos(fim);
  const brk = Number(intervalo);
  const brkIni = inicioIntervalo ? paraMinutos(inicioIntervalo) : null;
  const pronto = ini !== null && f !== null && ini !== f && Number.isInteger(brk) && brk >= 0 && (!inicioIntervalo || brkIni !== null);
  const igual = pronto ? existentes.find((t) => t.id !== turno?.id && t.is_active && t.start_minute === ini && t.end_minute === f
    && t.break_minutes === brk && t.break_start_minute === brkIni) : undefined;

  // Confere com o servidor enquanto a pessoa preenche: o resultado é o mesmo validador que vai gravar.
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
    <form className="turno-form" onSubmit={(e: FormEvent) => {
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
        <label>
          Nome
          <input required autoFocus={!turno} maxLength={100} placeholder="Abertura" value={nome} onChange={(e) => setNome(e.target.value)} />
        </label>
        <label>
          Entrada
          <input type="time" required value={inicio} onChange={(e) => setInicio(e.target.value)} />
        </label>
      </div>
      <label>
        Jornada (trabalho + intervalo)
        <select value={jornada} onChange={(e) => setJornada(e.target.value)}>
          {JORNADAS.map((j) => <option key={j.id} value={j.id}>{j.label}</option>)}
        </select>
      </label>
      <div className="fields">
        <label>
          Saída{automatico && <small className="calculado">calculada</small>}
          <input type="time" required readOnly={automatico} value={fim} onChange={(e) => setFim(e.target.value)} />
        </label>
        <label>
          Intervalo (minutos){automatico && <small className="calculado">calculado</small>}
          <input type="number" inputMode="numeric" min={0} max={600} required readOnly={automatico} value={intervalo}
            onChange={(e) => setIntervalo(e.target.value)} />
        </label>
        <label>
          Início do intervalo{automatico && inicioIntervalo && <small className="calculado">sugerido</small>}
          <input type="time" value={inicioIntervalo} onChange={(e) => setInicioIntervalo(e.target.value)} />
        </label>
        {!turno && (
          <label>
            Código{!codigoManual && <small className="calculado">automático</small>}
            <input required maxLength={10} pattern="[0-9A-Za-z]+" value={codigo}
              onChange={(e) => { setCodigoManual(true); setCodigo(e.target.value.toUpperCase()); }} />
          </label>
        )}
      </div>
      {pronto && f !== null && (
        <LinhaDoTempo inicio={ini!} fim={f} intervalo={brk} inicioIntervalo={brkIni} />
      )}
      {conferencia && (
        <p className="notice ok" role="status">
          Permanência {duracao(conferencia.span_minutes)} · trabalho {duracao(conferencia.worked_minutes)}
          {conferencia.crosses_midnight ? " · termina no dia seguinte" : ""}
        </p>
      )}
      {igual && <p className="notice warn">Já existe um turno igual: {igual.code} · {igual.name}. Confira antes de salvar.</p>}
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
function SetoresSecao({ lojaId, setores }: { lojaId: string; setores: Carga<Setor[]> }) {
  const user = useUser();
  const acao = useAcao();
  const [nome, setNome] = useState("");
  const ativos = setores.data?.filter((s) => s.is_active);
  return (
    <Secao marca="usuarios" titulo="Setores"
      resumo={ativos === undefined ? "Carregando…" : ativos.length === 0 ? "Nenhum setor ainda" : `${ativos.length} setor(es) em uso`}>
      <p className="muted small">Onde cada pessoa trabalha: caixa, padaria, reposição… A escala confere a cobertura de cada setor.</p>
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
      {acao.erro && <ErrorBox message={acao.erro} />}
      <Loaded state={setores}>
        {(lista) => (
          <ul className="plain etiquetas">
            {lista.length === 0 && <li className="muted small">Nenhum setor cadastrado.</li>}
            {lista.map((s) => (
              <li key={s.id} className={s.is_active ? "etiqueta" : "etiqueta etiqueta--fora"}>
                <span>{s.name}</span>
                {podeEditarEscalas(user) && (
                  <button className="link" disabled={acao.ocupado} onClick={() => void acao.rodar(async () => {
                    await api(`/workforce/sectors/${s.id}`, { method: "PATCH", body: { is_active: !s.is_active } });
                    await setores.reload();
                  })}>{s.is_active ? "Desativar" : "Reativar"}</button>
                )}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
    </Secao>
  );
}

// ---------------- Feriados ----------------
const MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"];
const SEMANA = ["dom", "seg", "ter", "qua", "qui", "sex", "sáb"];
const partesData = (iso: string) => iso.split("-").map(Number) as [number, number, number];
const diaDaSemana = (iso: string) => { const [a, m, d] = partesData(iso); return SEMANA[new Date(a, m - 1, d).getDay()]!; };
const dataCurta = (iso: string) => { const [, m, d] = partesData(iso); return `${String(d).padStart(2, "0")}/${String(m).padStart(2, "0")}`; };
function isoHoje(): string {
  const h = new Date();
  return `${h.getFullYear()}-${String(h.getMonth() + 1).padStart(2, "0")}-${String(h.getDate()).padStart(2, "0")}`;
}

function FeriadosSecao({ lojaId, anoAtual, aoMudar }: { lojaId: string; anoAtual: number; aoMudar: () => Promise<void> }) {
  const user = useUser();
  const pode = podeEditarEscalas(user);
  const [ano, setAno] = useState(anoAtual);
  const feriados = useLoad(() => api<Feriado[]>(`/stores/${lojaId}/workforce/holidays?year=${ano}`), [lojaId, ano]);
  const sugestoes = useLoad(() => api<SugestaoFeriado[]>(`/stores/${lojaId}/workforce/holidays/suggestions?year=${ano}`), [lojaId, ano]);
  const acao = useAcao();
  const [novo, setNovo] = useState(false);
  const recarregar = async () => { await Promise.all([feriados.reload(), sugestoes.reload(), aoMudar()]); };
  const ativos = feriados.data?.filter((f) => f.is_active).length;

  const porMes = useMemo(() => {
    const grupos = new Map<number, Feriado[]>();
    for (const f of feriados.data ?? []) {
      const mes = partesData(f.day)[1];
      grupos.set(mes, [...(grupos.get(mes) ?? []), f]);
    }
    return [...grupos.entries()];
  }, [feriados.data]);

  return (
    <Secao marca="bandeira" titulo="Feriados" resumo={ativos === undefined ? "Carregando…" : `${ativos} feriado(s) em ${ano}`}>
      <p className="notice">
        <strong>Os feriados nacionais entram sozinhos, todo ano.</strong> Os da cidade e do estado você cadastra uma vez,
        com "Repetir todo ano". A escala não deixa marcar trabalho em feriado sem convenção coletiva (Lei 10.101/2000).
      </p>
      <div className="ano">
        <button type="button" className="pequeno" aria-label={`Ano ${ano - 1}`} onClick={() => setAno(ano - 1)}>‹ {ano - 1}</button>
        <strong>{ano}</strong>
        <button type="button" className="pequeno" aria-label={`Ano ${ano + 1}`} onClick={() => setAno(ano + 1)}>{ano + 1} ›</button>
      </div>

      {pode && (sugestoes.data?.length ?? 0) > 0 && (
        <div className="sugestoes">
          <p><strong>Confirme se valem na sua cidade</strong><small> Um toque inclui, e passa a repetir todo ano com a data certa.</small></p>
          <div className="sugestoes__lista">
            {sugestoes.data!.map((s) => (
              <button key={s.rule} type="button" className="sugestao" disabled={acao.ocupado} onClick={() => void acao.rodar(async () => {
                await api(`/stores/${lojaId}/workforce/holidays/suggestions?year=${ano}`, { method: "POST", body: { rule: s.rule } });
                await recarregar();
              })}>+ {s.name} <small>{dataCurta(s.day)} · {diaDaSemana(s.day)}</small></button>
            ))}
          </div>
        </div>
      )}
      {acao.erro && <ErrorBox message={acao.erro} />}

      <Loaded state={feriados}>
        {() => (
          <div className="calendario">
            {porMes.map(([mes, lista]) => (
              <section key={mes} className="calendario__mes">
                <h4>{MESES[mes - 1]}</h4>
                <ul className="plain">
                  {lista.map((f) => (
                    <LinhaFeriado key={f.id ?? `${f.rule}-${f.day}`} f={f} ano={ano} lojaId={lojaId} pode={pode} acao={acao} aoMudar={recarregar} />
                  ))}
                </ul>
              </section>
            ))}
          </div>
        )}
      </Loaded>

      {pode && (novo
        ? <NovoFeriado lojaId={lojaId} ano={ano} aoFechar={() => setNovo(false)} aoSalvar={recarregar} />
        : <button onClick={() => setNovo(true)}>+ Feriado da cidade ou do estado</button>)}
    </Secao>
  );
}

function LinhaFeriado({ f, ano, lojaId, pode, acao, aoMudar }: {
  f: Feriado; ano: number; lojaId: string; pode: boolean; acao: ReturnType<typeof useAcao>; aoMudar: () => Promise<void>;
}) {
  const [, , dia] = partesData(f.day);
  const rodar = (fn: () => Promise<unknown>) => void acao.rodar(async () => { await fn(); await aoMudar(); });
  return (
    <li className={f.is_active ? "feriado" : "feriado feriado--fora"}>
      <span className="feriado__data"><strong>{dia}</strong><small>{diaDaSemana(f.day)}</small></span>
      <span className="feriado__nome">
        <strong>{f.name}</strong>
        <span className="feriado__tags">
          <span className="tag">{ABRANGENCIA[f.scope] ?? f.scope}</span>
          {f.automatic && <span className="tag tag--auto">Automático</span>}
          {f.rule && !f.by_law && <span className="tag">Repete todo ano</span>}
          {!f.is_active && <span className="tag tag--fora">Não vale em {ano}</span>}
        </span>
      </span>
      {f.by_law || f.scope === "nacional" ? <span className="tag tag--lei">Lei: vale todo ano</span> : pode && (
        <span className="feriado__acoes">
          {f.is_active && f.id === null && f.rule && (
            <button className="link" disabled={acao.ocupado} onClick={() => rodar(() => api(`/stores/${lojaId}/workforce/holidays/dismiss`, {
              method: "POST", body: { rule: f.rule, year: ano } }))}>Não vale em {ano}</button>
          )}
          {f.is_active && f.id !== null && (
            <button className="link danger-text" disabled={acao.ocupado} onClick={() => rodar(() => api(`/workforce/holidays/${f.id}`, { method: "DELETE" }))}>
              {f.rule ? `Não vale em ${ano}` : "Remover"}
            </button>
          )}
          {!f.is_active && f.id !== null && (
            <button className="link" disabled={acao.ocupado} onClick={() => rodar(() => api(`/workforce/holidays/${f.id}/restore`, { method: "POST" }))}>
              Voltar a valer
            </button>
          )}
          {f.rule && !f.by_law && f.id !== null && (
            <button className="link" disabled={acao.ocupado} onClick={() => rodar(() => api(`/workforce/holidays/${f.id}/stop-repeat`, { method: "POST" }))}>
              Parar de repetir
            </button>
          )}
        </span>
      )}
    </li>
  );
}

function NovoFeriado({ lojaId, ano, aoFechar, aoSalvar }: { lojaId: string; ano: number; aoFechar: () => void; aoSalvar: () => Promise<void> }) {
  const acao = useAcao();
  const [dia, setDia] = useState("");
  const [nome, setNome] = useState("");
  const [abrangencia, setAbrangencia] = useState("municipal");
  const [repetir, setRepetir] = useState(true);
  return (
    <form className="turno-form" onSubmit={(e: FormEvent) => {
      e.preventDefault();
      void acao.rodar(async () => {
        await api(`/stores/${lojaId}/workforce/holidays`, { method: "POST", body: { day: dia, name: nome, scope: abrangencia, repeat: repetir } });
        await aoSalvar();
        aoFechar();
      });
    }}>
      <h3>Feriado da cidade ou do estado</h3>
      <div className="fields">
        <label>
          Data
          <input type="date" required min={`${ano - 1}-01-01`} value={dia} onChange={(e) => setDia(e.target.value)} />
        </label>
        <label>
          Abrangência
          <select value={abrangencia} onChange={(e) => setAbrangencia(e.target.value)}>
            {Object.entries(ABRANGENCIA).filter(([v]) => v !== "nacional").map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
      </div>
      <label>
        Nome
        <input required maxLength={100} placeholder="Aniversário da cidade" value={nome} onChange={(e) => setNome(e.target.value)} />
      </label>
      <label className="interruptor">
        <input type="checkbox" role="switch" checked={repetir} onChange={(e) => setRepetir(e.target.checked)} />
        <span>Repetir todo ano nesta data (cadastra uma vez só)</span>
      </label>
      {acao.erro && <ErrorBox message={acao.erro} />}
      <div className="row">
        <button className="voltar" type="button" onClick={aoFechar}><span aria-hidden>←</span> Voltar</button>
        <button className="primary grow" disabled={acao.ocupado}>Salvar feriado</button>
      </div>
    </form>
  );
}
