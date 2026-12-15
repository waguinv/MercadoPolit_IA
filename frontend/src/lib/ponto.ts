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
