import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { Link, useLocation, useSearchParams } from "react-router-dom";

import simboloColorido from "../assets/brand/symbol_color.svg";
import simboloReverso from "../assets/brand/symbol_reverse.svg";
import { errorMessage } from "../lib/api";
import { useAuth } from "../lib/auth";
import { ROLE } from "../lib/format";
import { itemAtivo, menuDoUsuario, useLigadoEquipe } from "../lib/menu";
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
  ia: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z",
  ok: "M20 6L9 17l-5-5",
  seta: "M9 6l6 6-6 6",
  ajuda: "M12 22a10 10 0 100-20 10 10 0 000 20zM9.5 9a2.5 2.5 0 015 .5c0 1.5-2.5 2-2.5 3.5M12 17v.01",
  sair: "M15 4h4v16h-4M10 8l-4 4 4 4M6 12h10",
  voltar: "M15 6l-6 6 6 6",
  conexao: "M10 14a5 5 0 007 0l3-3a5 5 0 00-7-7l-1 1M14 10a5 5 0 00-7 0l-3 3a5 5 0 007 7l1-1",
  catalogo: "M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01",
  loja: "M4 9l2-5h12l2 5M4 9h16v3a2.7 2.7 0 01-5.3 0 2.7 2.7 0 01-5.4 0A2.7 2.7 0 014 12zM5 14v7h14v-7M10 21v-4h4v4",
  usuarios: "M9 11a4 4 0 100-8 4 4 0 000 8zM2 21c0-4 3-6 7-6s7 2 7 6M16 3.5a4 4 0 010 7.5M18 15c2.5.5 4 2.5 4 6",
  escalas: "M4 5h16v16H4zM4 10h16M9 3v4M15 3v4M8 14h2M14 14h2M8 17h2",
  relogio: "M12 22a10 10 0 100-20 10 10 0 000 20zM12 6v6l4 2",
  bandeira: "M5 21V4M5 4h12l-2.5 4L17 12H5",
  cobertura: "M3 12h4l3-7 4 14 3-7h4",
  cadeado: "M5 11h14v10H5zM8 11V7a4 4 0 018 0v4M12 15v2",
  contabilidade: "M6 2h9l5 5v15H6zM14 2v6h6M9 13h8M9 17h8M9 9h2",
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
 * Moldura de toda tela logada (padrão visual SysOrdem): barra branca compacta com Voltar, ícone e título; a dica,
 * quando há, vira uma linha curta no começo da tela. No celular o menu fica embaixo; no computador, na lateral.
 * `acoes`: botões da barra (ex.: "+ Nova"), à direita do título.
 */
export function Shell({ title, subtitle, back, help, icon, acoes, children }: {
  title: string; subtitle?: string; back?: string; help?: ReactNode; icon?: IconName; acoes?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="app">
      <MenuLateral />
      <div className="app__principal">
        <header className="barra">
          <div className="barra__interna">
            {back
              ? <Link to={back} className="barra__voltar" aria-label="Voltar"><Icon name="voltar" size={22} /></Link>
              : <span className="barra__marca"><LogoSymbol size={30} variant="escura" /></span>}
            {icon && <span className={`barra__icone tom--${icon}`}><Icon name={icon} size={20} /></span>}
            <div className="grow barra__textos">
              <h1>{title}</h1>
              {subtitle && <p className="barra__sub">{subtitle}</p>}
            </div>
            {acoes && <div className="barra__acoes">{acoes}</div>}
          </div>
        </header>
        <main className="content">
          <AvisoVersao />
          {help && (
            <p className="dica"><Icon name="ajuda" size={18} /><span>{help}</span></p>
          )}
          {children}
          <SeloTela />
        </main>
      </div>
      <BottomNav />
    </div>
  );
}

/** Menu do computador: os mesmos módulos da tela Início, agrupados, sempre à vista. Some no celular. */
function MenuLateral() {
  const { user, logout } = useAuth();
  const { pathname } = useLocation();
  const ligado = useLigadoEquipe(user?.id ?? "");
  if (!user) return null;
  const grupos = menuDoUsuario(user, ligado);
  const ativo = itemAtivo(grupos.flatMap((g) => g.itens), pathname);
  return (
    <aside className="lateral" aria-label="Menu">
      <Link to="/" className="lateral__marca">
        <LogoSymbol size={32} />
        <span>MercadoPilot</span>
      </Link>
      <nav className="lateral__nav">
        {grupos.map((g) => (
          <div key={g.titulo || "inicio"} className="lateral__grupo">
            {g.titulo && <p className="lateral__titulo">{g.titulo}</p>}
            {g.itens.map((i) => (
              <Link key={i.to} to={i.to} className="lateral__item" aria-current={ativo === i.to ? "page" : undefined}>
                <Icon name={i.icon} size={20} />
                <span>{i.titulo}</span>
              </Link>
            ))}
          </div>
        ))}
      </nav>
      <div className="lateral__rodape">
        <Avatar nome={user.full_name} />
        <div className="grow lateral__pessoa">
          <strong>{user.full_name}</strong>
          <span>{ROLE[user.role]}</span>
        </div>
        <button type="button" className="lateral__sair" onClick={logout} aria-label="Sair" title="Sair">
          <Icon name="sair" size={20} />
        </button>
      </div>
    </aside>
  );
}

/** Situação de um passo de configuração: "opcional" não conta no progresso. */
export type EstadoPasso = "pronto" | "falta" | "opcional";

interface Passo { id: string; titulo: string; estado: EstadoPasso }
const PassosContext = createContext<((p: Passo) => void) | null>(null);

/**
 * Lista de passos com progresso: cada `Secao` com `id` e `estado` se registra, e o quadro do topo mostra
 * "N de M prontos" e o botão Continuar, que abre o próximo passo que falta.
 */
export function Passos({ children }: { children: ReactNode }) {
  const [passos, setPassos] = useState<Passo[]>([]);
  const registrar = useCallback((p: Passo) => {
    setPassos((atual) => {
      const i = atual.findIndex((x) => x.id === p.id);
      if (i >= 0 && atual[i]!.estado === p.estado && atual[i]!.titulo === p.titulo) return atual;
      return i >= 0 ? atual.map((x, j) => (j === i ? p : x)) : [...atual, p];
    });
  }, []);
  return (
    <PassosContext.Provider value={registrar}>
      <ResumoPassos passos={passos} />
      {children}
    </PassosContext.Provider>
  );
}

function ResumoPassos({ passos }: { passos: Passo[] }) {
  const contam = passos.filter((p) => p.estado !== "opcional");
  if (contam.length === 0) return null;
  const prontos = contam.filter((p) => p.estado === "pronto").length;
  const proximo = contam.find((p) => p.estado === "falta");
  const pct = Math.round((prontos / contam.length) * 100);
  return (
    <section className="card progresso" aria-label="Progresso">
      <div className="progresso__topo">
        <strong>{prontos} de {contam.length} passos prontos</strong>
        <span className="progresso__pct">{pct}%</span>
      </div>
      <div className="progresso__trilho" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
        <span style={{ width: `${pct}%` }} />
      </div>
      {proximo ? (
        <div className="progresso__proximo">
          <span className="muted">Próximo: <strong>{proximo.titulo}</strong></span>
          <button type="button" className="primary" onClick={() => abrirSecao(proximo.id)}>Continuar</button>
        </div>
      ) : (
        <p className="progresso__ok"><Icon name="ok" size={18} /> Tudo pronto para usar.</p>
      )}
    </section>
  );
}

/** Abre a seção e rola até ela (o Continuar do progresso e os links "Ir para…"). */
export function abrirSecao(id: string) {
  const el = document.getElementById(id);
  if (el instanceof HTMLDetailsElement) el.open = true;
  el?.scrollIntoView({ behavior: "smooth", block: "start" });
}

const ROTULO_ESTADO: Record<EstadoPasso, { texto: string; tom: string }> = {
  pronto: { texto: "Pronto", tom: "ok" },
  falta: { texto: "Falta", tom: "warn" },
  opcional: { texto: "Opcional", tom: "neutral" },
};

/** Seção que abre e fecha: a tela mostra primeiro um resumo de cada assunto, e a pessoa abre só o que precisa. */
/** Dentro deste contexto, a Secao fica sempre aberta, sem abrir e fechar (telas divididas em partes por abas). */
export const SecaoPlanaContext = createContext(false);

export function Secao({ marca, titulo, resumo, aberta, id, estado, children }: {
  marca: IconName | number; titulo: string; resumo?: ReactNode; aberta?: boolean;
  /** Com `id` e `estado`, a seção entra no progresso de `Passos` e mostra o selo Pronto/Falta/Opcional. */
  id?: string; estado?: EstadoPasso; children: ReactNode;
}) {
  const registrar = useContext(PassosContext);
  useEffect(() => {
    if (registrar && id && estado) registrar({ id, titulo, estado });
  }, [registrar, id, titulo, estado]);
  const plana = useContext(SecaoPlanaContext);
  const pronto = estado === "pronto";
  const cabeca = (
    <>
      <span className="secao__marca" aria-hidden>
        {pronto ? <Icon name="ok" size={22} /> : typeof marca === "number" ? marca : <Icon name={marca} size={22} />}
      </span>
      <span className="grow secao__texto">
        <strong>{titulo}</strong>
        {resumo && <span className="secao__resumo">{resumo}</span>}
      </span>
      {estado && <span className={`badge ${ROTULO_ESTADO[estado].tom}`}>{ROTULO_ESTADO[estado].texto}</span>}
      {!plana && <span className="secao__seta" aria-hidden><Icon name="seta" size={20} /></span>}
    </>
  );
  if (plana) {
    return (
      <section className={`card secao secao--plana${pronto ? " secao--pronta" : ""}`} id={id}>
        <div className="secao__cabeca">{cabeca}</div>
        <div className="secao__corpo">{children}</div>
      </section>
    );
  }
  return (
    <details className={`card secao${pronto ? " secao--pronta" : ""}`} open={aberta} id={id}>
      <summary>{cabeca}</summary>
      <div className="secao__corpo">{children}</div>
    </details>
  );
}

export function iniciais(nome: string): string {
  const partes = nome.trim().split(/\s+/);
  return ((partes[0]?.[0] ?? "") + (partes.length > 1 ? partes[partes.length - 1]![0] : "")).toUpperCase();
}

export function Avatar({ nome, grande }: { nome: string; grande?: boolean }) {
  return <span className={grande ? "avatar avatar--grande" : "avatar"} aria-hidden>{iniciais(nome)}</span>;
}

function BottomNav() {
  const { user } = useAuth();
  const { pathname } = useLocation();
  const dentro = (p: string) => pathname === p || pathname.startsWith(`${p}/`);
  const emConta = dentro("/conta");
  const emConfig = dentro("/configuracao") || dentro("/contabilidade/codigos");
  const tabs: { to: string; icon: IconName; label: string; active: boolean }[] = [
    { to: "/", icon: "inicio", label: user?.role === "accountant" ? "Painel" : "Início", active: !emConta && !emConfig },
    ...(user?.role === "admin" ? [{ to: "/configuracao", icon: "configuracao" as const, label: "Configuração", active: emConfig }] : []),
    { to: "/conta", icon: "conta", label: "Minha conta", active: emConta },
  ];
  return (
    <nav className="bottom-nav" aria-label="Menu principal" style={{ gridTemplateColumns: `repeat(${tabs.length}, 1fr)` }}>
      {tabs.map((t) => (
        <Link key={t.to} to={t.to} className={t.active ? "active" : ""} aria-current={t.active ? "page" : undefined}>
          <span className="bottom-nav__icone"><Icon name={t.icon} size={24} /></span>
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
