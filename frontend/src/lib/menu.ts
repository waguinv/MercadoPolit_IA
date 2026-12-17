import { useEffect, useState } from "react";

import type { IconName } from "../components/ui";
import { api } from "./api";
import { ehDP, usaEstoque } from "./auth";
import { ehContador, podeVerContabilidade } from "./contabilidade";
import { podeVerEscalas } from "./escalas";
import type { User } from "./types";

/**
 * Lista única do que cada perfil pode abrir: a tela Início mostra como atalhos e o computador mostra no menu
 * lateral. Assim os dois nunca divergem. O servidor continua recusando o que o perfil não pode.
 */
export interface ItemMenu {
  to: string;
  icon: IconName;
  titulo: string;
  texto: string;
  cor: string;
  /** Endereços que também marcam este item como a tela atual (ex.: todas as telas de Escalas). */
  ativoEm?: string[];
}

export interface GrupoMenu {
  titulo: string;
  itens: ItemMenu[];
}

const ESTOQUE: ItemMenu[] = [
  { to: "/inventario", icon: "inventario", titulo: "Contar estoque", texto: "Conferir quantos produtos tem na loja", cor: "inventario", ativoEm: ["/sessoes"] },
  { to: "/recebimentos", icon: "recebimento", titulo: "Receber mercadoria", texto: "Conferir a entrega do fornecedor", cor: "recebimento" },
  { to: "/consumo", icon: "consumo", titulo: "Consumo interno", texto: "Produto da loja usado pela equipe", cor: "consumo" },
  { to: "/perdas", icon: "perda", titulo: "Perdas e avarias", texto: "Produto quebrado, estragado ou vencido", cor: "perda" },
  { to: "/devolucoes", icon: "devolucao", titulo: "Devolver ao fornecedor", texto: "Troca ou devolução de mercadoria", cor: "devolucao" },
];

const PONTO: ItemMenu = { to: "/ponto", icon: "ok", titulo: "Marcar ponto", texto: "Entrada, intervalo e saída", cor: "escalas" };
const MINHA_ESCALA: ItemMenu = { to: "/minha-escala", icon: "escalas", titulo: "Minha escala", texto: "Meus turnos e folgas publicados", cor: "escalas" };
const MEU_ESPELHO: ItemMenu = { to: "/ponto/espelho", icon: "contabilidade", titulo: "Meu espelho", texto: "Minhas horas do mês", cor: "escalas", ativoEm: ["/ponto/ajustes"] };
const ESCALAS: ItemMenu = { to: "/escalas/periodos", icon: "escalas", titulo: "Escalas e equipe", texto: "Grade, turnos e regras da CLT", cor: "escalas", ativoEm: ["/escalas"] };
const DP: ItemMenu[] = [
  { to: "/escalas/hoje", icon: "ok", titulo: "Ponto de hoje", texto: "Quem já chegou e o que falta", cor: "escalas" },
  { to: "/escalas/ocorrencias", icon: "sino", titulo: "Ocorrências", texto: "Atrasos, faltas e correções para decidir", cor: "escalas" },
  { to: "/escalas/fechamento", icon: "contabilidade", titulo: "Fechamento do mês", texto: "Conferir e fechar o ponto", cor: "escalas" },
];
const CONTABILIDADE: ItemMenu = { to: "/contabilidade", icon: "contabilidade", titulo: "Contabilidade", texto: "Entregas ao escritório contábil", cor: "contabilidade" };

/** Atalhos da tela Início, na ordem de uso. `ligado`: o login está ligado a uma pessoa da equipe. */
export function atalhosDoUsuario(user: User, ligado: boolean | null): ItemMenu[] {
  if (ehContador(user)) return [CONTABILIDADE];
  return [
    ...(usaEstoque(user) ? ESTOQUE : []),
    ...(ligado ? [PONTO, MINHA_ESCALA, ...(user.role === "employee" ? [MEU_ESPELHO] : [])] : []),
    ...(ehDP(user) ? DP : []),
    ...(podeVerEscalas(user) ? [ESCALAS] : []),
    ...(podeVerContabilidade(user) ? [CONTABILIDADE] : []),
  ];
}

/** Menu lateral do computador: os mesmos itens, agrupados por assunto, mais Configuração e Minha conta. */
export function menuDoUsuario(user: User, ligado: boolean | null): GrupoMenu[] {
  const inicio: ItemMenu = { to: "/", icon: "inicio", titulo: ehContador(user) ? "Painel" : "Início", texto: "", cor: "inventario" };
  const grupos: GrupoMenu[] = [{ titulo: "", itens: ehContador(user) ? [] : [inicio] }];
  if (ehContador(user)) {
    grupos.push({ titulo: "Contabilidade", itens: [{ ...CONTABILIDADE, titulo: "Painel" }] });
  } else {
    if (usaEstoque(user)) grupos.push({ titulo: "Estoque", itens: ESTOQUE });
    const equipe = [
      ...(ligado ? [PONTO, MINHA_ESCALA, ...(user.role === "employee" ? [MEU_ESPELHO] : [])] : []),
      ...(podeVerEscalas(user) ? [ESCALAS] : []),
      ...(ehDP(user) ? DP : []),
    ];
    if (equipe.length > 0) grupos.push({ titulo: "Equipe e ponto", itens: equipe });
    if (podeVerContabilidade(user)) grupos.push({ titulo: "Contabilidade", itens: [CONTABILIDADE] });
  }
  const conta: ItemMenu = { to: "/conta", icon: "conta", titulo: "Minha conta", texto: "", cor: "inventario" };
  const config: ItemMenu = { to: "/configuracao", icon: "configuracao", titulo: "Configuração", texto: "", cor: "inventario", ativoEm: ["/contabilidade/codigos"] };
  grupos.push({ titulo: "Conta", itens: user.role === "admin" ? [config, conta] : [conta] });
  return grupos.filter((g) => g.itens.length > 0);
}

/** Item que corresponde ao endereço atual: o prefixo mais longo vence (Escalas › Hoje marca "Ponto de hoje"). */
export function itemAtivo(itens: ItemMenu[], pathname: string): string | null {
  let melhor: { to: string; tam: number } | null = null;
  for (const item of itens) {
    for (const prefixo of [item.to, ...(item.ativoEm ?? [])]) {
      const casa = prefixo === "/" ? pathname === "/" : pathname === prefixo || pathname.startsWith(`${prefixo}/`);
      if (casa && (!melhor || prefixo.length > melhor.tam)) melhor = { to: item.to, tam: prefixo.length };
    }
  }
  return melhor?.to ?? null;
}

// Uma consulta por sessão do app: o menu aparece em toda tela e não deve repetir a pergunta a cada troca.
let ligadoCache: { userId: string; valor: Promise<boolean | null> } | null = null;

/** Se o login está ligado a uma pessoa da equipe (mostra ponto e "Minha escala"). Sem rede: null. */
export function useLigadoEquipe(userId: string): boolean | null {
  const [ligado, setLigado] = useState<boolean | null>(null);
  useEffect(() => {
    let vivo = true;
    if (ligadoCache?.userId !== userId) {
      const valor = api<{ linked: boolean }>("/workforce/me/schedule").then((m) => m.linked).catch(() => {
        ligadoCache = null;
        return null;
      });
      ligadoCache = { userId, valor };
    }
    void ligadoCache.valor.then((v) => { if (vivo) setLigado(v); });
    return () => { vivo = false; };
  }, [userId]);
  return ligado;
}
