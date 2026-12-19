/** Módulo Escalas e Ponto (etapa 6.1): tipos da API e ajudantes de horário. Durações em minutos inteiros. */
import type { User } from "./types";

export interface Problema { rule: string; severity: "obrigatoria" | "alerta" | string; message: string }
export interface Setor { id: string; store_id: string; name: string; is_active: boolean }
export interface Vinculo {
  id: string; starts_on: string; ends_on: string | null; regime: string;
  weekly_minutes: number; daily_break_minutes: number; note: string | null;
}
export interface Pessoa {
  id: string; store_id: string; full_name: string; job_title: string; sector_id: string; sector_name: string;
  skills: { id: string; name: string }[]; payroll_code: string | null; is_active: boolean;
  current_contract: Vinculo | null; contracts: Vinculo[]; warnings: Problema[]; user_id?: string | null;
  /** Combinado fixo: turno e dia da semana de folga (0 = segunda ... 6 = domingo). */
  fixed_shift_id?: string | null; fixed_shift_code?: string | null; fixed_day_off?: number | null; fixed_day_off_2?: number | null;
  /** Acesso ao app ligado à pessoa (funcionário sem e-mail entra com a matrícula). */
  access?: AcessoPessoa | null;
}
export interface AcessoPessoa { user_id: string; username: string | null; email: string | null; role: string; is_active: boolean }
export interface Turno {
  id: string; store_id: string; code: string; name: string; start_minute: number; end_minute: number;
  break_minutes: number; break_start_minute: number | null; is_active: boolean;
  worked_minutes: number; crosses_midnight: boolean; problems: Problema[];
}
export interface ConferenciaTurno { span_minutes: number; worked_minutes: number; crosses_midnight: boolean; problems: Problema[] }
/** Feriado do ano: gravado (id) ou gerado sozinho pela regra (automatic, sem id). */
export interface Feriado {
  id: string | null; store_id: string; day: string; name: string; scope: string;
  rule: string | null; is_active: boolean; automatic: boolean; by_law: boolean;
}
export interface SugestaoFeriado { rule: string; name: string; scope: string; day: string }
export interface Regra {
  id: string | null; key: string; label: string; kind: "minutes" | "count" | "bool" | string;
  value: number | boolean; default: number | boolean; origin: string; reference: string; severity: string;
  store_id: string | null; valid_from: string | null; valid_to: string | null;
  source: "padrao" | "organizacao" | "loja" | string; validated: boolean;
}

/** Ler as telas do módulo: administrador, gerente, auditor e DP. Alterar: administrador, gerente e DP. */
export const podeVerEscalas = (u: User) => ["admin", "manager", "auditor", "hr"].includes(u.role);
export const podeEditarEscalas = (u: User) => ["admin", "manager", "hr"].includes(u.role);
/** Aprovar folga de feriado trabalhado: o gerente da loja (ou o administrador). */
export const podeAprovarFolgaFeriado = (u: User) => ["admin", "manager"].includes(u.role);

/** Banco de feriados: horas ganhas trabalhando em feriado e horas tiradas de folga. */
export type LancamentoBanco = {
  day: string; kind: "feriado" | "folga"; holiday_name: string | null; minutes: number; published: boolean;
  approved: boolean | null;
};
export type PessoaBanco = {
  employee_id: string; full_name: string; balance_minutes: number; balance_days: number;
  planned_balance_minutes: number; planned_balance_days: number; pending_approval: number; entries: LancamentoBanco[];
};
export type BancoFeriados = { store_id: string; people: PessoaBanco[] };

/** 528 → "08:48" */
export function hhmm(min: number): string {
  const m = ((min % 1440) + 1440) % 1440;
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
}

/** Duração: 528 → "8h48"; 60 → "1h"; 45 → "45 min" */
export function duracao(min: number): string {
  const h = Math.floor(min / 60);
  const m = min % 60;
  if (h === 0) return `${m} min`;
  return m === 0 ? `${h}h` : `${h}h${String(m).padStart(2, "0")}`;
}

/** "06:00" → 360; texto inválido → null */
export function paraMinutos(texto: string): number | null {
  const m = /^(\d{1,2}):(\d{2})$/.exec(texto.trim());
  if (!m) return null;
  const h = Number(m[1]);
  const mi = Number(m[2]);
  return h < 24 && mi < 60 ? h * 60 + mi : null;
}

export const REGIME: Record<string, string> = { "5x2": "5x2 (5 dias de trabalho, 2 de folga)", "6x1": "6x1 (6 dias de trabalho, 1 de folga)" };
export const ABRANGENCIA: Record<string, string> = { nacional: "Nacional", estadual: "Estadual", municipal: "Municipal", outro: "Outro" };
export const ORIGEM: Record<string, string> = {
  clt: "CLT", lei: "Lei", cct: "Convenção coletiva", acordo: "Acordo coletivo", empresa: "Política da empresa",
};
export const FONTE: Record<string, string> = { padrao: "Padrão do sistema", organizacao: "Toda a empresa", loja: "Só esta loja" };

export function valorRegra(r: Pick<Regra, "kind" | "value">): string {
  if (r.kind === "bool") return r.value ? "Sim" : "Não";
  if (r.kind === "minutes") return duracao(Number(r.value));
  return String(r.value);
}

/** Data ISO (aaaa-mm-dd) para dd/mm/aaaa, sem passar por fuso. */
export function dataBR(iso: string | null): string {
  if (!iso) return "";
  const [a, m, d] = iso.split("-");
  return `${d}/${m}/${a}`;
}

/** Resumo do vínculo: o em vigor; se ainda não começou, quando começa. */
export function resumoVinculo(p: Pick<Pessoa, "current_contract" | "contracts">): string {
  const c = p.current_contract;
  if (c) return `${c.regime} · ${duracao(c.weekly_minutes)} por semana`;
  const futuro = p.contracts[0];
  if (futuro && futuro.ends_on === null) return `${futuro.regime} · ${duracao(futuro.weekly_minutes)} por semana · começa em ${dataBR(futuro.starts_on)}`;
  return "Sem vínculo em vigor";
}

const CHAVE_LOJA = "mp.escalas.loja";
export const lojaGuardada = () => localStorage.getItem(CHAVE_LOJA);
export const guardarLoja = (id: string) => localStorage.setItem(CHAVE_LOJA, id);

// ---------- etapa 6.2: cobertura, datas com horário máximo e grade ----------

export interface Faixa {
  id: string; store_id: string; sector_id: string; weekdays: number; on_date: string | null;
  start_minute: number; end_minute: number; min_people: number;
}
export interface LimiteData { id: string; store_id: string; day: string; latest_end_minute: number; reason: string }
export interface Escala {
  id: string; store_id: string; starts_on: string; ends_on: string; week_start: number; status: string; version: number;
  note: string | null;
}
export interface Celula {
  employee_id: string; day: string; kind: "turno" | "folga" | "compensa"; shift_code: string | null; sector_id: string | null;
  start_minute: number | null; end_minute: number | null; break_minutes: number | null; break_start_minute: number | null;
  locked?: boolean;
  approved?: boolean; // folga de feriado aprovada pelo gerente
}
export interface Conflito {
  rule: string; severity: string; message: string; employee_id: string | null; day: string | null; sector_id: string | null;
}
export interface Lacuna {
  sector_id: string; day: string; start_minute: number; end_minute: number; required: number; scheduled: number; minutes: number;
}
export interface Grade {
  schedule: Escala;
  days: { day: string; weekday: number; holiday: string | null; latest_end_minute: number | null }[];
  people: { id: string; full_name: string; job_title: string; sector_id: string; skill_sector_ids: string[]; regime: string | null; weekly_minutes: number | null; leave?: Record<string, string>; holiday_bank?: string[] }[];
  sectors: Setor[];
  shifts: Turno[];
  cells: Celula[];
  history_days: Grade["days"];
  history: Celula[];
  history_locked_days: string[];
  revision: number | null;
  generation: Geracao | null;
  can_undo: boolean;
  holiday_off_approval?: boolean; // a loja exige aprovação do gerente para a folga de feriado
  report: {
    issues: Conflito[]; gaps: Lacuna[];
    coverage: { sector_id: string; required_minutes: number; covered_minutes: number; percent: number | null }[];
    summaries: { employee_id: string; worked_days: number; off_days: number; empty_days: number; worked_minutes: number; sundays_worked: number; sundays_off: number; holiday_off_days?: number; bank_days?: number }[];
    notes: string[]; blocking: number;
  };
}
export interface MudancaCelula { employee_id: string; day: string; kind: "turno" | "folga" | "compensa" | "vazio"; shift_id?: string; sector_id?: string }

/** 0 = segunda ... 6 = domingo, como no servidor. */
export const DIA_CURTO = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"];
export const DIA_LONGO = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"];

/** Máscara de dias (bit 0 = segunda) em texto: 127 → "todos os dias"; 31 → "seg a sex". */
export function diasDaMascara(mask: number): string {
  if (mask === 127) return "todos os dias";
  if (mask === 31) return "seg a sex";
  if (mask === 96) return "sáb e dom";
  return DIA_CURTO.filter((_, i) => mask & (1 << i)).join(", ") || "nenhum dia";
}

/** Fim de faixa: 1440 é meia-noite do fim do dia. */
export const hhmmFim = (min: number) => (min === 1440 ? "24:00" : hhmm(min));

/** "dd/mm" de uma data ISO. */
export const diaMes = (iso: string) => `${iso.slice(8, 10)}/${iso.slice(5, 7)}`;

/** Chave de célula. */
export const chave = (empId: string, dia: string) => `${empId}|${dia}`;

// ---------- etapa 6.3: geração, publicação, mural e minha escala ----------

export interface Geracao {
  status: "otima" | "viavel" | "impossivel" | "sem_tempo" | "erro"; message: string; seconds: number;
  uncovered_minutes: number | null; keep_filled?: boolean; at?: string;
}
export interface Revisao {
  number: number; published_at: string; reason: string | null; alert_decision: string | null; alerts: number; uncovered_minutes: number;
}
export interface Revisoes { revisions: Revisao[]; changes: { employee_id: string; day: string; before: string; after: string }[] }
export interface Mural {
  store_name: string; starts_on: string; ends_on: string; draft: boolean; revision: number | null; published_at: string | null;
  days: Grade["days"];
  sectors: { id: string; name: string; people: { name: string; cells: Record<string, string> }[] }[];
  legend: { code: string; start_minute: number; end_minute: number; break_minutes: number }[];
}
export interface MinhaEscala {
  linked: boolean; full_name: string | null; store_name: string | null; today: string | null;
  days: { day: string; weekday: number; kind: "turno" | "folga" | "compensa"; shift_code: string | null; start_minute: number | null;
    end_minute: number | null; break_minutes: number | null; sector_name: string | null; revision: number }[];
}

export const ESTADO_ESCALA: Record<string, string> = {
  rascunho: "Rascunho", publicada: "Publicada", em_correcao: "Em correção",
};

/** Escala que ainda pode ser alterada na grade. */
export const escalaEditavel = (status: string) => status === "rascunho" || status === "em_correcao";

/** Resultado do motor em poucas palavras, para o título do aviso. */
export const RESULTADO_MOTOR: Record<Geracao["status"], string> = {
  otima: "Melhor escala encontrada",
  viavel: "Escala válida, sem garantia de ser a melhor",
  impossivel: "Impossível com estas regras",
  sem_tempo: "O tempo acabou",
  erro: "O motor recusou os dados",
};

/** Férias e afastamentos: a pessoa fica fora da escala e o ponto não cobra esses dias. */
export type TipoAfastamento = "ferias" | "ferias_adiantadas" | "atestado" | "licenca" | "outro";
export const AFASTAMENTO: Record<TipoAfastamento, { nome: string; sigla: string }> = {
  ferias: { nome: "Férias", sigla: "FÉR" },
  ferias_adiantadas: { nome: "Férias adiantadas", sigla: "FÉR" },
  atestado: { nome: "Atestado médico", sigla: "ATE" },
  licenca: { nome: "Licença", sigla: "LIC" },
  outro: { nome: "Outro afastamento", sigla: "AFA" },
};
export const afastamento = (tipo: string) => AFASTAMENTO[tipo as TipoAfastamento] ?? AFASTAMENTO.outro;
export interface Afastamento {
  id: string; employee_id: string; kind: TipoAfastamento; starts_on: string; ends_on: string; days: number;
  advance_days_deducted: number; note: string | null; cancelled_at: string | null; cancel_reason: string | null; created_at: string;
}
export interface Afastamentos {
  leaves: Afastamento[]; advance_days_taken: number; advance_days_deducted: number; advance_days_pending: number; warnings: string[];
}
