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
  current_contract: Vinculo | null; contracts: Vinculo[]; warnings: Problema[];
}
export interface Turno {
  id: string; store_id: string; code: string; name: string; start_minute: number; end_minute: number;
  break_minutes: number; break_start_minute: number | null; is_active: boolean;
  worked_minutes: number; crosses_midnight: boolean; problems: Problema[];
}
export interface ConferenciaTurno { span_minutes: number; worked_minutes: number; crosses_midnight: boolean; problems: Problema[] }
export interface Feriado { id: string; store_id: string; day: string; name: string; scope: string }
export interface Regra {
  id: string | null; key: string; label: string; kind: "minutes" | "count" | "bool" | string;
  value: number | boolean; default: number | boolean; origin: string; reference: string; severity: string;
  store_id: string | null; valid_from: string | null; valid_to: string | null;
  source: "padrao" | "organizacao" | "loja" | string; validated: boolean;
}

/** Ler as telas do módulo: administrador, gerente e auditor. Alterar: administrador e gerente. */
export const podeVerEscalas = (u: User) => u.role !== "operator";
export const podeEditarEscalas = (u: User) => u.role === "admin" || u.role === "manager";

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
export const FONTE: Record<string, string> = { padrao: "Padrão da CLT", organizacao: "Toda a empresa", loja: "Só esta loja" };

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
