/** Etapa 6.4: marcação de ponto, tela Hoje e ocorrências (controle interno). */
import { hhmm } from "./escalas";

export const AVISO_PONTO = "Controle interno. Não substitui o registro de ponto oficial.";

export type TipoMarcacao = "entrada" | "saida_intervalo" | "volta_intervalo" | "saida";

export const ROTULO_MARCACAO: Record<TipoMarcacao, string> = {
  entrada: "Entrada",
  saida_intervalo: "Saída para o intervalo",
  volta_intervalo: "Volta do intervalo",
  saida: "Saída",
};

export const ROTULO_LOCAL: Record<string, string> = {
  dentro: "na loja",
  fora: "fora do raio da loja",
  sem_localizacao: "sem localização",
  loja_sem_coordenadas: "loja sem coordenadas",
};

export interface Marcacao {
  id: string; kind: TipoMarcacao; at: string; journey_day: string; minute: number;
  location_status: string; distance_m: number | null;
}

export interface MeuDia {
  linked: boolean; full_name: string | null; store_name: string | null; store_has_location: boolean;
  clock_radius_m: number | null; today: string | null; now_minute: number | null; journey_day: string | null;
  expected: { shift_code: string | null; sector_name: string | null; start_minute: number; end_minute: number; break_minutes: number } | null;
  day_off: boolean; punches: Marcacao[]; allowed: TipoMarcacao[];
}

export interface Ocorrencia {
  id: string; employee_id: string; day: string; kind: string; label: string; minutes: number | null;
  corrected_kind: TipoMarcacao | null; corrected_minute: number | null; note: string | null;
  decided_at: string; superseded: boolean; supersedes_id: string | null;
}

export type Situacao = "aguardando" | "entrada_pendente" | "trabalhando" | "em_intervalo" | "saiu" | "falta" | "sem_turno";

export interface PessoaDia {
  employee_id: string; full_name: string; sector_id: string | null; sector_name: string | null; shift_code: string | null;
  start_minute: number | null; end_minute: number | null; status: Situacao; status_text: string;
  late_minutes: number; early_minutes: number; punches: Marcacao[]; occurrences: Ocorrencia[]; needs_decision: string[];
}

export interface Lacuna {
  sector_id: string; sector_name: string; start_minute: number; end_minute: number; required: number; present: number;
  when: "passado" | "agora" | "depois";
}

export interface Substituicao {
  id: string; day: string; sector_id: string; sector_name: string; start_minute: number; end_minute: number;
  substitute_id: string; substitute_name: string; absent_employee_id: string | null; kind: string; extra_minutes: number;
  note: string | null; created_at: string;
}

export interface DiaLoja {
  store_id: string; store_name: string; day: string; today: string; now_minute: number | null; published: boolean;
  schedule_id: string | null; revision: number | null; tolerance_minutes: number;
  people: PessoaDia[]; gaps: Lacuna[]; substitutions: Substituicao[];
}

export interface Candidato {
  employee_id: string; full_name: string; kind: "remanejar" | "chamar_de_folga"; ok: boolean; text: string;
  extra_minutes: number; from_sector_id: string | null; from_sector_name: string | null;
}
export interface Candidatos {
  day: string; sector_id: string; sector_name: string; start_minute: number; end_minute: number;
  candidates: Candidato[]; note: string;
}

export interface Pendencia { employee_id: string; full_name: string; day: string; reason: "sem_entrada" | "atraso" | "saida_antecipada"; text: string; minutes: number | null }
export interface Ocorrencias { pending: Pendencia[]; decisions: Ocorrencia[]; names: Record<string, string> }

export const SITUACAO: Record<Situacao, { label: string; tom: string }> = {
  aguardando: { label: "Aguardando", tom: "closed" },
  entrada_pendente: { label: "Entrada pendente", tom: "in_review" },
  trabalhando: { label: "Trabalhando", tom: "open" },
  em_intervalo: { label: "No intervalo", tom: "draft" },
  saiu: { label: "Saiu", tom: "closed" },
  falta: { label: "Falta", tom: "rejected" },
  sem_turno: { label: "Sem turno", tom: "closed" },
};

/** Decisões que fazem sentido para cada pendência (a pessoa escolhe; nada é automático). */
export const DECISOES: Record<Pendencia["reason"], { kind: string; label: string }[]> = {
  sem_entrada: [
    { kind: "falta_em_analise", label: "Falta em análise" },
    { kind: "falta_justificada", label: "Falta justificada" },
    { kind: "falta_injustificada", label: "Falta injustificada" },
    { kind: "correcao_ponto", label: "Correção de ponto (esqueceu de marcar)" },
    { kind: "sem_ocorrencia", label: "Sem ocorrência" },
  ],
  atraso: [
    { kind: "atraso", label: "Atraso" },
    { kind: "correcao_ponto", label: "Correção de ponto" },
    { kind: "sem_ocorrencia", label: "Sem ocorrência (combinado)" },
  ],
  saida_antecipada: [
    { kind: "saida_antecipada", label: "Saída antecipada" },
    { kind: "correcao_ponto", label: "Correção de ponto" },
    { kind: "sem_ocorrencia", label: "Sem ocorrência (combinado)" },
  ],
};

/** Horário de uma jornada: depois da meia-noite mostra "(dia seguinte)". */
export const horaJornada = (min: number) => (min >= 1440 ? `${hhmm(min)} (dia seguinte)` : hhmm(min));

/** "06:30" → 390; vazio ou inválido → null. */
export function minutoDe(texto: string): number | null {
  const m = /^(\d{1,2}):(\d{2})$/.exec(texto.trim());
  if (!m) return null;
  const h = Number(m[1]);
  const mm = Number(m[2]);
  return h < 24 && mm < 60 ? h * 60 + mm : null;
}

/** Data ISO de hoje no navegador (só para o filtro inicial; o servidor decide o que é "hoje"). */
export function hojeISO(d = new Date()): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function somaDias(iso: string, n: number): string {
  const [a, m, d] = iso.split("-").map(Number);
  return hojeISO(new Date(a, m - 1, d + n));
}

// ---------- etapa 6.5: espelho, fechamento do mês e indicadores

export interface Totais {
  planned_minutes: number; worked_minutes: number; extra_minutes: number; special_minutes: number;
  night_minutes: number; night_reduced_minutes: number; short_minutes: number; balance_minutes: number;
  days_worked: number; faltas_injustificadas: number; faltas_justificadas: number; faltas_em_analise: number;
  atrasos: number; pending: number;
}
export interface DiaEspelho {
  day: string; holiday: string | null; planned: string; planned_minutes: number; punches: string[];
  status: "ok" | "falta" | "pendente" | "incompleta" | "em_andamento" | "aguardando" | "futuro" | "folga" | "sem_escala";
  status_text: string; worked_minutes: number | null; diff_minutes: number | null; extra_minutes: number;
  special_minutes: number; special_reason: "feriado" | "folga" | null; night_minutes: number;
  night_reduced_minutes: number; short_minutes: number; decisions: string[]; alerts: string[];
}
export interface Espelho {
  store_id: string; store_name: string; employee_id: string; full_name: string; month: string; closed: boolean;
  tolerance_minutes: number; days: DiaEspelho[]; totals: Totais; notes: string[];
}
export interface Fechamento {
  id: string; month: string; version: number; state: "fechado" | "reaberto"; people: number; content_hash: string;
  closed_at: string; reopened_at: string | null; reopen_reason: string | null;
}
export interface Mes {
  store_id: string; store_name: string; month: string; ended: boolean; can_close: boolean; blockers: string[];
  warnings: string[]; people: { employee_id: string; full_name: string; totals: Totais }[]; totals: Totais;
  closing: Fechamento | null; history: Fechamento[];
}
export interface Indicador { value: number | null; numerator: number; denominator: number; formula: string }
export interface Indicadores {
  store_id: string; store_name: string; start: string; end: string; closed_days: number;
  coverage_planned: Indicador; coverage_actual: Indicador; punctuality: Indicador; uncovered_minutes: number;
  pending: number; substitutions: number; totals: Totais;
  sectors: { sector_id: string; sector_name: string; coverage_planned: Indicador; coverage_actual: Indicador; uncovered_minutes: number }[];
  notes: string[];
}

/** Minutos em horas "H:MM" (com sinal quando negativo), como a contabilidade lança. */
export function horas(min: number): string {
  const h = Math.floor(Math.abs(min) / 60);
  const m = Math.abs(min) % 60;
  return `${min < 0 ? "-" : ""}${h}:${String(m).padStart(2, "0")}`;
}

/** Mês "AAAA-MM" de uma data ISO, e o mês anterior. */
export const mesDe = (iso: string) => iso.slice(0, 7);
export function mesAnterior(mes: string): string {
  const [a, m] = mes.split("-").map(Number);
  return m === 1 ? `${a - 1}-12` : `${a}-${String(m - 1).padStart(2, "0")}`;
}
export function nomeMes(mes: string): string {
  const [a, m] = mes.split("-").map(Number);
  const nome = new Date(a, m - 1, 1).toLocaleDateString("pt-BR", { month: "long" });
  return `${nome} de ${a}`;
}
export const valorIndicador = (i: Indicador) => (i.value === null ? "Sem dados" : `${i.value.toLocaleString("pt-BR")}%`);

export const SITUACAO_ESPELHO: Record<DiaEspelho["status"], { label: string; tom: string }> = {
  ok: { label: "Apurado", tom: "approved" },
  falta: { label: "Falta", tom: "rejected" },
  pendente: { label: "Para decidir", tom: "in_review" },
  incompleta: { label: "Incompleta", tom: "in_review" },
  em_andamento: { label: "Em andamento", tom: "open" },
  aguardando: { label: "Aguardando", tom: "closed" },
  futuro: { label: "A seguir", tom: "closed" },
  folga: { label: "Folga", tom: "closed" },
  sem_escala: { label: "Sem escala", tom: "closed" },
};

/** Etapa 6.4d: pedido de ajuste feito pela própria pessoa; o gestor ou o DP decide. */
export type SituacaoAjuste = "pendente" | "aprovado" | "recusado" | "cancelado";
export interface Ajuste {
  id: string;
  employee_id: string;
  full_name: string;
  store_id: string;
  day: string;
  kind: "corrigir_marcacao" | "justificar_falta";
  label: string;
  punch_kind: TipoMarcacao | null;
  minute: number | null;
  reason: string;
  status: SituacaoAjuste;
  created_at: string;
  decided_at: string | null;
  decision_note: string | null;
  can_decide: boolean;
  can_cancel: boolean;
}

export const SITUACAO_AJUSTE: Record<SituacaoAjuste, { label: string; tom: string }> = {
  pendente: { label: "Esperando decisão", tom: "in_review" },
  aprovado: { label: "Aprovado", tom: "approved" },
  recusado: { label: "Recusado", tom: "rejected" },
  cancelado: { label: "Cancelado", tom: "cancelled" },
};

/** Horário pedido: "06:30"; com "dia seguinte" marcado soma 24 h (saída depois da meia-noite). */
export function minutoPedido(texto: string, diaSeguinte: boolean): number | null {
  const m = minutoDe(texto);
  return m === null ? null : m + (diaSeguinte ? 1440 : 0);
}
