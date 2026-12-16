import { useState, type FormEvent } from "react";
import { Link, useLocation, useParams } from "react-router-dom";

import { Avatar, ErrorBox, Loaded, Secao, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { gerePessoal, isAdmin, useUser } from "../../lib/auth";
import { dataBR, duracao, podeEditarEscalas, resumoVinculo, type Pessoa, type Problema, type Setor } from "../../lib/escalas";

import { Problemas, useAcao } from "./comum";
import { SetoresExtras } from "./EquipePage";
import { VinculoCampos, vinculoParaApi, vinculoVazio, type VinculoForm } from "./vinculo";

/** FUN-02: ficha da pessoa — dados, histórico de vínculos, mudança de regime e desligamento. */
export function PessoaPage() {
  const { employeeId } = useParams();
  const pessoa = useLoad(() => api<Pessoa>(`/workforce/employees/${employeeId}`), [employeeId]);
  const avisosIniciais = (useLocation().state as { avisos?: Problema[] } | null)?.avisos ?? [];
  const [avisos, setAvisos] = useState<Problema[]>(avisosIniciais);
  return (
    <Shell title={pessoa.data?.full_name ?? "Pessoa"} subtitle={pessoa.data ? `${pessoa.data.job_title} · ${pessoa.data.sector_name}` : undefined}
      back="/escalas/equipe" icon="escalas">
      <Loaded state={pessoa}>
        {(p) => (
          <>
            <Problemas lista={avisos} />
            <Dados pessoa={p} aoSalvar={pessoa.reload} />
            <Vinculos pessoa={p} aoSalvar={async (w) => { setAvisos(w); await pessoa.reload(); }} />
            <AcessoApp pessoa={p} aoSalvar={pessoa.reload} />
          </>
        )}
      </Loaded>
    </Shell>
  );
}

function Dados({ pessoa, aoSalvar }: { pessoa: Pessoa; aoSalvar: () => Promise<void> }) {
  const user = useUser();
  const [editando, setEditando] = useState(false);
  const setores = useLoad(() => api<Setor[]>(`/stores/${pessoa.store_id}/workforce/sectors`), [pessoa.store_id]);
  const acao = useAcao();
  const [nome, setNome] = useState(pessoa.full_name);
  const [funcao, setFuncao] = useState(pessoa.job_title);
  const [setor, setSetor] = useState(pessoa.sector_id);
  const [extras, setExtras] = useState(pessoa.skills.map((s) => s.id));
  const [codigo, setCodigo] = useState(pessoa.payroll_code ?? "");
  const ativos = setores.data?.filter((s) => s.is_active || s.id === pessoa.sector_id) ?? [];

  if (!editando) {
    return (
      <section className="card">
        <div className="row" style={{ alignItems: "center" }}>
          <Avatar nome={pessoa.full_name} grande />
          <div className="grow stack-tight">
            <strong className="break">{pessoa.full_name}</strong>
            <span>{pessoa.job_title}</span>
            {!pessoa.is_active && <span className="badge neutral fit">Desligada</span>}
          </div>
        </div>
        <div className="line">Setor principal: <strong>{pessoa.sector_name}</strong></div>
        <div className="line">Também cobre: <strong>{pessoa.skills.length ? pessoa.skills.map((s) => s.name).join(", ") : "nenhum outro setor"}</strong></div>
        <div className="line">Código na folha: <strong>{pessoa.payroll_code ?? "não informado"}</strong></div>
        {podeEditarEscalas(user) && <button onClick={() => setEditando(true)}>Alterar dados</button>}
      </section>
    );
  }
  return (
    <form className="card stack" onSubmit={(e: FormEvent) => {
      e.preventDefault();
      void acao.rodar(async () => {
        await api(`/workforce/employees/${pessoa.id}`, {
          method: "PATCH",
          body: { full_name: nome, job_title: funcao, sector_id: setor, skill_sector_ids: extras.filter((x) => x !== setor), payroll_code: codigo },
        });
        await aoSalvar();
        setEditando(false);
      });
    }}>
      <h3>Alterar dados</h3>
      <label>
        Nome
        <input required maxLength={200} value={nome} onChange={(e) => setNome(e.target.value)} />
      </label>
      <label>
        Função
        <input required maxLength={100} value={funcao} onChange={(e) => setFuncao(e.target.value)} />
      </label>
      <label>
        Setor principal
        <select value={setor} onChange={(e) => setSetor(e.target.value)}>
          {ativos.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
      </label>
      <SetoresExtras setores={ativos.filter((s) => s.id !== setor && s.is_active)} valor={extras} mudar={setExtras} />
      <label>
        Código na folha
        <input maxLength={10} pattern="[0-9A-Za-z]*" value={codigo} onChange={(e) => setCodigo(e.target.value)} />
      </label>
      {acao.erro && <ErrorBox message={acao.erro} />}
      <div className="row">
        <button className="voltar" type="button" onClick={() => setEditando(false)}><span aria-hidden>←</span> Voltar</button>
        <button className="primary grow" disabled={acao.ocupado}>Salvar</button>
      </div>
    </form>
  );
}

function Vinculos({ pessoa, aoSalvar }: { pessoa: Pessoa; aoSalvar: (avisos: Problema[]) => Promise<void> }) {
  const user = useUser();
  const [modo, setModo] = useState<"ver" | "novo" | "desligar">("ver");
  const acao = useAcao();
  const [vinculo, setVinculo] = useState<VinculoForm>(() => ({
    ...vinculoVazio(),
    regime: pessoa.current_contract?.regime ?? "5x2",
    intervalo: String(pessoa.current_contract?.daily_break_minutes ?? 60),
  }));
  const [saida, setSaida] = useState("");
  const aberto = pessoa.contracts[0]?.ends_on === null;

  return (
    <Secao marca="catalogo" titulo="Vínculo e carga de trabalho" aberta
      resumo={resumoVinculo(pessoa)}>
      <ul className="plain">
        {pessoa.contracts.map((c) => (
          <li key={c.id} className="item">
            <span className="item__nome">
              {c.regime} · {duracao(c.weekly_minutes)} por semana · intervalo {duracao(c.daily_break_minutes)}
              <small>De {dataBR(c.starts_on)} {c.ends_on ? `até ${dataBR(c.ends_on)}` : "em diante"}{c.note ? ` · ${c.note}` : ""}</small>
            </span>
          </li>
        ))}
      </ul>
      <p className="muted small">O histórico nunca é apagado: mudar regime ou carga cria um vínculo novo, e o anterior termina na véspera.</p>
      {acao.erro && <ErrorBox message={acao.erro} />}
      {podeEditarEscalas(user) && modo === "ver" && (
        <div className="acoes">
          <button onClick={() => setModo("novo")}>Mudar regime ou carga</button>
          {aberto && <button className="danger-text" onClick={() => setModo("desligar")}>Registrar desligamento</button>}
        </div>
      )}
      {modo === "novo" && (
        <form className="stack" onSubmit={(e: FormEvent) => {
          e.preventDefault();
          void acao.rodar(async () => {
            const r = await api<Pessoa>(`/workforce/employees/${pessoa.id}/contracts`, { method: "POST", body: vinculoParaApi(vinculo) });
            setModo("ver");
            await aoSalvar(r.warnings);
          });
        }}>
          <h3>Novo vínculo</h3>
          <VinculoCampos valor={vinculo} mudar={setVinculo} />
          <div className="row">
            <button className="voltar" type="button" onClick={() => setModo("ver")}><span aria-hidden>←</span> Voltar</button>
            <button className="primary grow" disabled={acao.ocupado}>Salvar vínculo</button>
          </div>
        </form>
      )}
      {modo === "desligar" && (
        <form className="stack" onSubmit={(e: FormEvent) => {
          e.preventDefault();
          void acao.rodar(async () => {
            await api(`/workforce/employees/${pessoa.id}/terminate`, { method: "POST", body: { ends_on: saida } });
            setModo("ver");
            await aoSalvar([]);
          });
        }}>
          <label>
            Último dia de trabalho
            <input type="date" required value={saida} onChange={(e) => setSaida(e.target.value)} />
          </label>
          <p className="muted small">A pessoa sai da escala depois dessa data. O cadastro e o histórico continuam guardados.</p>
          <div className="row">
            <button className="voltar" type="button" onClick={() => setModo("ver")}><span aria-hidden>←</span> Voltar</button>
            <button className="danger grow" disabled={acao.ocupado}>Confirmar desligamento</button>
          </div>
        </form>
      )}
    </Secao>
  );
}

interface LoginLigavel { id: string; full_name: string; email: string; role: string; linked_employee: string | null }

/** Liga o usuário do app à pessoa: ela passa a ver a própria escala e a marcar o ponto. Administrador e DP. */
function AcessoApp({ pessoa, aoSalvar }: { pessoa: Pessoa; aoSalvar: () => Promise<void> }) {
  const user = useUser();
  const admin = gerePessoal(user);
  const usuarios = useLoad(
    () => (admin ? api<LoginLigavel[]>("/workforce/linkable-users") : Promise.resolve([])),
    [admin],
  );
  const acao = useAcao();
  const [escolhido, setEscolhido] = useState(pessoa.user_id ?? "");
  if (!admin) return null;
  const ligado = usuarios.data?.find((u) => u.id === pessoa.user_id);
  return (
    <Secao marca="usuarios" titulo="Acesso ao app" resumo={ligado ? `Ligada a ${ligado.email}` : "Sem usuário ligado"}>
      <p className="muted small">
        Com um usuário ligado, a pessoa vê a própria escala, marca o ponto e vê o próprio espelho. Para quem só usa isso, crie o
        login com o papel "Funcionário"{isAdmin(user) ? " em Configuração" : " (o administrador cria em Configuração › Usuários)"}.
      </p>
      <label>
        Usuário do app
        <select value={escolhido} onChange={(e) => setEscolhido(e.target.value)}>
          <option value="">Nenhum</option>
          {usuarios.data?.map((u) => (
            <option key={u.id} value={u.id} disabled={!!u.linked_employee && u.id !== pessoa.user_id}>
              {u.full_name} ({u.email}){u.linked_employee && u.id !== pessoa.user_id ? ` · já ligado a ${u.linked_employee}` : ""}
            </option>
          ))}
        </select>
      </label>
      {acao.erro && <ErrorBox message={acao.erro} />}
      <div className="row">
        {isAdmin(user) && <Link className="botao pequeno" to="/configuracao">Ir para Configuração</Link>}
        <button className="primary grow" disabled={acao.ocupado || escolhido === (pessoa.user_id ?? "")} onClick={() => void acao.rodar(async () => {
          await api(`/workforce/employees/${pessoa.id}/user`, { method: "PUT", body: { user_id: escolhido || null } });
          await aoSalvar();
        })}>Salvar acesso</button>
      </div>
    </Secao>
  );
}
