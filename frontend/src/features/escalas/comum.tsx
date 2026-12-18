import { useState } from "react";
import { Link } from "react-router-dom";

import { ErrorBox, Loading, useLoad } from "../../components/ui";
import { api, errorMessage } from "../../lib/api";
import { guardarLoja, lojaGuardada, type Problema } from "../../lib/escalas";
import type { Store } from "../../lib/types";

/** Loja em que a pessoa está trabalhando no módulo; com mais de uma, ela escolhe e a escolha fica guardada. */
export function useLoja() {
  const lojas = useLoad(() => api<Store[]>("/stores"), []);
  const [escolhida, setEscolhida] = useState<string | null>(lojaGuardada());
  const lista = lojas.data ?? [];
  const loja = lista.find((s) => s.id === escolhida) ?? lista[0] ?? null;
  return {
    loja, lojas: lista, carregando: lojas.data === null && !lojas.error, erro: lojas.error, recarregar: lojas.reload,
    escolher: (id: string) => { guardarLoja(id); setEscolhida(id); },
  };
}

/** Topo comum: escolha de loja (se houver mais de uma), carregando, erro e o caminho quando não há loja. */
export function ComLoja({ estado, children }: {
  estado: ReturnType<typeof useLoja>; children: (lojaId: string) => React.ReactNode;
}) {
  if (estado.erro && !estado.loja) return <ErrorBox message={estado.erro} retry={estado.recarregar} />;
  if (estado.carregando) return <Loading />;
  if (!estado.loja) {
    return (
      <div className="notice warn">
        Nenhuma loja cadastrada ainda. <Link to="/configuracao">Ir para Configuração</Link>
      </div>
    );
  }
  return (
    <>
      {estado.lojas.length > 1 && (
        <label>
          Loja
          <select value={estado.loja.id} onChange={(e) => estado.escolher(e.target.value)}>
            {estado.lojas.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </label>
      )}
      {children(estado.loja.id)}
    </>
  );
}

export function Problemas({ lista }: { lista: Problema[] }) {
  if (lista.length === 0) return null;
  return (
    <ul className="plain stack-tight">
      {lista.map((p) => (
        <li key={p.rule + p.message} className={p.severity === "obrigatoria" ? "notice danger" : "notice warn"}>
          {p.severity === "obrigatoria" ? "Bloqueia: " : "Atenção: "}{p.message}
        </li>
      ))}
    </ul>
  );
}

/** Executa uma ação e guarda o erro para mostrar na tela. */
export function useAcao() {
  const [erro, setErro] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  async function rodar(acao: () => Promise<void>): Promise<boolean> {
    setOcupado(true);
    setErro(null);
    try {
      await acao();
      return true;
    } catch (err) {
      setErro(errorMessage(err));
      return false;
    } finally {
      setOcupado(false);
    }
  }
  return { erro, ocupado, rodar, limpar: () => setErro(null) };
}

/** Navegação entre as telas do módulo. */
export function AbasEscalas({ atual }: { atual: "escalas" | "hoje" | "ocorrencias" | "mes" | "indicadores" | "base" | "equipe" | "regras" | "banco" }) {
  const abas = [
    { id: "escalas", to: "/escalas/periodos", label: "Escalas" },
    { id: "hoje", to: "/escalas/hoje", label: "Hoje" },
    { id: "ocorrencias", to: "/escalas/ocorrencias", label: "Ocorrências" },
    { id: "mes", to: "/escalas/fechamento", label: "Fechamento" },
    { id: "indicadores", to: "/escalas/indicadores", label: "Indicadores" },
    { id: "base", to: "/escalas", label: "Turnos e calendário" },
    { id: "equipe", to: "/escalas/equipe", label: "Equipe" },
    { id: "banco", to: "/escalas/banco-feriados", label: "Banco de feriados" },
    { id: "regras", to: "/escalas/regras", label: "Regras" },
  ];
  return (
    <nav className="abas-modulo" aria-label="Escalas">
      {abas.map((a) => (
        <Link key={a.id} to={a.to} className="abas-modulo__aba" aria-current={a.id === atual ? "page" : undefined}>{a.label}</Link>
      ))}
    </nav>
  );
}
