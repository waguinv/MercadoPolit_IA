import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";

import { Avatar, EmptyState, ErrorBox, FilterChips, Loaded, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { useUser } from "../../lib/auth";
import { newClientKey } from "../../lib/countQueue";
import { podeEditarEscalas, resumoVinculo, type Pessoa, type Setor } from "../../lib/escalas";

import { AbasEscalas, ComLoja, useAcao, useLoja } from "./comum";
import { VinculoCampos, vinculoVazio, type VinculoForm, vinculoParaApi } from "./vinculo";

/** FUN-01: equipe da loja, com setor, habilitações e vínculo em vigor. */
export function EquipePage() {
  const loja = useLoja();
  return (
    <Shell title="Equipe" subtitle="Quem entra na escala" back="/" icon="escalas"
      help="Cadastre as pessoas da loja com o setor e a carga de trabalho. Nenhum documento pessoal é pedido.">
      <AbasEscalas atual="equipe" />
      <ComLoja estado={loja}>{(lojaId) => <Equipe lojaId={lojaId} />}</ComLoja>
    </Shell>
  );
}

function Equipe({ lojaId }: { lojaId: string }) {
  const user = useUser();
  const [filtro, setFiltro] = useState("ativos");
  const [novo, setNovo] = useState(false);
  const setores = useLoad(() => api<Setor[]>(`/stores/${lojaId}/workforce/sectors`), [lojaId]);
  const pessoas = useLoad(
    () => api<Pessoa[]>(`/stores/${lojaId}/workforce/employees${filtro === "todos" ? "?include_inactive=true" : ""}`),
    [lojaId, filtro],
  );
  const setoresAtivos = setores.data?.filter((s) => s.is_active) ?? [];

  if (novo) {
    return setoresAtivos.length > 0
      ? <NovaPessoa lojaId={lojaId} setores={setoresAtivos} aoFechar={() => setNovo(false)} />
      : (
        <div className="notice warn">
          Cadastre pelo menos um setor antes da equipe. <Link to="/escalas">Ir para Turnos e setores</Link>
        </div>
      );
  }
  return (
    <>
      {podeEditarEscalas(user) && <button className="primary block grande" onClick={() => setNovo(true)}>+ Cadastrar pessoa</button>}
      <FilterChips value={filtro} onChange={setFiltro} options={[
        { value: "ativos", label: "Em atividade" },
        { value: "todos", label: "Todas, com desligadas" },
      ]} />
      <Loaded state={pessoas}>
        {(lista) => (
          <>
            <p className="muted small">{lista.length} pessoa(s)</p>
            <ul className="list">
              {lista.map((p) => (
                <li key={p.id}>
                  <Link to={`/escalas/equipe/${p.id}`} className="card link-card">
                    <div className="row between">
                      <span className="row" style={{ alignItems: "center" }}>
                        <Avatar nome={p.full_name} />
                        <strong className="break">{p.full_name}</strong>
                      </span>
                      {!p.is_active && <span className="badge neutral">Desligada</span>}
                    </div>
                    <span>{p.job_title} · {p.sector_name}{p.skills.length > 0 ? ` · também ${p.skills.map((s) => s.name).join(", ")}` : ""}</span>
                    <span className="muted small">
                      {resumoVinculo(p)}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
            {lista.length === 0 && <EmptyState icon="usuarios" title="Ninguém cadastrado ainda."
              text="Toque em Cadastrar pessoa para começar pela equipe desta loja." />}
          </>
        )}
      </Loaded>
    </>
  );
}

function NovaPessoa({ lojaId, setores, aoFechar }: { lojaId: string; setores: Setor[]; aoFechar: () => void }) {
  const navegar = useNavigate();
  const acao = useAcao();
  // Mesmo pedido = mesma chave: tocar duas vezes em Salvar não cria duas pessoas.
  const [chave] = useState(newClientKey);
  const [nome, setNome] = useState("");
  const [funcao, setFuncao] = useState("");
  const [setor, setSetor] = useState(setores[0]!.id);
  const [extras, setExtras] = useState<string[]>([]);
  const [codigo, setCodigo] = useState("");
  const [vinculo, setVinculo] = useState<VinculoForm>(vinculoVazio());

  return (
    <form className="card stack" onSubmit={(e: FormEvent) => {
      e.preventDefault();
      void acao.rodar(async () => {
        const criada = await api<Pessoa>(`/stores/${lojaId}/workforce/employees`, {
          method: "POST",
          body: {
            client_request_id: chave, full_name: nome, job_title: funcao, sector_id: setor,
            skill_sector_ids: extras.filter((x) => x !== setor), payroll_code: codigo || null,
            contract: vinculoParaApi(vinculo),
          },
        });
        navegar(`/escalas/equipe/${criada.id}`, { state: { avisos: criada.warnings } });
      });
    }}>
      <h3>Nova pessoa</h3>
      <label>
        Nome
        <input required autoFocus maxLength={200} autoComplete="off" value={nome} onChange={(e) => setNome(e.target.value)} />
      </label>
      <label>
        Função
        <input required maxLength={100} placeholder="Operador(a) de caixa" value={funcao} onChange={(e) => setFuncao(e.target.value)} />
      </label>
      <label>
        Setor principal
        <select value={setor} onChange={(e) => setSetor(e.target.value)}>
          {setores.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
      </label>
      <SetoresExtras setores={setores.filter((s) => s.id !== setor)} valor={extras} mudar={setExtras} />
      <label>
        Código na folha (opcional)
        <input maxLength={10} inputMode="numeric" pattern="[0-9A-Za-z]*" value={codigo} onChange={(e) => setCodigo(e.target.value)} />
      </label>
      <p className="muted small">O código da folha é o número da pessoa no sistema da contabilidade. Pode ficar para depois.</p>
      <VinculoCampos valor={vinculo} mudar={setVinculo} />
      {acao.erro && <ErrorBox message={acao.erro} />}
      <div className="row">
        <button className="voltar" type="button" onClick={aoFechar}><span aria-hidden>←</span> Voltar</button>
        <button className="primary grow" disabled={acao.ocupado}>Salvar pessoa</button>
      </div>
    </form>
  );
}

export function SetoresExtras({ setores, valor, mudar }: { setores: Setor[]; valor: string[]; mudar: (v: string[]) => void }) {
  if (setores.length === 0) return null;
  return (
    <fieldset className="choice">
      <legend>Também pode cobrir</legend>
      {setores.map((s) => (
        <label key={s.id} className="check">
          <input type="checkbox" checked={valor.includes(s.id)}
            onChange={(e) => mudar(e.target.checked ? [...valor, s.id] : valor.filter((x) => x !== s.id))} />
          {s.name}
        </label>
      ))}
    </fieldset>
  );
}
