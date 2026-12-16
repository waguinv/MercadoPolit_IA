import { useState } from "react";
import { Link } from "react-router-dom";

import { Badge, ErrorBox, Loaded, Secao, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { UNIDADES, type Codigos } from "../../lib/contabilidade";

import { useAcao } from "../escalas/comum";
import { AbasContabilidade } from "./PainelPage";

/** CTB-04 (admin): códigos no Domínio (empresa, empregados, rubricas), prazo da folha e acesso da contabilidade. */
export function CodigosPage() {
  const dados = useLoad(() => api<Codigos>("/accounting/mappings"), []);
  const acao = useAcao();

  async function salvar(corpo: { kind: string; key: string; code: string; unit?: string | null }) {
    return acao.rodar(async () => {
      await api("/accounting/mappings", { method: "PUT", body: corpo });
      await dados.reload();
    });
  }

  return (
    <Shell title="Códigos e acesso" subtitle="O que a contabilidade precisa para importar no Domínio" back="/contabilidade" icon="contabilidade">
      <AbasContabilidade atual="codigos" />
      {acao.erro && <ErrorBox message={acao.erro} />}
      <Loaded state={dados}>
        {(c) => {
          const semEmpresa = c.companies.filter((x) => !x.code).length;
          const semPessoa = c.employees.filter((x) => !x.code).length;
          const semRubrica = c.events.filter((x) => !x.code).length;
          const folha = c.settings.find((s) => s.area === "folha");
          return (
            <>
              <p className="muted small">
                Os códigos vêm do escritório contábil (código da empresa, de cada empregado e de cada rubrica no Domínio).
                Deixe em branco o que ainda não recebeu: o arquivo do Domínio só sai quando tudo estiver preenchido.
              </p>

              <Secao marca={1} titulo="Prazo da folha" aberta={!folha?.due_day}
                resumo={folha?.due_day ? `Até o dia ${folha.due_day} ${folha.due_next_month ? "do mês seguinte" : "do próprio mês"}` : "Não definido"}>
                <Prazo atual={folha ?? { area: "folha", due_day: null, due_next_month: true }} ocupado={acao.ocupado}
                  salvar={(dia, seguinte) => acao.rodar(async () => {
                    await api("/accounting/settings/folha", { method: "PUT", body: { due_day: dia, due_next_month: seguinte } });
                    await dados.reload();
                  })} />
              </Secao>

              <Secao marca={2} titulo="Código da empresa" resumo={semEmpresa ? `${semEmpresa} loja(s) sem código` : "Todas com código"}>
                <ul className="plain">
                  {c.companies.map((x) => (
                    <LinhaCodigo key={x.store_id} titulo={x.store_name}
                      detalhe={x.cnpj ? `CNPJ ${x.cnpj}` : "CNPJ não cadastrado"} codigo={x.code} ocupado={acao.ocupado}
                      salvar={(code) => salvar({ kind: "empresa", key: x.store_id, code })} />
                  ))}
                </ul>
                {c.companies.some((x) => !x.cnpj) && <Link className="small" to="/configuracao">Cadastrar o CNPJ em Configuração</Link>}
              </Secao>

              <Secao marca={3} titulo="Código de cada empregado" resumo={semPessoa ? `${semPessoa} pessoa(s) sem código` : "Todas com código"}>
                {c.employees.length === 0 && <p className="muted small">Nenhuma pessoa cadastrada. <Link to="/escalas/equipe">Ir para Equipe</Link></p>}
                <ul className="plain">
                  {c.employees.map((x) => (
                    <LinhaCodigo key={x.employee_id} titulo={x.full_name}
                      detalhe={`${x.store_name}${x.payroll_code ? ` · código na folha ${x.payroll_code}` : ""}`}
                      codigo={x.code} sugestao={x.payroll_code} ocupado={acao.ocupado}
                      salvar={(code) => salvar({ kind: "empregado", key: x.employee_id, code })} />
                  ))}
                </ul>
              </Secao>

              <Secao marca={4} titulo="Rubricas (eventos)" resumo={semRubrica ? `${semRubrica} sem código` : "Todas com código"}>
                <ul className="plain">
                  {c.events.map((x) => <LinhaRubrica key={x.key} r={x} ocupado={acao.ocupado} salvar={salvar} />)}
                </ul>
              </Secao>

              <Secao marca="usuarios" titulo="Acesso da contabilidade"
                resumo={c.accountants.length ? `${c.accountants.filter((a) => a.is_active).length} login(s) ativo(s)` : "Nenhum login"}>
                <p className="muted small">
                  O perfil Contabilidade vê só este módulo: painel, entregas, arquivos e pendências. Não vê estoque, ponto do dia
                  nem as telas da loja. Com uma loja escolhida no login, vê só as entregas dessa loja.
                </p>
                <ul className="plain">
                  {c.accountants.map((a) => (
                    <li key={a.id} className="item item--linha">
                      <span className="item__nome grow"><span className="break">{a.full_name}</span>
                        <small>{a.email} · {a.store_name ?? "Todas as lojas"}</small></span>
                      <Badge status={a.is_active ? "approved" : "closed"} label={a.is_active ? "Ativo" : "Desativado"} />
                    </li>
                  ))}
                </ul>
                <Link className="botao pequeno" to="/configuracao">Criar ou desativar login em Configuração › Usuários</Link>
              </Secao>
            </>
          );
        }}
      </Loaded>
    </Shell>
  );
}

function LinhaCodigo({ titulo, detalhe, codigo, sugestao, salvar, ocupado }: {
  titulo: string; detalhe: string; codigo: string | null; sugestao?: string | null;
  salvar: (code: string) => Promise<boolean>; ocupado: boolean;
}) {
  const [valor, setValor] = useState(codigo ?? "");
  const mudou = valor.trim() !== (codigo ?? "");
  return (
    <li className="item">
      <span className="item__nome"><span className="break">{titulo}</span><small>{detalhe}</small></span>
      <div className="row">
        <input className="grow" aria-label={`Código no Domínio: ${titulo}`} maxLength={20} inputMode="numeric"
          placeholder={sugestao ? `Ex.: ${sugestao}` : "Código no Domínio"} value={valor}
          onChange={(e) => setValor(e.target.value)} />
        <button className="pequeno" disabled={!mudou || ocupado} onClick={() => void salvar(valor.trim())}>Salvar</button>
      </div>
    </li>
  );
}

function LinhaRubrica({ r, salvar, ocupado }: {
  r: Codigos["events"][number];
  salvar: (corpo: { kind: string; key: string; code: string; unit?: string | null }) => Promise<boolean>; ocupado: boolean;
}) {
  const [codigo, setCodigo] = useState(r.code ?? "");
  const [unidade, setUnidade] = useState(r.unit ?? "horas_hhmm");
  const mudou = codigo.trim() !== (r.code ?? "") || (codigo.trim() !== "" && unidade !== (r.unit ?? "horas_hhmm"));
  return (
    <li className="item">
      <span className="item__nome">{r.label}</span>
      <div className="row">
        <input className="grow" aria-label={`Código da rubrica ${r.label}`} maxLength={20} placeholder="Código"
          value={codigo} onChange={(e) => setCodigo(e.target.value)} />
        <select aria-label={`Unidade de ${r.label}`} value={unidade} onChange={(e) => setUnidade(e.target.value)}>
          {Object.entries(UNIDADES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <button className="pequeno" disabled={!mudou || ocupado}
          onClick={() => void salvar({ kind: "rubrica", key: r.key, code: codigo.trim(), unit: unidade })}>Salvar</button>
      </div>
    </li>
  );
}

function Prazo({ atual, salvar, ocupado }: {
  atual: { due_day: number | null; due_next_month: boolean }; salvar: (dia: number, seguinte: boolean) => Promise<boolean>;
  ocupado: boolean;
}) {
  const [dia, setDia] = useState(String(atual.due_day ?? ""));
  // Sem prazo salvo, sugere o mês seguinte (o mais comum para a folha).
  const [seguinte, setSeguinte] = useState(atual.due_day === null ? true : atual.due_next_month);
  const n = Number(dia);
  const valido = Number.isInteger(n) && n >= 1 && n <= 28;
  return (
    <div className="stack-tight">
      <div className="row">
        <label className="grow">Até o dia<input type="number" min={1} max={28} inputMode="numeric" value={dia} onChange={(e) => setDia(e.target.value)} /></label>
        <label className="grow">
          De qual mês
          <select value={seguinte ? "s" : "p"} onChange={(e) => setSeguinte(e.target.value === "s")}>
            <option value="s">Mês seguinte</option>
            <option value="p">Próprio mês</option>
          </select>
        </label>
      </div>
      <button className="primary" disabled={!valido || ocupado} onClick={() => void salvar(n, seguinte)}>Salvar o prazo</button>
      <p className="muted small">Vale para as entregas ainda não confirmadas das competências abertas. Dia de 1 a 28.</p>
    </div>
  );
}
