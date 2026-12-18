import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { AssistenteIA } from "../../components/AssistenteIA";
import { ErrorBox, FilterChips, Loading, Secao, Shell } from "../../components/ui";
import { api, ApiError, errorMessage } from "../../lib/api";
import type { RespostaIA } from "../../lib/assistente";
import { useUser } from "../../lib/auth";
import {
  chave, dataBR, DIA_CURTO, DIA_LONGO, diaMes, duracao, escalaEditavel, ESTADO_ESCALA, hhmm, hhmmFim,
  podeAprovarFolgaFeriado, podeEditarEscalas, RESULTADO_MOTOR, type Celula, type Conflito, type Geracao, type Grade, type MudancaCelula,
  afastamento,
} from "../../lib/escalas";

import { AbasEscalas } from "./comum";

/**
 * Carrega a grade e grava as mudanças em fila: cada toque muda a tela na hora e as mudanças seguem juntas para o
 * servidor com a versão atual. Se outra pessoa salvou antes, a grade é recarregada e o aviso aparece.
 */
function useGrade(id: string) {
  const [grade, setGrade] = useState<Grade | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [salvando, setSalvando] = useState(false);
  const fila = useRef<MudancaCelula[]>([]);
  const versao = useRef(0);
  const ativo = useRef(false);
  // Resultado da última tentativa do motor nesta tela: quando ele não acha escala, a grade não muda e só a mensagem diz o porquê.
  const [tentativa, setTentativa] = useState<Geracao | null>(null);

  const carregar = useCallback(async () => {
    const g = await api<Grade>(`/workforce/schedules/${id}`);
    versao.current = g.schedule.version;
    setGrade(g);
  }, [id]);

  useEffect(() => { carregar().catch((e) => setErro(errorMessage(e))); }, [carregar]);

  const enviar = useCallback(async () => {
    if (ativo.current) return;
    ativo.current = true;
    setSalvando(true);
    try {
      while (fila.current.length > 0) {
        const lote = fila.current;
        fila.current = [];
        const g = await api<Grade>(`/workforce/schedules/${id}/cells`, {
          method: "PUT", body: { version: versao.current, changes: lote },
        });
        versao.current = g.schedule.version;
        if (fila.current.length === 0) setGrade(g);
      }
      setErro(null);
    } catch (e) {
      fila.current = [];
      setErro(e instanceof ApiError && e.status === 409 ? e.message : `Não foi possível salvar: ${errorMessage(e)} A grade foi recarregada.`);
      await carregar().catch(() => undefined);
    } finally {
      ativo.current = false;
      setSalvando(false);
    }
  }, [id, carregar]);

  const mudar = useCallback((lista: MudancaCelula[]) => {
    setGrade((g) => (g ? aplicarLocal(g, lista) : g));
    fila.current.push(...lista);
    void enviar();
  }, [enviar]);

  /** Ações da escala inteira (gerar, desfazer, corrigir, descartar): mandam a versão e recebem a grade nova. */
  const acao = useCallback(async (caminho: string, corpo: Record<string, unknown> = {}) => {
    setSalvando(true);
    try {
      // O motor pode usar todo o tempo pedido: a tela espera esse tempo e mais uma folga, em vez dos 15 s de sempre.
      const limite = typeof corpo.time_limit_s === "number" ? (corpo.time_limit_s + 45) * 1000 : undefined;
      const r = await api<Grade | (Geracao & { grid: Grade })>(`/workforce/schedules/${id}/${caminho}`, {
        method: "POST", body: { version: versao.current, ...corpo }, timeoutMs: limite,
      });
      const g = "grid" in r ? r.grid : r;
      setTentativa("grid" in r ? { status: r.status, message: r.message, seconds: r.seconds, uncovered_minutes: r.uncovered_minutes } : null);
      versao.current = g.schedule.version;
      setGrade(g);
      setErro(null);
    } catch (e) {
      setErro(errorMessage(e));
      await carregar().catch(() => undefined);
    } finally {
      setSalvando(false);
    }
  }, [id, carregar]);

  /** Exclui o rascunho (só se nunca foi publicado). Devolve true quando apagou. */
  const excluir = useCallback(async () => {
    setSalvando(true);
    try {
      await api<void>(`/workforce/schedules/${id}/delete-draft`, { method: "POST", body: { version: versao.current } });
      return true;
    } catch (e) {
      setErro(errorMessage(e));
      await carregar().catch(() => undefined);
      return false;
    } finally {
      setSalvando(false);
    }
  }, [id, carregar]);

  return { grade, erro, salvando, mudar, acao, excluir, tentativa, recarregar: carregar };
}

/** Mostra a mudança na hora, antes da resposta do servidor (o relatório chega com a resposta). */
function aplicarLocal(g: Grade, lista: MudancaCelula[]): Grade {
  const inicio = g.schedule.starts_on;
  const cels = new Map([...g.cells, ...g.history].map((c) => [chave(c.employee_id, c.day), c]));
  for (const m of lista) {
    const k = chave(m.employee_id, m.day);
    if (m.kind === "vazio") { cels.delete(k); continue; }
    const t = g.shifts.find((s) => s.id === m.shift_id);
    const antes = cels.get(k);
    cels.set(k, {
      approved: m.kind === "compensa" && antes?.kind === "compensa" ? antes.approved : undefined,
      employee_id: m.employee_id, day: m.day, kind: m.kind, shift_code: m.kind === "turno" ? t?.code ?? "?" : null,
      sector_id: m.sector_id ?? null, start_minute: t?.start_minute ?? null, end_minute: t?.end_minute ?? null,
      break_minutes: t?.break_minutes ?? null, break_start_minute: t?.break_start_minute ?? null,
    });
  }
  const todas = [...cels.values()];
  return { ...g, cells: todas.filter((c) => c.day >= inicio), history: todas.filter((c) => c.day < inicio) };
}

type Pincel = { tipo: "escolher" } | { tipo: "turno"; shiftId: string } | { tipo: "folga" } | { tipo: "compensa" } | { tipo: "vazio" };

/** ESC-04: grade da escala. */
export function GradePage() {
  const { scheduleId } = useParams();
  const user = useUser();
  const { grade, erro, salvando, mudar, acao, excluir, tentativa, recarregar } = useGrade(scheduleId!);
  const [pincel, setPincel] = useState<Pincel>({ tipo: "escolher" });
  const [setorFiltro, setSetorFiltro] = useState("");
  const [historico, setHistorico] = useState(false);
  const [aberta, setAberta] = useState<{ emp: string; dia: string } | null>(null);
  const editar = podeEditarEscalas(user) && !!grade && escalaEditavel(grade.schedule.status);
  const faltaHistorico = !!grade?.report.issues.some((i) => i.rule === "historico_incompleto");

  const titulo = grade ? `${dataBR(grade.schedule.starts_on)} a ${dataBR(grade.schedule.ends_on)}` : "Escala";
  return (
    <Shell title={titulo}
      subtitle={grade ? `${ESTADO_ESCALA[grade.schedule.status] ?? grade.schedule.status} · versão ${grade.schedule.version}${salvando ? " · salvando…" : ""}` : undefined}
      back="/escalas/periodos" icon="escalas">
      <AbasEscalas atual="escalas" />
      {erro && <ErrorBox message={erro} retry={recarregar} />}
      {!grade ? (!erro && <Loading />) : (
        <>
          <Estado grade={grade} podeEditar={podeEditarEscalas(user)} ocupado={salvando} acao={acao} excluir={excluir} />
          <AprovacaoFolgaFeriado grade={grade} podeAprovar={podeAprovarFolgaFeriado(user)} editar={editar}
            ocupado={salvando} acao={acao} mudar={mudar} />
          <Resumo grade={grade} />
          {editar && <Gerador grade={grade} tentativa={tentativa} ocupado={salvando} acao={acao} />}
          {faltaHistorico && !historico && (
            <p className="notice warn">
              Falta o histórico de antes de {dataBR(grade.schedule.starts_on)} (folgas e domingos trabalhados). Sem ele dá para
              simular, mas não publicar.{" "}
              <button type="button" className="link" onClick={() => setHistorico(true)}>Preencher o histórico</button>
            </p>
          )}
          {editar && <Paleta grade={grade} pincel={pincel} mudarPincel={setPincel} />}
          {grade.history_days.length > 0 && (
            <label className="check">
              <input type="checkbox" checked={historico} onChange={(e) => setHistorico(e.target.checked)} />
              Mostrar os {grade.history_days.length} dias antes do período (histórico)
            </label>
          )}
          {grade.sectors.length > 1 && (
            <FilterChips value={setorFiltro} onChange={setSetorFiltro}
              options={[{ value: "", label: "Todos os setores" }, ...grade.sectors.map((s) => ({ value: s.id, label: s.name }))]} />
          )}
          <Tabela grade={grade} setor={setorFiltro} historico={historico} aoTocar={(emp, dia) => {
            if (!editar || pincel.tipo === "escolher") { setAberta({ emp, dia }); return; }
            if (grade.history.some((c) => c.locked && c.employee_id === emp && c.day === dia)) { setAberta({ emp, dia }); return; }
            const pessoa = grade.people.find((p) => p.id === emp)!;
            if (pincel.tipo === "turno") mudar([{ employee_id: emp, day: dia, kind: "turno", shift_id: pincel.shiftId, sector_id: pessoa.sector_id }]);
            else mudar([{ employee_id: emp, day: dia, kind: pincel.tipo }]);
          }} />
          {aberta && (
            <Detalhe grade={grade} emp={aberta.emp} dia={aberta.dia} editar={editar} aoFechar={() => setAberta(null)}
              aoMudar={(m) => { mudar([m]); setAberta(null); }}
              aoRevisar={podeAprovarFolgaFeriado(user) && !salvando ? (aprovar) => {
                const item = [{ employee_id: aberta.emp, day: aberta.dia }];
                void acao("holiday-offs/review", aprovar ? { approve: item } : { reject: item });
                setAberta(null);
              } : undefined} />
          )}
          <Relatorio grade={grade} />
        </>
      )}
    </Shell>
  );
}

type Acao = (caminho: string, corpo?: Record<string, unknown>) => Promise<void>;

/** A loja exige aprovação do gerente para folga de feriado (não trava a publicação). */
const exigeAprovacao = (g: Grade) => !!g.holiday_off_approval;
const ffPendentes = (g: Grade) => (exigeAprovacao(g) ? g.cells.filter((c) => c.kind === "compensa" && !c.approved) : []);

/** Troca a folga de feriado de dia: a FF vai para o dia novo e o que estava nele vem para o dia antigo. */
export function trocaDeDia(g: Grade, ff: Celula, novoDia: string): MudancaCelula[] {
  const emp = ff.employee_id;
  const outra = g.cells.find((c) => c.employee_id === emp && c.day === novoDia);
  const turno = outra?.kind === "turno"
    ? g.shifts.find((t) => t.code === outra.shift_code && t.start_minute === outra.start_minute && t.end_minute === outra.end_minute)
    : undefined;
  const volta: MudancaCelula = !outra ? { employee_id: emp, day: ff.day, kind: "vazio" }
    : outra.kind === "turno"
      ? (turno ? { employee_id: emp, day: ff.day, kind: "turno", shift_id: turno.id, sector_id: outra.sector_id ?? undefined }
        : { employee_id: emp, day: ff.day, kind: "vazio" })
      : { employee_id: emp, day: ff.day, kind: outra.kind === "compensa" ? "compensa" : "folga" };
  return [{ employee_id: emp, day: novoDia, kind: "compensa" }, volta];
}

/** Folgas de feriado (FF) que esperam o gerente: aprovar (também na escala publicada), trocar o dia ou recusar. */
function AprovacaoFolgaFeriado({ grade, podeAprovar, editar, ocupado, acao, mudar }: {
  grade: Grade; podeAprovar: boolean; editar: boolean; ocupado: boolean; acao: Acao; mudar: (l: MudancaCelula[]) => void;
}) {
  const [trocando, setTrocando] = useState<string | null>(null);
  const pendentes = ffPendentes(grade);
  if (pendentes.length === 0) return null;
  const nome = (id: string) => grade.people.find((p) => p.id === id)?.full_name ?? "";
  const chaveDe = (c: Celula) => ({ employee_id: c.employee_id, day: c.day });
  const ordenadas = [...pendentes].sort((a, b) => a.day.localeCompare(b.day) || nome(a.employee_id).localeCompare(nome(b.employee_id)));
  return (
    <Secao marca="bandeira" titulo="Folgas de feriado aguardando o gerente"
      resumo={`${pendentes.length} folga(s) para aprovar`} aberta>
      <p className="muted small">
        A folga do feriado trabalhado (FF) precisa da aprovação do gerente, mas não impede publicar a escala: dá para aprovar
        antes ou depois. {editar
          ? "Trocar dia leva a folga para outro dia e traz o turno daquele dia para cá; Recusar deixa o dia em branco."
          : "Para trocar o dia ou recusar numa escala publicada, use Corrigir (nova revisão)."}
        {!podeAprovar && " Só o gerente da loja ou o administrador aprova."}
      </p>
      {podeAprovar && (
        <button className="primary pequeno fit" disabled={ocupado}
          onClick={() => void acao("holiday-offs/review", { approve: pendentes.map(chaveDe) })}>
          Aprovar todas ({pendentes.length})
        </button>
      )}
      <ul className="plain stack-tight">
        {ordenadas.map((c) => {
          const k = chave(c.employee_id, c.day);
          return (
            <li key={k} className="stack-tight">
              <div className="row between" style={{ flexWrap: "wrap", gap: 8 }}>
                <span className="break">{DIA_CURTO[(new Date(`${c.day}T12:00:00`).getDay() + 6) % 7]} {dataBR(c.day)} · {nome(c.employee_id)}</span>
                <span className="acoes">
                  {podeAprovar && (
                    <button className="pequeno" disabled={ocupado}
                      onClick={() => void acao("holiday-offs/review", { approve: [chaveDe(c)] })}>Aprovar</button>
                  )}
                  {editar && (
                    <button className="pequeno" disabled={ocupado} onClick={() => setTrocando(trocando === k ? null : k)}>Trocar dia</button>
                  )}
                  {podeAprovar && editar && (
                    <button className="pequeno danger-text" disabled={ocupado}
                      onClick={() => void acao("holiday-offs/review", { reject: [chaveDe(c)] })}>Recusar</button>
                  )}
                </span>
              </div>
              {trocando === k && (
                <label>
                  Novo dia da folga
                  <input type="date" min={grade.schedule.starts_on} max={grade.schedule.ends_on}
                    onChange={(e) => {
                      const novo = e.target.value;
                      if (!novo || novo === c.day) return;
                      mudar(trocaDeDia(grade, c, novo));
                      setTrocando(null);
                    }} />
                </label>
              )}
            </li>
          );
        })}
      </ul>
    </Secao>
  );
}

/** Faixa com o estado da escala e o próximo passo (publicar, corrigir, descartar a correção). */
function Estado({ grade, podeEditar, ocupado, acao, excluir }: {
  grade: Grade; podeEditar: boolean; ocupado: boolean; acao: Acao; excluir: () => Promise<boolean>;
}) {
  const st = grade.schedule.status;
  const navegar = useNavigate();
  const base = `/escalas/periodos/${grade.schedule.id}`;
  return (
    <section className={`card stack-tight estado-escala estado-escala--${st}`} aria-live="polite">
      <strong>
        {st === "rascunho" && "Rascunho: ainda não vale para a equipe."}
        {st === "publicada" && `Publicada · revisão ${grade.revision}. É a escala que vale.`}
        {st === "em_correcao" && `Em correção: a revisão ${grade.revision} continua valendo até você publicar a nova.`}
      </strong>
      <div className="acoes">
        {podeEditar && st !== "publicada" && (
          <Link className="botao primary pequeno" to={`${base}/publicar`}>{st === "rascunho" ? "Conferir e publicar" : "Conferir e publicar a correção"}</Link>
        )}
        {podeEditar && st === "publicada" && (
          <button className="pequeno" disabled={ocupado} onClick={() => void acao("reopen")}>Corrigir (nova revisão)</button>
        )}
        {podeEditar && st === "em_correcao" && (
          <button className="pequeno danger-text" disabled={ocupado} onClick={() => {
            if (window.confirm(`Descartar a correção e voltar à revisão ${grade.revision}?`)) void acao("discard");
          }}>Descartar correção</button>
        )}
        <Link className="botao pequeno" to={`${base}/mural`}>Mural para imprimir</Link>
        {st === "publicada" && <Link className="botao pequeno" to={`${base}/publicar`}>Revisões</Link>}
        {podeEditar && st === "rascunho" && (
          <button className="pequeno danger-text" disabled={ocupado} onClick={() => {
            const periodo = `${dataBR(grade.schedule.starts_on)} a ${dataBR(grade.schedule.ends_on)}`;
            if (!window.confirm(`Excluir o rascunho de ${periodo}? Todas as células marcadas nele serão apagadas e não dá para desfazer.`)) return;
            void excluir().then((ok) => { if (ok) navegar("/escalas/periodos"); });
          }}>Excluir rascunho</button>
        )}
      </div>
    </section>
  );
}

/** Geração automática pelo motor (OR-Tools): nunca afrouxa regra obrigatória; a grade continua editável depois. */
function Gerador({ grade, tentativa, ocupado, acao }: {
  grade: Grade; tentativa: Geracao | null; ocupado: boolean; acao: Acao;
}) {
  const [manter, setManter] = useState(true);
  const [tempo, setTempo] = useState(20);
  const g = tentativa ?? grade.generation;
  const preenchidas = grade.cells.length;
  return (
    <Secao marca="escalas" titulo="Gerar escala automaticamente" aberta={preenchidas === 0}
      resumo={g ? `${RESULTADO_MOTOR[g.status]} ${g.seconds < 1 ? "em menos de 1 s" : `em ${Math.round(g.seconds)} s`}` : "Monta a escala respeitando as regras"}>
      <p className="muted small">
        O motor monta a escala respeitando as regras obrigatórias (descanso, dias seguidos, 5x2/6x1, domingos, feriados e datas
        com saída antecipada). Depois tenta, nesta ordem: cobrir o mínimo de cada setor, cumprir os dias do regime, evitar horas
        além da carga, manter o mesmo turno nos dias seguidos e equilibrar os domingos. Faltas e histórico de comportamento nunca
        são usados.
      </p>
      {preenchidas > 0 && (
        <label className="check">
          <input type="checkbox" checked={manter} onChange={(e) => setManter(e.target.checked)} />
          Manter as {preenchidas} células já preenchidas e completar o resto
        </label>
      )}
      <label>
        Tempo máximo para o motor
        <select value={tempo} onChange={(e) => setTempo(Number(e.target.value))}>
          <option value={10}>10 segundos</option>
          <option value={20}>20 segundos</option>
          <option value={40}>40 segundos</option>
          <option value={60}>1 minuto</option>
        </select>
      </label>
      {g && <ResultadoMotor g={g} />}
      <div className="acoes">
        <button className="primary" disabled={ocupado} onClick={() => {
          if (preenchidas > 0 && !manter && !window.confirm("Refazer a escala inteira? As células preenchidas serão trocadas (dá para desfazer depois).")) return;
          void acao("generate", { keep_filled: preenchidas > 0 ? manter : true, time_limit_s: tempo });
        }}>{ocupado ? "Gerando…" : "Gerar escala"}</button>
        {grade.can_undo && <button disabled={ocupado} onClick={() => void acao("undo")}>Desfazer geração</button>}
      </div>
    </Secao>
  );
}

function ResultadoMotor({ g }: { g: Geracao }) {
  const bom = g.status === "otima" || g.status === "viavel";
  return (
    <div className={bom ? "notice" : "notice warn"} role="status">
      <strong>{RESULTADO_MOTOR[g.status]}.</strong> {g.message}
      {bom && g.uncovered_minutes !== null && (
        <> {g.uncovered_minutes === 0 ? "Cobertura mínima atendida em todas as faixas." : `Faltou gente para a cobertura mínima: ${duracao(g.uncovered_minutes)} somando todas as faixas (veja Cobertura por faixa).`}</>
      )}
    </div>
  );
}

function Resumo({ grade }: { grade: Grade }) {
  const r = grade.report;
  const alertas = r.issues.length - r.blocking;
  const exigido = r.coverage.reduce((s, c) => s + c.required_minutes, 0);
  const coberto = r.coverage.reduce((s, c) => s + c.covered_minutes, 0);
  return (
    <section className="card grade-resumo" aria-live="polite">
      <div className={r.blocking ? "grade-resumo__item ruim" : "grade-resumo__item bom"}>
        <strong>{r.blocking}</strong><span>{r.blocking === 1 ? "conflito que bloqueia" : "conflitos que bloqueiam"}</span>
      </div>
      <div className={alertas ? "grade-resumo__item atencao" : "grade-resumo__item bom"}>
        <strong>{alertas}</strong><span>{alertas === 1 ? "alerta" : "alertas"}</span>
      </div>
      <div className={exigido === 0 ? "grade-resumo__item" : coberto < exigido ? "grade-resumo__item atencao" : "grade-resumo__item bom"}>
        <strong>{exigido === 0 ? "—" : `${Math.floor((1000 * coberto) / exigido) / 10}%`}</strong>
        <span>{exigido === 0 ? "cobertura sem mínimo cadastrado" : "da cobertura mínima"}</span>
      </div>
    </section>
  );
}

function Paleta({ grade, pincel, mudarPincel }: { grade: Grade; pincel: Pincel; mudarPincel: (p: Pincel) => void }) {
  const igual = (p: Pincel) => JSON.stringify(p) === JSON.stringify(pincel);
  const opcoes: { p: Pincel; label: string; title: string }[] = [
    { p: { tipo: "escolher" }, label: "Ver e escolher", title: "Toque numa célula para ver os detalhes e escolher" },
    ...grade.shifts.filter((t) => t.is_active).map((t) => ({
      p: { tipo: "turno", shiftId: t.id } as Pincel, label: t.code,
      title: `${t.name}: ${hhmm(t.start_minute)} às ${hhmm(t.end_minute)}`,
    })),
    { p: { tipo: "folga" }, label: "Folga", title: "Marcar folga" },
    { p: { tipo: "compensa" }, label: "Folga do feriado", title: "Folga que a pessoa ganhou por trabalhar num feriado (sai do banco)" },
    { p: { tipo: "vazio" }, label: "Limpar", title: "Deixar sem definição" },
  ];
  return (
    <section className="card stack-tight">
      <span className="small muted">
        {pincel.tipo === "escolher" ? "Toque numa célula para ver o dia e escolher o turno."
          : "Cada toque numa célula aplica a opção escolhida. Volte para Ver e escolher para conferir um dia."}
      </span>
      <div className="chips" role="group" aria-label="Preencher com">
        {opcoes.map((o) => (
          <button key={o.label} type="button" className="chip" title={o.title} aria-label={o.title === o.label ? undefined : `${o.label}: ${o.title}`} aria-pressed={igual(o.p)} onClick={() => mudarPincel(o.p)}>{o.label}</button>
        ))}
      </div>
      <span className="small muted">
        {grade.shifts.filter((t) => t.is_active).map((t) => `${t.code} = ${hhmm(t.start_minute)}–${hhmm(t.end_minute)}`).join(" · ")}
        {" · FG = folga · FER = feriado sem trabalho · FF = folga do feriado trabalhado · · = sem definição"}
      </span>
    </section>
  );
}

function Tabela({ grade, setor, historico, aoTocar }: {
  grade: Grade; setor: string; historico: boolean; aoTocar: (emp: string, dia: string) => void;
}) {
  const cels = useMemo(
    () => new Map([...grade.cells, ...grade.history].map((c) => [chave(c.employee_id, c.day), c])),
    [grade.cells, grade.history],
  );
  const dias = historico ? [...grade.history_days.map((d) => ({ ...d, hist: true })), ...grade.days] : grade.days;
  const pendenciaFF = exigeAprovacao(grade);
  const marcas = useMemo(() => {
    const m = new Map<string, "obrigatoria" | "alerta">();
    for (const i of grade.report.issues) {
      if (!i.employee_id || !i.day) continue;
      const k = chave(i.employee_id, i.day);
      if (i.severity === "obrigatoria" || !m.has(k)) m.set(k, i.severity === "obrigatoria" ? "obrigatoria" : "alerta");
    }
    return m;
  }, [grade.report.issues]);
  const resumo = new Map(grade.report.summaries.map((s) => [s.employee_id, s]));
  const pessoas = grade.people.filter((p) => !setor || p.sector_id === setor || p.skill_sector_ids.includes(setor));
  const setores = grade.sectors.filter((s) => !setor || s.id === setor);
  const faltaPorDia = (sectorId: string, dia: string) =>
    grade.report.gaps.filter((g) => g.sector_id === sectorId && g.day === dia).reduce((s, g) => s + g.minutes, 0);
  const temCobertura = (sectorId: string) => grade.report.coverage.some((c) => c.sector_id === sectorId);
  const nomeSetor = (id: string | null) => grade.sectors.find((s) => s.id === id)?.name ?? "";

  return (
    <div className="grade-rolagem" role="region" aria-label="Grade da escala" tabIndex={0}>
      <table className="grade">
        <thead>
          <tr>
            <th className="grade__pessoa">Pessoa</th>
            {dias.map((d) => (
              <th key={d.day} className={colunaDia(d)}
                title={d.holiday ? `Feriado: ${d.holiday}` : d.latest_end_minute ? `Saída até ${hhmmFim(d.latest_end_minute)}` : DIA_LONGO[d.weekday]}>
                <span>{DIA_CURTO[d.weekday]}</span>
                <strong>{d.day.slice(8, 10)}</strong>
                {d.holiday && <span className="grade__marca">feriado</span>}
                {!d.holiday && d.latest_end_minute !== null && <span className="grade__marca">até {hhmmFim(d.latest_end_minute)}</span>}
              </th>
            ))}
            <th className="grade__saldo">Saldo</th>
          </tr>
        </thead>
        <tbody>
          {pessoas.map((p) => {
            const s = resumo.get(p.id);
            return (
              <tr key={p.id}>
                <th scope="row" className="grade__pessoa">
                  <span className="break">{p.full_name}</span>
                  <small>{nomeSetor(p.sector_id)}{p.regime ? ` · ${p.regime}` : ""}</small>
                </th>
                {dias.map((d) => {
                  const c = cels.get(chave(p.id, d.day));
                  const m = marcas.get(chave(p.id, d.day));
                  const outroSetor = c?.kind === "turno" && c.sector_id !== p.sector_id;
                  const af = p.leave?.[d.day];
                  return (
                    <td key={d.day} className={colunaDia(d)}>
                      <button type="button" className={`celula ${c ? `celula--${c.kind}` : af ? "celula--afastamento" : "celula--vazia"}${c?.kind === "folga" && !("hist" in d) && d.holiday ? " celula--fer" : ""}${c?.kind === "compensa" && !c.approved && pendenciaFF ? " celula--pendente" : ""}${m ? ` celula--${m}` : ""}`}
                        aria-label={`${p.full_name}, ${"hist" in d ? "histórico, " : ""}${DIA_LONGO[d.weekday]} ${diaMes(d.day)}: ${af && !c ? afastamento(af).nome.toLowerCase() : textoCelula(c, nomeSetor, !("hist" in d) && !!d.holiday)}${c?.locked ? ", de escala publicada" : ""}${c?.kind === "compensa" && !c.approved && pendenciaFF ? ", aguardando aprovação do gerente" : ""}${m === "obrigatoria" ? ", com conflito" : m ? ", com alerta" : ""}`}
                        onClick={() => aoTocar(p.id, d.day)}>
                        {c ? sigla(c, !("hist" in d) && !!d.holiday) : af ? afastamento(af).sigla : "·"}
                        {outroSetor && <small>{nomeSetor(c.sector_id).slice(0, 3)}</small>}
                      </button>
                    </td>
                  );
                })}
                <td className="grade__saldo">
                  {s && <><strong>{duracao(s.worked_minutes)}</strong><small>{s.worked_days} dias · {s.sundays_off} dom. folga</small>
                    {!!s.bank_days && <small className="banco">{s.bank_days} folga(s) de feriado a tirar</small>}</>}
                </td>
              </tr>
            );
          })}
          {setores.filter((s) => temCobertura(s.id)).map((s) => (
            <tr key={s.id} className="grade__cobertura">
              <th scope="row" className="grade__pessoa"><span>Falta em {s.name}</span><small>minutos sem o mínimo</small></th>
              {dias.map((d) => {
                if ("hist" in d) return <td key={d.day} className="grade__hist" />;
                const f = faltaPorDia(s.id, d.day);
                return <td key={d.day} className={f ? "falta" : "ok"}>{f ? duracao(f) : "ok"}</td>;
              })}
              <td />
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Fundo da coluna: feriado em vermelho bem claro (vale também no domingo), domingo em cinza. */
function colunaDia(d: { weekday: number; holiday?: string | null } | { hist: true; weekday: number }): string | undefined {
  if ("hist" in d) return "grade__hist";
  if (d.holiday) return "grade__feriado";
  return d.weekday === 6 ? "grade__dom" : undefined;
}

function sigla(c: Celula, feriado: boolean): string {
  if (c.kind === "compensa") return "FF";
  if (c.kind === "folga") return feriado ? "FER" : "FG";
  return c.shift_code ?? "?";
}

function textoCelula(c: Celula | undefined, nomeSetor: (id: string | null) => string, feriado = false): string {
  if (!c) return "sem definição";
  if (c.kind === "compensa") return "folga do feriado trabalhado";
  if (c.kind === "folga") return feriado ? "feriado, sem trabalho" : "folga";
  return `turno ${c.shift_code}, ${hhmm(c.start_minute ?? 0)} às ${hhmm(c.end_minute ?? 0)}, ${nomeSetor(c.sector_id)}`;
}

function Detalhe({ grade, emp, dia, editar, aoFechar, aoMudar, aoRevisar }: {
  grade: Grade; emp: string; dia: string; editar: boolean; aoFechar: () => void; aoMudar: (m: MudancaCelula) => void;
  aoRevisar?: (aprovar: boolean) => void;
}) {
  const pessoa = grade.people.find((p) => p.id === emp)!;
  const d = [...grade.history_days, ...grade.days].find((x) => x.day === dia)!;
  const c = [...grade.history, ...grade.cells].find((x) => x.employee_id === emp && x.day === dia);
  const doHistorico = dia < grade.schedule.starts_on;
  const podeMudar = editar && !c?.locked;
  const opcoesSetor = [pessoa.sector_id, ...pessoa.skill_sector_ids];
  const [setor, setSetor] = useState(c?.sector_id ?? pessoa.sector_id);
  const conflitos = grade.report.issues.filter((i) => i.employee_id === emp && i.day === dia);
  const nomeSetor = (id: string | null) => grade.sectors.find((s) => s.id === id)?.name ?? "";
  const painel = useRef<HTMLElement>(null);
  useEffect(() => { painel.current?.scrollIntoView({ block: "nearest", behavior: "smooth" }); }, [emp, dia]);
  return (
    <section ref={painel} className="card stack grade-detalhe" aria-label="Dia escolhido">
      <div className="row between">
        <strong className="grow break">{pessoa.full_name}</strong>
        <button className="pequeno" onClick={aoFechar}>Fechar</button>
      </div>
      <span>{DIA_LONGO[d.weekday]}, {dataBR(dia)}{d.holiday ? ` · feriado: ${d.holiday}` : ""}{d.latest_end_minute !== null ? ` · saída até ${hhmmFim(d.latest_end_minute)}` : ""}</span>
      {(c || !pessoa.leave?.[dia]) && <span className="muted">Agora: {textoCelula(c, nomeSetor, !!d.holiday)}</span>}
      {!!pessoa.holiday_bank?.length && (
        <span className="small">
          Banco de folgas de feriado: {pessoa.holiday_bank.length} a tirar (feriado de {pessoa.holiday_bank.map(diaMes).join(", ")}).
        </span>
      )}
      {pessoa.leave?.[dia] && (
        <span className="notice">
          {afastamento(pessoa.leave[dia]).nome}, lançado na ficha da pessoa: ela fica fora da escala neste dia e o ponto não cobra.
          {" "}<Link to={`/escalas/equipe/${emp}`}>Ver na ficha</Link>
        </span>
      )}
      {doHistorico && (
        <span className="small muted">
          {c?.locked
            ? "Dia de histórico que vem de uma escala publicada: para mudar, corrija aquela escala."
            : "Dia de histórico (antes do período): informe o que a pessoa fez, para o sistema contar dias seguidos, descanso e domingos."}
        </span>
      )}
      {c?.kind === "compensa" && exigeAprovacao(grade) && (
        <div className={c.approved ? "notice" : "notice warn"}>
          {c.approved ? "Folga do feriado aprovada pelo gerente." : "Folga do feriado aguardando aprovação do gerente."}
          {!c.approved && aoRevisar && (
            <div className="acoes">
              <button className="pequeno primary" onClick={() => aoRevisar(true)}>Aprovar</button>
              {editar && <button className="pequeno danger-text" onClick={() => aoRevisar(false)}>Recusar</button>}
            </div>
          )}
        </div>
      )}
      <ListaConflitos lista={conflitos} grade={grade} />
      {podeMudar && pessoa.leave?.[dia] && c && (
        <button className="pequeno danger-text fit" onClick={() => aoMudar({ employee_id: emp, day: dia, kind: "vazio" })}>Tirar da escala</button>
      )}
      {podeMudar && !pessoa.leave?.[dia] && (
        <>
          {opcoesSetor.length > 1 && (
            <label>
              Setor neste dia
              <select value={setor} onChange={(e) => setSetor(e.target.value)}>
                {opcoesSetor.map((id) => <option key={id} value={id}>{nomeSetor(id)}</option>)}
              </select>
            </label>
          )}
          <div className="acoes">
            {grade.shifts.filter((t) => t.is_active || doHistorico).map((t) => (
              <button key={t.id} className="pequeno" onClick={() => aoMudar({ employee_id: emp, day: dia, kind: "turno", shift_id: t.id, sector_id: setor })}>
                {t.code} · {hhmm(t.start_minute)}–{hhmm(t.end_minute)}
              </button>
            ))}
            <button className="pequeno" onClick={() => aoMudar({ employee_id: emp, day: dia, kind: "folga" })}>{d.holiday ? "Feriado (folga)" : "Folga"}</button>
            {!doHistorico && !d.holiday && (
              <button className="pequeno" onClick={() => aoMudar({ employee_id: emp, day: dia, kind: "compensa" })}>Folga do feriado</button>
            )}
            {c && <button className="pequeno danger-text" onClick={() => aoMudar({ employee_id: emp, day: dia, kind: "vazio" })}>Limpar</button>}
          </div>
        </>
      )}
    </section>
  );
}

function ListaConflitos({ lista, grade, comNome }: { lista: Conflito[]; grade: Grade; comNome?: boolean }) {
  if (lista.length === 0) return null;
  const nome = (id: string | null) => grade.people.find((p) => p.id === id)?.full_name;
  return (
    <ul className="plain stack-tight">
      {lista.map((i, n) => (
        <li key={n} className={i.severity === "obrigatoria" ? "notice danger" : "notice warn"}>
          {i.severity === "obrigatoria" ? "Bloqueia: " : "Atenção: "}
          {comNome && nome(i.employee_id) ? <strong>{nome(i.employee_id)}: </strong> : null}{i.message}
        </li>
      ))}
    </ul>
  );
}

function Relatorio({ grade }: { grade: Grade }) {
  const r = grade.report;
  const [mostrar, setMostrar] = useState("obrigatoria");
  const lista = r.issues.filter((i) => (mostrar === "obrigatoria" ? i.severity === "obrigatoria" : i.severity !== "obrigatoria"));
  const nomeSetor = (id: string) => grade.sectors.find((s) => s.id === id)?.name ?? "Setor";
  return (
    <>
      <Secao marca="sino" titulo="Conflitos e alertas" aberta={r.issues.length > 0}
        resumo={r.issues.length === 0 ? "Nenhum: a escala respeita as regras cadastradas" : `${r.blocking} bloqueiam · ${r.issues.length - r.blocking} alerta(s)`}>
        <FilterChips value={mostrar} onChange={setMostrar} options={[
          { value: "obrigatoria", label: `Bloqueiam (${r.blocking})` },
          { value: "alerta", label: `Alertas (${r.issues.length - r.blocking})` },
        ]} />
        {lista.length === 0 ? <p className="muted small">Nada aqui.</p> : <ListaConflitos lista={lista} grade={grade} comNome />}
      </Secao>
      {(r.issues.length > 0 || r.gaps.length > 0) && (
        <AssistenteIA titulo="Explicar com IA" botao="Explicar os conflitos"
          explicacao="A IA lê o relatório do validador e explica cada problema com uma sugestão de ajuste. Ela não muda a grade: faça o ajuste e confira de novo antes de publicar."
          pedir={() => api<RespostaIA>(`/assistant/schedules/${grade.schedule.id}/explain`, { method: "POST" })} />
      )}
      <Secao marca="usuarios" titulo="Cobertura por faixa" resumo={r.gaps.length === 0 ? (r.coverage.length ? "Mínimo atendido em todas as faixas" : "Sem cobertura mínima cadastrada") : `${r.gaps.length} faixa(s) abaixo do mínimo`}>
        {r.coverage.map((c) => (
          <div key={c.sector_id} className="line">
            {nomeSetor(c.sector_id)}: <strong>{c.percent === null ? "sem mínimo" : `${c.percent}%`}</strong>
            <span className="muted small"> · {duracao(c.covered_minutes)} de {duracao(c.required_minutes)} pessoa-hora exigidas</span>
          </div>
        ))}
        <ul className="plain stack-tight">
          {r.gaps.map((g, n) => (
            <li key={n} className="notice warn">
              {nomeSetor(g.sector_id)} • {diaMes(g.day)} • {hhmm(g.start_minute)} às {hhmmFim(g.end_minute)} • mínimo {g.required}, escalados {g.scheduled}
            </li>
          ))}
        </ul>
        <p className="muted small">Conta só quem está no setor, habilitado e fora do intervalo. Sem horário de intervalo no turno, ele é contado no meio do turno.</p>
      </Secao>
      {r.notes.map((n) => <p key={n} className="muted small">{n}</p>)}
      <p className="muted small">Controle interno de apoio: o sistema aponta conflitos com as regras cadastradas, mas não garante conformidade com a lei.</p>
    </>
  );
}
