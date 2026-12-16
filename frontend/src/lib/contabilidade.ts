/** Módulo Contabilidade (etapa 7.1): tipos e textos das telas CTB-01 a CTB-04. */

import { api } from "./api";
import type { User } from "./types";

export interface Quem { id: string; name: string }
export interface Caminho {
  texto: string; destino: "ponto_fechamento" | "ponto_ocorrencias" | "entrega" | "config_contabilidade" | "equipe";
}
export interface Bloqueio { message: string; link: Caminho | null }

export interface Arquivo {
  id: string; kind: string; kind_label: string; version: number; filename: string; content_hash: string;
  size_bytes: number; source_label: string; generated_by: Quem; generated_at: string; current: boolean;
  downloads: { user: Quem; at: string }[];
}

export interface Mensagem { id: string; author: Quem; author_role: string; text: string; at: string }
export interface Pendencia {
  id: string; delivery_id: string; title: string; state: "aberta" | "resolvida"; opened_by: Quem; opened_at: string;
  resolved_by: Quem | null; resolved_at: string | null; messages: Mensagem[];
}

export type EstadoEntrega = "em_preparacao" | "em_conferencia" | "pronta" | "baixada" | "confirmada";

export interface ResumoEntrega {
  id: string; area: string; month: string; store_id: string; store_name: string; state: EstadoEntrega;
  due_date: string | null; days_left: number | null; open_issues: number; blockers: number; latest_file: Arquivo | null;
}

export interface Acoes { generate: boolean; ready: boolean; downloaded: boolean; confirm: boolean; reopen: boolean; open_issue: boolean }

export interface Entrega extends ResumoEntrega {
  period_state: string; blockers_list: Bloqueio[]; warnings: Bloqueio[]; files: Arquivo[]; issues: Pendencia[];
  events: { from_state: string; to_state: string; note: string | null; actor: Quem; at: string }[]; actions: Acoes;
}

export interface Competencia {
  id: string; month: string; state: string; situation: string; closed_at: string | null; reopened_at: string | null;
  reopen_reason: string | null; deliveries: ResumoEntrega[]; can_close: boolean; close_blockers: string[];
}

export interface CompetenciaBreve { month: string; state: string; situation: string }

export interface Painel {
  month: string; today: string; period: CompetenciaBreve | null; can_open: boolean;
  cards: { area: string; label: string; available: boolean; due_date: string | null; days_left: number | null;
    counts: Record<string, number>; missing: string[] }[];
  issues: { id: string; delivery_id: string; store_name: string; title: string; opened_at: string }[];
  blockers: { delivery_id: string; store_name: string; message: string; link: Caminho | null }[];
  history: { delivery_id: string; store_name: string; month: string; file: Arquivo }[];
  periods: CompetenciaBreve[];
}

export interface Codigos {
  destination: string;
  companies: { store_id: string; store_name: string; cnpj: string | null; code: string | null }[];
  employees: { employee_id: string; full_name: string; store_name: string; payroll_code: string | null; code: string | null }[];
  events: { key: string; label: string; code: string | null; unit: string | null }[];
  settings: { area: string; due_day: number | null; due_next_month: boolean }[];
  accountants: { id: string; full_name: string; email: string; is_active: boolean; store_name: string | null }[];
}

export const AVISO_CONTABILIDADE =
  "Entrega só quantidades (horas, dias, ocorrências). Salários, percentuais e descontos são calculados pela contabilidade.";

export const ESTADO_ENTREGA: Record<EstadoEntrega, string> = {
  em_preparacao: "Em preparação",
  em_conferencia: "Em conferência",
  pronta: "Pronta para a contabilidade",
  baixada: "Baixada pela contabilidade",
  confirmada: "Confirmada pela contabilidade",
};

/** Cor do selo (classes do Badge). */
export const TOM_ENTREGA: Record<EstadoEntrega, string> = {
  em_preparacao: "draft",
  em_conferencia: "in_review",
  pronta: "open",
  baixada: "open",
  confirmada: "approved",
};

export const SITUACAO_COMPETENCIA: Record<string, string> = {
  aberta: "Aberta",
  reaberta: "Reaberta",
  em_conferencia: "Em andamento",
  entregue: "Tudo confirmado",
  fechada: "Fechada",
};

export const UNIDADES: Record<string, string> = {
  horas_hhmm: "Horas (HH:MM)",
  horas_decimal: "Horas (decimal)",
  dias: "Dias",
};

export const PAPEL_MENSAGEM: Record<string, string> = {
  accountant: "Contabilidade", admin: "Empresa", manager: "Empresa", auditor: "Empresa", hr: "Empresa",
};

export const ehContador = (u: User) => u.role === "accountant";
export const podeVerContabilidade = (u: User) => ["admin", "manager", "auditor", "hr"].includes(u.role);
/** Abrir a competência e preparar a entrega: administrador, gerente e DP. */
export const podePrepararEntrega = (u: User) => ["admin", "manager", "hr"].includes(u.role);

/** "2026-02" → "2026-02-28". */
export function ultimoDiaDoMes(mes: string): string {
  const [a, m] = mes.split("-").map(Number);
  return `${mes}-${String(new Date(a, m, 0).getDate()).padStart(2, "0")}`;
}

/** Arquivo no layout do Domínio: o que falta (o layout oficial entra na etapa 7.2). */
export interface ItemDominio { label: string; ok: boolean; message: string; link: Caminho | null }
export interface ConferenciaDominio { layout_installed: boolean; can_generate: boolean; items: ItemDominio[] }

/** Só mostra o "Ir para…" a quem consegue abrir a tela de destino. */
export function podeIrPara(u: User, c: Caminho): boolean {
  if (u.role === "accountant") return false;
  if (c.destino === "config_contabilidade") return u.role === "admin";
  if (c.destino === "ponto_fechamento" || c.destino === "ponto_ocorrencias" || c.destino === "equipe") {
    return ["admin", "manager", "auditor", "hr"].includes(u.role);
  }
  return true;
}

/** Etapa 7.3: indicadores da folha (só quantidades). */
export interface TotaisFolha {
  people: number; planned_minutes: number; worked_minutes: number; extra_minutes: number; special_minutes: number;
  night_minutes: number; night_reduced_minutes: number; balance_minutes: number; faltas_injustificadas: number;
  faltas_justificadas: number; faltas_em_analise: number; atrasos: number; pending_days: number; people_pending: number;
}
export interface MesFolha { month: string; state: "fechado" | "aberto" | "nao_iniciado"; version: number | null; totals: TotaisFolha | null }
export interface LojaFolha { store_id: string; store_name: string; current: MesFolha; trend: MesFolha[]; adjustments_pending: number }
export interface IndicadoresFolha { month: string; stores: LojaFolha[]; total: MesFolha; notes: string[] }

/** Medidas que dá para acompanhar na tendência (minutos viram horas; o resto é contagem). */
export const MEDIDAS_TENDENCIA = [
  { id: "extra_minutes", label: "Além do previsto", horas: true },
  { id: "special_minutes", label: "Em folga ou feriado", horas: true },
  { id: "night_minutes", label: "Noturno", horas: true },
  { id: "faltas", label: "Faltas", horas: false },
  { id: "atrasos", label: "Atrasos", horas: false },
] as const;
export type MedidaTendencia = (typeof MEDIDAS_TENDENCIA)[number]["id"];

export function valorMedida(t: TotaisFolha, m: MedidaTendencia): number {
  if (m === "faltas") return t.faltas_injustificadas + t.faltas_justificadas + t.faltas_em_analise;
  return t[m];
}

/** Soma os meses de várias lojas (só onde todas têm número; senão o mês fica sem número). */
export function somaLojas(lojas: LojaFolha[]): MesFolha[] {
  if (lojas.length === 0) return [];
  return lojas[0].trend.map((_, i) => {
    const meses = lojas.map((l) => l.trend[i]);
    const base = meses[0];
    if (meses.some((m) => m.totals === null)) {
      return { month: base.month, state: meses.every((m) => m.state === "nao_iniciado") ? "nao_iniciado" : "aberto", version: null, totals: null };
    }
    const totals = { ...meses[0].totals! };
    for (const m of meses.slice(1)) {
      for (const k of Object.keys(totals) as (keyof TotaisFolha)[]) totals[k] += m.totals![k];
    }
    return { month: base.month, state: meses.every((m) => m.state === "fechado") ? "fechado" : "aberto", version: null, totals };
  });
}

/** Para onde leva cada "Ir para…" vindo do servidor. */
export function rotaDoCaminho(c: Caminho, mes: string, entregaId?: string): string {
  switch (c.destino) {
    case "ponto_fechamento": return `/escalas/fechamento?mes=${mes}`;
    case "ponto_ocorrencias": return `/escalas/ocorrencias?inicio=${mes}-01&fim=${ultimoDiaDoMes(mes)}`;
    case "config_contabilidade": return "/contabilidade/codigos";
    case "equipe": return "/escalas/equipe";
    case "entrega": return entregaId ? `/contabilidade/entregas/${entregaId}` : "/contabilidade";
  }
}

/** "vence hoje", "faltam 3 dias", "venceu há 2 dias" ou "prazo não definido". */
export function textoPrazo(diasRestantes: number | null): string {
  if (diasRestantes === null) return "prazo não definido";
  if (diasRestantes === 0) return "vence hoje";
  if (diasRestantes === 1) return "vence amanhã";
  if (diasRestantes > 1) return `faltam ${diasRestantes} dias`;
  return diasRestantes === -1 ? "venceu ontem" : `venceu há ${-diasRestantes} dias`;
}

export function tamanho(bytes: number): string {
  return bytes < 1024 ? `${bytes} bytes` : `${(bytes / 1024).toFixed(1).replace(".", ",")} KB`;
}

export const quando = (iso: string) => new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
export const dataCurta = (dia: string) => dia.split("-").reverse().join("/");

/** Baixa a versão pedida (o servidor registra quem baixou). */
export async function baixarArquivo(a: Arquivo): Promise<void> {
  const texto = await api<string>(`/accounting/files/${a.id}/download`, { texto: true });
  const url = URL.createObjectURL(new Blob([comBom(texto)], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = a.filename;
  link.click();
  URL.revokeObjectURL(url);
}

/** O navegador tira a marca UTF-8 (BOM) ao ler a resposta; sem ela o Excel mostra os acentos errados. */
export function comBom(texto: string): string {
  return texto.startsWith("\uFEFF") ? texto : "\uFEFF" + texto;
}
