import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";

import simboloColorido from "../assets/brand/symbol_color.svg";
import simboloReverso from "../assets/brand/symbol_reverse.svg";
import { errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { AvisoVersao } from "./AvisoVersao";
import { SeloTela } from "./Suporte";

export function LogoSymbol({ size = 36, variant = "reversa" }: { size?: number; variant?: "reversa" | "escura" }) {
  // Regras da marca: sem distorcer (proporção original 510 × 470) e sem efeitos; versão reversa em fundo escuro.
  return (
    <img src={variant === "reversa" ? simboloReverso : simboloColorido} width={size}
      height={Math.round((size * 470) / 510)} alt="SysOrdem" className="logo-symbol" />
  );
}

export function Loading() {
  return (
    <div className="loading" role="status">
      <div className="loading__marca">
        <span className="loading__anel" aria-hidden />
        <LogoSymbol size={36} variant="escura" />
      </div>
      <p className="loading__titulo">Carregando…</p>
    </div>
  );
}

/** Ícones de traço simples, desenhados em 24 × 24. */
const ICONS = {
  inicio: "M3 11l9-8 9 8M5 10v10h5v-6h4v6h5V10",
  inventario: "M9 3h6v3H9zM7 5H5v16h14V5h-2M9 13l2 2 4-4",
  recebimento: "M3 8l9-5 9 5v8l-9 5-9-5zM3 8l9 5 9-5M12 13v8",
  consumo: "M5 8h12v5a6 6 0 01-12 0zM17 9h1a3 3 0 010 6h-2M8 2v3M11 2v3M14 2v3",
  perda: "M12 3l10 18H2zM12 10v5M12 18v.01",
  devolucao: "M9 14L4 9l5-5M4 9h11a5 5 0 010 10h-3",
  conta: "M12 12a4 4 0 100-8 4 4 0 000 8zM4 21c0-4 4-6 8-6s8 2 8 6",
  configuracao: "M4 7h9M17 7h3M13 5v4M4 17h3M11 17h9M7 15v4",
  sino: "M6 16V11a6 6 0 0112 0v5l2 2H4zM10 21h4",
  ok: "M20 6L9 17l-5-5",
  seta: "M9 6l6 6-6 6",
  ajuda: "M12 22a10 10 0 100-20 10 10 0 000 20zM9.5 9a2.5 2.5 0 015 .5c0 1.5-2.5 2-2.5 3.5M12 17v.01",
  sair: "M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10",
} as const;

export type IconName = keyof typeof ICONS;

export function Icon({ name, size = 24 }: { name: IconName; size?: number }) {
  return (
    <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="2"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden className="icon">
      <path d={ICONS[name]} />
    </svg>
  );
}

/**
 * Moldura de toda tela logada. `help` é uma frase curta, em linguagem do dia a dia, dizendo para que a tela serve:
 * quem usa o app não é da área de informática.
 */
export function Shell({ title, subtitle, back, help, icon, children }: {
  title: string; subtitle?: string; back?: string; help?: ReactNode; icon?: IconName; children: ReactNode;
}) {
  return (
    <>
      <header className="header">
        {back
          ? <Link to={back} className="header__back" aria-label="Voltar"><span aria-hidden>←</span> Voltar</Link>
          /* Abaixo de 180 px a marca usa só o símbolo (Manual da Marca) */
          : <LogoSymbol />}
        <div className="header__text">
          <h1 className="header__titulo">{title}</h1>
          {subtitle && <p className="header__sub">{subtitle}</p>}
        </div>
      </header>
      <main className="content">
        <AvisoVersao />
        {help && (
          <p className="dica">
            {icon && <span className="dica__icone"><Icon name={icon} size={22} /></span>}
            <span>{help}</span>
          </p>
        )}
        {children}
        <SeloTela />
      </main>
      <BottomNav />
    </>
  );
}

function BottomNav() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const emConta = pathname === "/conta";
  const emConfig = pathname === "/configuracao";
  const tabs: { to: string; icon: IconName; label: string; active: boolean }[] = [
    { to: "/", icon: "inicio", label: "Início", active: !emConta && !emConfig },
    ...(user?.role === "admin" ? [{ to: "/configuracao", icon: "configuracao" as const, label: "Configuração", active: emConfig }] : []),
    { to: "/conta", icon: "conta", label: "Minha conta", active: emConta },
  ];
  return (
    <nav className="bottom-nav" aria-label="Menu principal" style={{ gridTemplateColumns: `repeat(${tabs.length}, 1fr)` }}>
      {tabs.map((t) => (
        <Link key={t.to} to={t.to} className={t.active ? "active" : ""} aria-current={t.active ? "page" : undefined}>
          <Icon name={t.icon} size={26} />
          <span>{t.label}</span>
        </Link>
      ))}
    </nav>
  );
}

/** Filtro em botões grandes, no lugar de lista suspensa: tudo fica à vista e um toque basta. */
export function FilterChips({ value, onChange, options }: {
  value: string; onChange: (v: string) => void; options: { value: string; label: string }[];
}) {
  return (
    <div className="chips" role="group" aria-label="Mostrar">
      {options.map((o) => (
        <button key={o.value} type="button" className="chip" aria-pressed={o.value === value} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** Lista vazia com explicação: diz o que é a tela e o que fazer, em vez de só "nada aqui". */
export function EmptyState({ icon, title, text }: { icon: IconName; title: string; text?: string }) {
  return (
    <div className="vazio">
      <span className="vazio__icone"><Icon name={icon} size={32} /></span>
      <strong>{title}</strong>
      {text && <span className="muted">{text}</span>}
    </div>
  );
}

/** Filtro inicial vindo do endereço (?mostrar=...), para os atalhos da tela Início abrirem a lista certa. */
export function useFiltroInicial(padrao: string, permitidos: string[]): string {
  const [params] = useSearchParams();
  const pedido = params.get("mostrar");
  return pedido !== null && permitidos.includes(pedido) ? pedido : padrao;
}

export function useLoad<T>(load: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const stable = useCallback(load, deps);

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      setData(await stable());
      setError(null);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, [stable]);

  useEffect(() => {
    void reload();
  }, [reload]);

  return { data, error, loading, reload };
}

/** Mostra carregando/erro; com dados na tela, um erro de recarga aparece sem esconder o conteúdo. */
export function Loaded<T>({ state, children }: {
  state: { data: T | null; error: string | null; reload: () => void | Promise<void> };
  children: (data: T) => ReactNode;
}) {
  if (state.data === null && state.error) return <ErrorBox message={state.error} retry={state.reload} />;
  if (state.data === null) return <Loading />;
  return (
    <>
      {state.error && <ErrorBox message={state.error} retry={state.reload} />}
      {children(state.data)}
    </>
  );
}

export function ErrorBox({ message, retry }: { message: string; retry?: () => void | Promise<void> }) {
  return (
    <div className="notice danger" role="alert">
      {message}
      {retry && <button className="link" onClick={() => void retry()}>Tentar de novo</button>}
    </div>
  );
}

const TONES: Record<string, string> = {
  open: "ok", counted: "ok", closed: "neutral", resolved: "ok",
  in_review: "warn", recount_requested: "warn", needs_review: "danger", cancelled: "neutral",
  draft: "warn", finalized: "ok",
  pending_approval: "warn", needs_correction: "warn", approved: "ok", rejected: "danger",
  picked_up: "warn", completed: "ok",
};

export function Badge({ status, label }: { status: string; label: string }) {
  return <span className={`badge ${TONES[status] ?? "neutral"}`}>{label}</span>;
}
