import { useState, type FormEvent } from "react";
import { Link, useLocation, useParams } from "react-router-dom";

import { Avatar, ErrorBox, Loaded, Secao, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { gerePessoal, isAdmin, useUser } from "../../lib/auth";
import { newClientKey } from "../../lib/countQueue";
import { comoEntra, gerarSenha } from "../../lib/senha";
import {
  AFASTAMENTO, afastamento, dataBR, DIA_LONGO, duracao, hhmm, podeEditarEscalas, resumoVinculo,
  type AcessoPessoa, type Afastamentos, type Pessoa, type Problema, type Setor, type TipoAfastamento, type Turno,
} from "../../lib/escalas";

import { Problemas, useAcao } from "./comum";
import { SetoresExtras } from "./EquipePage";
import { VinculoCampos, vinculoParaApi, vinculoVazio, type VinculoForm } from "./vinculo";

/** FUN-02: ficha da pessoa — dados, histórico de vínculos, férias e afastamentos, mudança de regime e desligamento. */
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
            <Combinado pessoa={p} aoSalvar={pessoa.reload} />
            <FeriasAfastamentos pessoa={p} />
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

/** Turno fixo e folga fixa: o gerador segue o combinado; a 2ª folga da semana ele escolhe garantindo a cobertura. */
function Combinado({ pessoa, aoSalvar }: { pessoa: Pessoa; aoSalvar: () => Promise<void> }) {
  const user = useUser();
  const editar = podeEditarEscalas(user);
  const turnos = useLoad(() => api<Turno[]>(`/stores/${pessoa.store_id}/workforce/shifts`), [pessoa.store_id]);
  const acao = useAcao();
  const [turno, setTurno] = useState(pessoa.fixed_shift_id ?? "");
  const [folga, setFolga] = useState(pessoa.fixed_day_off == null ? "" : String(pessoa.fixed_day_off));
  const atual = pessoa.fixed_shift_id ?? "";
  const folgaAtual = pessoa.fixed_day_off == null ? "" : String(pessoa.fixed_day_off);
  const [folga2, setFolga2] = useState(pessoa.fixed_day_off_2 == null ? "" : String(pessoa.fixed_day_off_2));
  const folga2Atual = pessoa.fixed_day_off_2 == null ? "" : String(pessoa.fixed_day_off_2);
  const diasFolga = [pessoa.fixed_day_off, pessoa.fixed_day_off_2]
    .filter((d): d is number => d != null)
    .map((d) => `${d >= 5 ? "aos" : "às"} ${DIA_LONGO[d]}s`);
  const partes = [
    pessoa.fixed_shift_code ? `turno ${pessoa.fixed_shift_code}` : null,
    diasFolga.length ? `folga ${diasFolga.join(" e ")}` : null,
  ].filter(Boolean);
  const mudou = turno !== atual || folga !== folgaAtual || folga2 !== folga2Atual;
  const ativos = turnos.data?.filter((t) => t.is_active || t.id === atual) ?? [];
  return (
    <Secao marca="relogio" titulo="Turno e folga fixos" resumo={partes.length ? partes.join(" · ") : "Sem combinado fixo"}>
      <p className="muted small">
        Para quem tem horário combinado. Ao gerar a escala, a pessoa só recebe este turno (no setor principal) e sempre folga
        neste dia. A outra folga da semana o sistema escolhe, mantendo o mínimo de pessoas em cada setor e o domingo alternado.
        Se houver acordo de duas folgas fixas na semana, preencha também a segunda.
      </p>
      <label>
        Turno fixo
        <select value={turno} disabled={!editar} onChange={(e) => setTurno(e.target.value)}>
          <option value="">Sem turno fixo (o sistema escolhe)</option>
          {ativos.map((t) => (
            <option key={t.id} value={t.id}>{t.code} · {hhmm(t.start_minute)} às {hhmm(t.end_minute)}{t.name ? ` · ${t.name}` : ""}</option>
          ))}
        </select>
      </label>
      <label>
        Folga fixa
        <select value={folga} disabled={!editar} onChange={(e) => setFolga(e.target.value)}>
          <option value="">Sem folga fixa (o sistema escolhe)</option>
          {DIA_LONGO.map((d, i) => <option key={i} value={i}>{d}</option>)}
        </select>
      </label>
      {(folga !== "" || folga2 !== "") && (
        <label>
          Segunda folga fixa
          <select value={folga2} disabled={!editar} onChange={(e) => setFolga2(e.target.value)}>
            <option value="">Sem segunda folga fixa (o sistema escolhe)</option>
            {DIA_LONGO.map((d, i) => <option key={i} value={i} disabled={String(i) === folga}>{d}</option>)}
          </select>
        </label>
      )}
      {acao.erro && <ErrorBox message={acao.erro} />}
      {editar && (
        <button className="primary" disabled={acao.ocupado || !mudou} onClick={() => void acao.rodar(async () => {
          await api(`/workforce/employees/${pessoa.id}`, {
            method: "PATCH", body: { fixed_shift_id: turno || null, fixed_day_off: folga === "" ? null : Number(folga),
              fixed_day_off_2: folga2 === "" || folga2 === folga ? null : Number(folga2) },
          });
          await aoSalvar();
        })}>Salvar combinado</button>
      )}
    </Secao>
  );
}

const dias = (n: number) => `${n} ${n === 1 ? "dia" : "dias"}`;

/** Férias, férias adiantadas e afastamentos: a pessoa sai da escala nesses dias e o ponto não cobra. Nada é apagado. */
function FeriasAfastamentos({ pessoa }: { pessoa: Pessoa }) {
  const user = useUser();
  const editar = podeEditarEscalas(user);
  const dados = useLoad(() => api<Afastamentos>(`/workforce/employees/${pessoa.id}/leaves`), [pessoa.id]);
  const acao = useAcao();
  const [novo, setNovo] = useState(false);
  const [chave, setChave] = useState(newClientKey);
  const [tipo, setTipo] = useState<TipoAfastamento>("ferias");
  const [inicio, setInicio] = useState("");
  const [fim, setFim] = useState("");
  const [descontar, setDescontar] = useState("0");
  const [obs, setObs] = useState("");
  const [avisos, setAvisos] = useState<string[]>([]);
  const [cancelando, setCancelando] = useState<string | null>(null);
  const [motivo, setMotivo] = useState("");

  const d = dados.data;
  const pendentes = d?.advance_days_pending ?? 0;
  const ativos = d?.leaves.filter((l) => !l.cancelled_at) ?? [];
  const resumo = !d ? undefined
    : pendentes ? `${dias(pendentes)} adiantado(s) a descontar`
    : ativos.length ? `${ativos.length} lançamento(s)` : "Nenhum lançamento";
  const total = inicio && fim && fim >= inicio ? Math.round((Date.parse(fim) - Date.parse(inicio)) / 86400000) + 1 : 0;

  function abrir() {
    setNovo(true); setChave(newClientKey()); setTipo("ferias"); setInicio(""); setFim(""); setObs("");
    setDescontar(String(pendentes));
  }

  return (
    <Secao marca="bandeira" titulo="Férias e afastamentos" resumo={resumo}>
      <p className="muted small">
        Nos dias lançados a pessoa fica fora da escala: o gerador não a escala e o ponto não cobra marcação.
        Férias adiantadas (antes de completar o período) ficam guardadas como dias a descontar das próximas férias.
      </p>
      <Loaded state={dados}>
        {(v) => (
          <>
            {v.advance_days_taken > 0 && (
              <div className={pendentes ? "notice warn" : "notice"}>
                Férias adiantadas: {dias(v.advance_days_taken)} tirados, {dias(v.advance_days_deducted)} já descontados
                {pendentes ? `, faltam ${dias(pendentes)} para descontar nas próximas férias.` : ". Nada pendente."}
              </div>
            )}
            {avisos.map((a, n) => <div key={n} className="notice warn">{a}</div>)}
            {v.leaves.length > 0 && (
              <ul className="plain">
                {v.leaves.map((l) => (
                  <li key={l.id} className="item">
                    <span className="item__nome">
                      <span className={l.cancelled_at ? "riscado muted" : undefined}>
                        {afastamento(l.kind).nome} · {dataBR(l.starts_on)} a {dataBR(l.ends_on)} · {dias(l.days)}
                      </span>
                      <small>
                        {l.advance_days_deducted ? `Desconta ${dias(l.advance_days_deducted)} adiantado(s). ` : ""}
                        {l.note ? `${l.note}. ` : ""}
                        {l.cancelled_at ? `Cancelado: ${l.cancel_reason}` : ""}
                      </small>
                    </span>
                    {editar && !l.cancelled_at && cancelando !== l.id && (
                      <button className="pequeno danger-text" onClick={() => { setCancelando(l.id); setMotivo(""); }}>Cancelar</button>
                    )}
                    {cancelando === l.id && (
                      <form className="stack" onSubmit={(e: FormEvent) => {
                        e.preventDefault();
                        void acao.rodar(async () => {
                          await api(`/workforce/leaves/${l.id}/cancel`, { method: "POST", body: { reason: motivo } });
                          setCancelando(null); setAvisos([]);
                          await dados.reload();
                        });
                      }}>
                        <label>
                          Motivo do cancelamento
                          <input required minLength={3} maxLength={300} value={motivo} onChange={(e) => setMotivo(e.target.value)}
                            placeholder="Ex.: viagem adiada" />
                        </label>
                        <div className="row">
                          <button className="voltar" type="button" onClick={() => setCancelando(null)}><span aria-hidden>←</span> Voltar</button>
                          <button className="danger grow" disabled={acao.ocupado}>Confirmar cancelamento</button>
                        </div>
                      </form>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </Loaded>
      {acao.erro && <ErrorBox message={acao.erro} />}
      {editar && !novo && <div className="acoes"><button onClick={abrir}>+ Lançar férias ou afastamento</button></div>}
      {novo && (
        <form className="stack" onSubmit={(e: FormEvent) => {
          e.preventDefault();
          void acao.rodar(async () => {
            const r = await api<Afastamentos>(`/workforce/employees/${pessoa.id}/leaves`, {
              method: "POST",
              body: {
                client_request_id: chave, kind: tipo, starts_on: inicio, ends_on: fim, note: obs.trim() || null,
                advance_days_deducted: tipo === "ferias" ? Number(descontar) || 0 : 0,
              },
            });
            setNovo(false); setAvisos(r.warnings);
            await dados.reload();
          });
        }}>
          <h3>Lançar férias ou afastamento</h3>
          <label>
            Tipo
            <select value={tipo} onChange={(e) => setTipo(e.target.value as TipoAfastamento)}>
              {(Object.keys(AFASTAMENTO) as TipoAfastamento[]).map((k) => <option key={k} value={k}>{AFASTAMENTO[k].nome}</option>)}
            </select>
          </label>
          {tipo === "ferias_adiantadas" && (
            <p className="muted small">
              Para quem ainda não tem direito às férias e vai tirar alguns dias agora. Os dias ficam anotados e são descontados
              quando a pessoa tirar as férias.
            </p>
          )}
          <div className="row">
            <label className="grow">
              Primeiro dia
              <input type="date" required value={inicio} onChange={(e) => { setInicio(e.target.value); if (!fim || fim < e.target.value) setFim(e.target.value); }} />
            </label>
            <label className="grow">
              Último dia
              <input type="date" required min={inicio || undefined} value={fim} onChange={(e) => setFim(e.target.value)} />
            </label>
          </div>
          {total > 0 && <p className="small">São {dias(total)}, contando o primeiro e o último.</p>}
          {tipo === "ferias" && pendentes > 0 && (
            <label>
              Descontar dias adiantados (tem {dias(pendentes)} a descontar)
              <input type="number" min={0} max={pendentes} value={descontar} onChange={(e) => setDescontar(e.target.value)} />
            </label>
          )}
          <label>
            Observação (opcional)
            <input maxLength={300} value={obs} onChange={(e) => setObs(e.target.value)} placeholder="Ex.: viagem" />
          </label>
          <p className="muted small">Não escreva diagnóstico nem CID: basta o tipo e as datas.</p>
          <div className="row">
            <button className="voltar" type="button" onClick={() => setNovo(false)}><span aria-hidden>←</span> Voltar</button>
            <button className="primary grow" disabled={acao.ocupado}>Salvar</button>
          </div>
        </form>
      )}
    </Secao>
  );
}

interface LoginLigavel {
  id: string; full_name: string; email: string | null; username?: string | null; role: string; linked_employee: string | null;
}

/** Acesso ao app pela ficha: o gerente, o DP ou o admin cria o login de Funcionário (matrícula e senha), troca a senha
 * e bloqueia. Administrador e DP também podem ligar um login que já existe (ex.: gerente que também está na escala). */
function AcessoApp({ pessoa, aoSalvar }: { pessoa: Pessoa; aoSalvar: () => Promise<void> }) {
  const user = useUser();
  const acesso = pessoa.access ?? null;
  if (!podeEditarEscalas(user)) return null;
  const resumo = acesso
    ? `Entra com ${comoEntra(acesso)}${acesso.is_active ? "" : " · bloqueado"}`
    : "Sem acesso ao app";
  return (
    <Secao marca="usuarios" titulo="Acesso ao app" resumo={resumo}>
      <p className="muted small">
        Com acesso, a pessoa vê a própria escala, marca o ponto e vê o próprio espelho no celular. Não vê dados de outras pessoas.
      </p>
      {acesso ? (
        <AcessoExistente pessoa={pessoa} acesso={acesso} aoSalvar={aoSalvar} />
      ) : pessoa.is_active ? (
        <CriarAcesso pessoa={pessoa} aoSalvar={aoSalvar} />
      ) : (
        <p className="muted">Pessoa desligada: não recebe acesso.</p>
      )}
      {gerePessoal(user) && <LigarLogin pessoa={pessoa} aoSalvar={aoSalvar} />}
    </Secao>
  );
}

function CampoSenha({ valor, mudar }: { valor: string; mudar: (v: string) => void }) {
  return (
    <>
      <label>
        Senha (12 caracteres ou mais)
        <input type="text" autoComplete="new-password" autoCapitalize="none" spellCheck={false} minLength={12} maxLength={256}
          required value={valor} onChange={(e) => mudar(e.target.value)} />
      </label>
      <button type="button" className="botao pequeno" onClick={() => mudar(gerarSenha())}>Gerar senha</button>
      <p className="muted small">Anote a senha e entregue só para a pessoa. Ela não aparece de novo depois de salvar.</p>
    </>
  );
}

function CriarAcesso({ pessoa, aoSalvar }: { pessoa: Pessoa; aoSalvar: () => Promise<void> }) {
  const acao = useAcao();
  const [matricula, setMatricula] = useState(pessoa.payroll_code ?? "");
  const [senha, setSenha] = useState("");
  const fixa = !!pessoa.payroll_code;
  function enviar(e: FormEvent) {
    e.preventDefault();
    void acao.rodar(async () => {
      await api(`/workforce/employees/${pessoa.id}/access`, { method: "POST", body: { username: matricula.trim(), password: senha } });
      setSenha("");
      await aoSalvar();
    });
  }
  return (
    <form onSubmit={enviar}>
      <label>
        Matrícula (código na folha)
        <input inputMode="text" autoCapitalize="characters" maxLength={10} pattern="[0-9A-Za-z]+" required readOnly={fixa}
          value={matricula} onChange={(e) => setMatricula(e.target.value)} />
      </label>
      <p className="muted small">
        {fixa ? "É a matrícula da ficha. A pessoa digita ela no lugar do e-mail." : "Sem código na folha: o que for digitado aqui fica gravado na ficha."}
      </p>
      <CampoSenha valor={senha} mudar={setSenha} />
      {acao.erro && <ErrorBox message={acao.erro} />}
      <button className="primary" disabled={acao.ocupado || senha.length < 12 || !matricula.trim()}>Criar acesso</button>
    </form>
  );
}

function AcessoExistente({ pessoa, acesso, aoSalvar }: { pessoa: Pessoa; acesso: AcessoPessoa; aoSalvar: () => Promise<void> }) {
  const acao = useAcao();
  const [trocando, setTrocando] = useState(false);
  const [senha, setSenha] = useState("");
  const funcionario = acesso.role === "employee";
  const muda = (body: { password?: string; is_active?: boolean }) =>
    acao.rodar(async () => {
      await api(`/workforce/employees/${pessoa.id}/access`, { method: "PATCH", body });
      setTrocando(false);
      setSenha("");
      await aoSalvar();
    });
  return (
    <>
      <p>
        Entra com <strong>{comoEntra(acesso)}</strong>{acesso.is_active ? "." : ". O acesso está bloqueado."}
      </p>
      {!funcionario && <p className="muted small">Este login não é de funcionário: senha e bloqueio mudam em Configuração, Usuários.</p>}
      {acao.erro && <ErrorBox message={acao.erro} />}
      {funcionario && !trocando && (
        <div className="row">
          <button className="botao pequeno" onClick={() => setTrocando(true)}>Nova senha</button>
          <button className="botao pequeno" disabled={acao.ocupado} onClick={() => void muda({ is_active: !acesso.is_active })}>
            {acesso.is_active ? "Bloquear acesso" : "Liberar acesso"}
          </button>
        </div>
      )}
      {funcionario && trocando && (
        <form onSubmit={(e) => { e.preventDefault(); void muda({ password: senha }); }}>
          <CampoSenha valor={senha} mudar={setSenha} />
          <p className="muted small">Ao salvar, a pessoa sai do app nos aparelhos em que estava e entra com a senha nova.</p>
          <div className="row">
            <button className="voltar" type="button" onClick={() => setTrocando(false)}><span aria-hidden>←</span> Voltar</button>
            <button className="primary grow" disabled={acao.ocupado || senha.length < 12}>Salvar nova senha</button>
          </div>
        </form>
      )}
    </>
  );
}

/** Ligar um login que já existe em Configuração (administrador e DP). */
function LigarLogin({ pessoa, aoSalvar }: { pessoa: Pessoa; aoSalvar: () => Promise<void> }) {
  const user = useUser();
  const [aberto, setAberto] = useState(false);
  const usuarios = useLoad(() => (aberto ? api<LoginLigavel[]>("/workforce/linkable-users") : Promise.resolve([])), [aberto]);
  const acao = useAcao();
  const [escolhido, setEscolhido] = useState(pessoa.user_id ?? "");
  if (!aberto) {
    return (
      <button type="button" className="link" onClick={() => setAberto(true)}>
        {pessoa.user_id ? "Trocar o login ligado" : "Ligar um login que já existe"}
      </button>
    );
  }
  return (
    <>
      <label>
        Login do app
        <select value={escolhido} onChange={(e) => setEscolhido(e.target.value)}>
          <option value="">Nenhum</option>
          {usuarios.data?.map((u) => (
            <option key={u.id} value={u.id} disabled={!!u.linked_employee && u.id !== pessoa.user_id}>
              {u.full_name} ({comoEntra(u)}){u.linked_employee && u.id !== pessoa.user_id ? ` · já ligado a ${u.linked_employee}` : ""}
            </option>
          ))}
        </select>
      </label>
      {acao.erro && <ErrorBox message={acao.erro} />}
      <div className="row">
        {isAdmin(user) && <Link className="botao pequeno" to="/configuracao">Ir para Configuração</Link>}
        <button className="primary grow" disabled={acao.ocupado || escolhido === (pessoa.user_id ?? "")} onClick={() => void acao.rodar(async () => {
          await api(`/workforce/employees/${pessoa.id}/user`, { method: "PUT", body: { user_id: escolhido || null } });
          setAberto(false);
          await aoSalvar();
        })}>Salvar</button>
      </div>
    </>
  );
}
