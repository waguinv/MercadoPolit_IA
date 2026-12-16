import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { Icon, Shell, type IconName } from "../../components/ui";
import { api } from "../../lib/api";
import { canManage, ehDP, useAuth, usaEstoque, useUser } from "../../lib/auth";
import { canApprove, type ConsumptionConfig } from "../../lib/consumption";
import { canApproveLoss } from "../../lib/losses";
import { canApproveReturn } from "../../lib/returns";
import { podeVerContabilidade } from "../../lib/contabilidade";
import { podeVerEscalas } from "../../lib/escalas";
import type { User } from "../../lib/types";

/** Cada atalho diz, com palavras do dia a dia, o que a pessoa vai fazer. */
const ATALHOS: { to: string; icon: IconName; titulo: string; texto: string; cor: string }[] = [
  { to: "/inventario", icon: "inventario", titulo: "Contar estoque", texto: "Conferir quantos produtos tem na loja", cor: "inventario" },
  { to: "/recebimentos", icon: "recebimento", titulo: "Receber mercadoria", texto: "Conferir a entrega do fornecedor", cor: "recebimento" },
  { to: "/consumo", icon: "consumo", titulo: "Consumo interno", texto: "Produto da loja usado pela equipe", cor: "consumo" },
  { to: "/perdas", icon: "perda", titulo: "Perdas e avarias", texto: "Produto quebrado, estragado ou vencido", cor: "perda" },
  { to: "/devolucoes", icon: "devolucao", titulo: "Devolver ao fornecedor", texto: "Troca ou devolução de mercadoria", cor: "devolucao" },
];

const ATALHO_PONTO = { to: "/ponto", icon: "ok" as IconName, titulo: "Marcar ponto", texto: "Entrada, intervalo e saída", cor: "escalas" };

const ATALHO_MINHA_ESCALA = { to: "/minha-escala", icon: "escalas" as IconName, titulo: "Minha escala", texto: "Meus turnos e folgas publicados", cor: "escalas" };

const ATALHO_CONTABILIDADE = { to: "/contabilidade", icon: "contabilidade" as IconName, titulo: "Contabilidade", texto: "Entregas ao escritório contábil", cor: "contabilidade" };

const ATALHO_ESCALAS = { to: "/escalas/periodos", icon: "escalas" as IconName, titulo: "Escalas e equipe", texto: "Grade, turnos e regras da CLT", cor: "escalas" };

const ATALHO_MEU_ESPELHO = { to: "/ponto/espelho", icon: "contabilidade" as IconName, titulo: "Meu espelho", texto: "Minhas horas do mês", cor: "escalas" };

/** Atalhos a mais do Departamento Pessoal: o dia do ponto e o fechamento do mês. */
const ATALHOS_DP = [
  { to: "/escalas/hoje", icon: "ok" as IconName, titulo: "Ponto de hoje", texto: "Quem já chegou e o que falta", cor: "escalas" },
  { to: "/escalas/ocorrencias", icon: "sino" as IconName, titulo: "Ocorrências", texto: "Atrasos, faltas e correções para decidir", cor: "escalas" },
  { to: "/escalas/fechamento", icon: "contabilidade" as IconName, titulo: "Fechamento do mês", texto: "Conferir e fechar o ponto", cor: "escalas" },
];

interface Pendencia {
  to: string;
  icon: IconName;
  texto: string;
}

/** Linha de qualquer das listas; cada filtro sabe o formato da sua. */
type Linha = any;
type Contador = {
  endereco: string; to: string; icon: IconName; um: string; varios: string;
  /** Conta só as linhas em que a pessoa pode agir (ex.: com segregação, não aprova o que ela mesma registrou). */
  filtro?: (r: Linha, segregacao: boolean) => boolean;
};

/** O que espera a pessoa: aprovações para quem gerencia; correções pedidas e contagens abertas para todos. */
function contadores(user: User): Contador[] {
  const gerente = canManage(user);
  const lista: Contador[] = [];
  if (gerente) {
    lista.push(
      { endereco: "/internal-consumptions?status=pending_approval", to: "/consumo?mostrar=pending_approval", icon: "consumo", um: "consumo para aprovar", varios: "consumos para aprovar", filtro: (r, seg) => canApprove(user, r, seg) },
      { endereco: "/stock-losses?status=pending_approval", to: "/perdas?mostrar=pending_approval", icon: "perda", um: "perda para aprovar", varios: "perdas para aprovar", filtro: (r, seg) => canApproveLoss(user, r, seg) },
      { endereco: "/supplier-returns?status=pending_approval", to: "/devolucoes?mostrar=pending_approval", icon: "devolucao", um: "devolução para aprovar", varios: "devoluções para aprovar", filtro: (r, seg) => canApproveReturn(user, r, seg) },
      { endereco: "/supplier-returns?status=approved", to: "/devolucoes?mostrar=approved", icon: "devolucao", um: "devolução esperando coleta", varios: "devoluções esperando coleta" },
      { endereco: "/inventory-sessions?limit=100", to: "/inventario", icon: "inventario", um: "contagem para revisar", varios: "contagens para revisar", filtro: (r) => r.status === "in_review" },
      { endereco: "/receivings?status=draft", to: "/recebimentos", icon: "recebimento", um: "recebimento para finalizar", varios: "recebimentos para finalizar" },
    );
  } else if (user.role === "operator") {
    lista.push(
      { endereco: "/inventory-sessions?limit=100", to: "/inventario", icon: "inventario", um: "contagem aberta", varios: "contagens abertas", filtro: (r) => r.status === "open" },
      { endereco: "/receivings?status=draft", to: "/recebimentos", icon: "recebimento", um: "recebimento em andamento", varios: "recebimentos em andamento" },
    );
  }
  if (usaEstoque(user) && user.role !== "auditor") {
    lista.push(
      { endereco: "/internal-consumptions?status=needs_correction", to: "/consumo?mostrar=needs_correction", icon: "consumo", um: "consumo para corrigir", varios: "consumos para corrigir" },
      { endereco: "/stock-losses?status=needs_correction", to: "/perdas?mostrar=needs_correction", icon: "perda", um: "perda para corrigir", varios: "perdas para corrigir" },
      { endereco: "/supplier-returns?status=needs_correction", to: "/devolucoes?mostrar=needs_correction", icon: "devolucao", um: "devolução para corrigir", varios: "devoluções para corrigir" },
    );
  }
  return lista;
}

/** null = ainda carregando; "erro" = sem rede ou servidor fora: a tela segue útil só com os atalhos. */
function usePendencias(user: User): Pendencia[] | null | "erro" {
  const [estado, setEstado] = useState<Pendencia[] | null | "erro">(null);
  useEffect(() => {
    let ativo = true;
    const lista = contadores(user);
    // Sem a configuração, presume segregação ligada (o padrão): melhor deixar de avisar do que avisar errado.
    const segregacao = canManage(user)
      ? api<ConsumptionConfig>("/consumption-config").then((c) => c.segregation).catch(() => true)
      : Promise.resolve(true);
    void Promise.all([segregacao, Promise.allSettled(lista.map((c) => api<Linha[]>(c.endereco)))]).then(([seg, respostas]) => {
      if (!ativo) return;
      if (lista.length > 0 && respostas.every((r) => r.status === "rejected")) {
        setEstado("erro");
        return;
      }
      const achadas: Pendencia[] = [];
      respostas.forEach((r, i) => {
        if (r.status !== "fulfilled") return;
        const c = lista[i]!;
        const n = c.filtro ? r.value.filter((linha) => c.filtro!(linha, seg)).length : r.value.length;
        if (n > 0) achadas.push({ to: c.to, icon: c.icon, texto: `${n} ${n === 1 ? c.um : c.varios}` });
      });
      setEstado(achadas);
    });
    return () => { ativo = false; };
  }, [user]);
  return estado;
}

function saudacao(agora: Date): string {
  const h = agora.getHours();
  return h < 12 ? "Bom dia" : h < 18 ? "Boa tarde" : "Boa noite";
}

export function HomePage() {
  const user = useUser();
  const { logout } = useAuth();
  const pendencias = usePendencias(user);
  const primeiroNome = user.full_name.split(" ")[0] ?? user.full_name;
  // Atalho "Minha escala" só para quem está ligado a uma pessoa da equipe; sem rede, a tela segue sem ele.
  const [ligado, setLigado] = useState<boolean | null>(null);
  useEffect(() => {
    let vivo = true;
    api<{ linked: boolean }>("/workforce/me/schedule").then((m) => { if (vivo) setLigado(m.linked); }).catch(() => undefined);
    return () => { vivo = false; };
  }, []);
  const funcionario = user.role === "employee";
  // Sem nenhuma lista a conferir (DP e Funcionário), o quadro "Aguardando você" não aparece.
  const temPendencias = contadores(user).length > 0;
  const atalhos = [
    ...(usaEstoque(user) ? ATALHOS : []),
    ...(ligado ? [ATALHO_PONTO, ATALHO_MINHA_ESCALA, ...(funcionario ? [ATALHO_MEU_ESPELHO] : [])] : []),
    ...(ehDP(user) ? ATALHOS_DP : []),
    ...(podeVerEscalas(user) ? [ATALHO_ESCALAS] : []),
    ...(podeVerContabilidade(user) ? [ATALHO_CONTABILIDADE] : []),
  ];

  return (
    <Shell title={`${saudacao(new Date())}, ${primeiroNome}!`} subtitle="O que você quer fazer agora?">

      {temPendencias && pendencias !== "erro" && (pendencias === null || pendencias.length > 0 || user.role !== "auditor") && (
        <section className="card pendencias" aria-live="polite">
          <h2 className="pendencias__titulo"><Icon name="sino" size={20} /> Aguardando você</h2>
          {pendencias === null && <p className="muted">Procurando o que está pendente…</p>}
          {pendencias !== null && pendencias.length === 0 && (
            <p className="pendencias__ok"><Icon name="ok" size={20} /> Tudo em dia. Nada esperando por você.</p>
          )}
          {pendencias !== null && pendencias.length > 0 && (
            <ul className="pendencias__lista">
              {pendencias.map((p) => (
                <li key={p.texto}>
                  <Link to={p.to} className="pendencia">
                    <Icon name={p.icon} size={22} />
                    <span className="grow">{p.texto}</span>
                    <Icon name="seta" size={20} />
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {funcionario && ligado === false && (
        <section className="card">
          <p><strong>Seu login ainda não está ligado à sua ficha na equipe.</strong></p>
          <p className="muted">Peça ao DP ou ao administrador para ligar. Depois disso aparecem aqui o ponto, a sua escala e o seu espelho.</p>
        </section>
      )}

      <nav className="atalhos" aria-label="O que fazer">
        {atalhos.map((a) => (
          <Link key={a.to} to={a.to} className={`atalho atalho--${a.cor}`}>
            <span className="atalho__icone"><Icon name={a.icon} size={30} /></span>
            <span className="atalho__titulo">{a.titulo}</span>
            <span className="atalho__texto">{a.texto}</span>
          </Link>
        ))}
      </nav>

      <button type="button" className="link trocar-usuario" onClick={logout}>
        Não é {primeiroNome}? Toque aqui para sair
      </button>
    </Shell>
  );
}
