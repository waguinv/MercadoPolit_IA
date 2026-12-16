/** Assistente de IA e automação com o n8n (etapa 6.4b). A IA só explica: quem decide e publica é o gestor. */

export interface LinkIA {
  texto: string;
  destino: string;
}

export interface SituacaoIA {
  available: boolean;
  reason: string | null;
  link: LinkIA | null;
  installed: boolean;
  enabled: boolean;
  monthly_limit_usd: string;
  spent_month_usd: string;
  model: string;
  can_configure: boolean;
  /** Só para o admin: "tela" (colada aqui, cifrada no banco), "servidor" (arquivo de segredos) ou null. */
  key_source?: "tela" | "servidor" | null;
  key_hint?: string | null;
  key_set_at?: string | null;
}

/** Limpa a chave colada (espaços e quebras de linha) e diz se ela tem cara de chave da Anthropic. */
export function chaveColada(texto: string): { chave: string; ok: boolean } {
  const chave = texto.replace(/\s+/g, "");
  return { chave, ok: chave.startsWith("sk-ant-") && chave.length >= 20 };
}

export interface RespostaIA {
  text: string;
  notice: string;
  used_ai: boolean;
  cut: boolean;
  cost_usd: string | null;
}

export interface Automacao {
  key: string;
  title: string;
  description: string;
  enabled: boolean;
  feed: string;
}

export interface ChaveServico {
  id: string;
  name: string;
  prefix: string;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
}

export interface Automacoes {
  automations: Automacao[];
  keys: ChaveServico[];
  header: string;
}

export const NOMES_MODELO: Record<string, string> = {
  "claude-opus-5-5": "Claude Opus 5.5",
  "claude-sonnet-5-5": "Claude Sonnet 5.5",
  "claude-haiku-5-5": "Claude Haiku 5.5",
};

/** "0.0440" → "US$ 0,04"; abaixo de 1 centavo mostra "menos de US$ 0,01". */
export function dolar(valor: string | number | null | undefined): string {
  const n = Number(valor ?? 0);
  if (!Number.isFinite(n) || n === 0) return "US$ 0,00";
  if (n > 0 && n < 0.01) return "menos de US$ 0,01";
  return `US$ ${n.toFixed(2).replace(".", ",")}`;
}

/** Texto do limite digitado ("5,50" ou "5.5") → "5.50"; null se inválido ou fora de 0 a 1000. */
export function limiteDigitado(texto: string): string | null {
  const t = texto.trim().replace(",", ".");
  if (!/^\d{1,4}(\.\d{1,2})?$/.test(t)) return null;
  const n = Number(t);
  return n <= 1000 ? n.toFixed(2) : null;
}

/** Quanto do limite do mês já foi usado, de 0 a 100. */
export function usoDoLimite(s: Pick<SituacaoIA, "monthly_limit_usd" | "spent_month_usd">): number {
  const lim = Number(s.monthly_limit_usd);
  if (!lim) return 0;
  return Math.min(100, Math.round((Number(s.spent_month_usd) / lim) * 100));
}
