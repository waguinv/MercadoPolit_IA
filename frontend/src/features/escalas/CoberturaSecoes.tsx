import { useState, type FormEvent } from "react";

import { ErrorBox, Loaded, Secao, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { useUser } from "../../lib/auth";
import {
  dataBR, DIA_CURTO, diasDaMascara, hhmm, hhmmFim, paraMinutos, podeEditarEscalas,
  type Faixa, type LimiteData, type Setor,
} from "../../lib/escalas";

import { useAcao } from "./comum";

const minutoFim = (t: string) => (t === "24:00" || t === "00:00" ? 1440 : paraMinutos(t));

/** Quantas pessoas cada setor precisa em cada faixa do dia. É a base da conferência de cobertura da grade. */
export function CoberturaSecao({ lojaId }: { lojaId: string }) {
  const user = useUser();
  const faixas = useLoad(() => api<Faixa[]>(`/stores/${lojaId}/workforce/demands`), [lojaId]);
  const setores = useLoad(() => api<Setor[]>(`/stores/${lojaId}/workforce/sectors`), [lojaId]);
  const acao = useAcao();
  const [nova, setNova] = useState(false);
  const nome = (id: string) => setores.data?.find((s) => s.id === id)?.name ?? "Setor";
  const total = faixas.data?.length;
  return (
    <Secao marca="usuarios" titulo="Cobertura mínima"
      resumo={total === undefined ? "Carregando…" : total === 0 ? "Nada cadastrado: a grade não confere cobertura" : `${total} faixa(s)`}>
      <p className="muted small">
        Quantas pessoas cada setor precisa em cada horário. Exemplo: Caixa, todos os dias, das 06:00 às 22:00, mínimo 2.
        Para um dia em que a loja fecha, cadastre a data com mínimo 0.
      </p>
      <Loaded state={faixas}>
        {(lista) => (
          <ul className="plain">
            {lista.map((f) => (
              <li key={f.id} className="item item--linha">
                <span className="item__nome">
                  {nome(f.sector_id)} · mínimo {f.min_people}
                  <small>{f.on_date ? `só em ${dataBR(f.on_date)}` : diasDaMascara(f.weekdays)}, das {hhmm(f.start_minute)} às {hhmmFim(f.end_minute)}</small>
                </span>
                {podeEditarEscalas(user) && (
                  <button className="pequeno danger-text" disabled={acao.ocupado} onClick={() => void acao.rodar(async () => {
                    await api(`/workforce/demands/${f.id}`, { method: "DELETE" });
                    await faixas.reload();
                  })}>Remover</button>
                )}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
      {acao.erro && <ErrorBox message={acao.erro} />}
      {podeEditarEscalas(user) && (nova && setores.data
        ? <NovaFaixa lojaId={lojaId} setores={setores.data.filter((s) => s.is_active)} aoFechar={() => setNova(false)} aoSalvar={faixas.reload} />
        : <button onClick={() => setNova(true)}>+ Nova faixa</button>)}
    </Secao>
  );
}

function NovaFaixa({ lojaId, setores, aoFechar, aoSalvar }: {
  lojaId: string; setores: Setor[]; aoFechar: () => void; aoSalvar: () => Promise<void>;
}) {
  const acao = useAcao();
  const [setor, setSetor] = useState(setores[0]?.id ?? "");
  const [quando, setQuando] = useState<"semana" | "data">("semana");
  const [mascara, setMascara] = useState(127);
  const [data, setData] = useState("");
  const [inicio, setInicio] = useState("06:00");
  const [fim, setFim] = useState("22:00");
  const [minimo, setMinimo] = useState("1");
  if (setores.length === 0) return <p className="notice warn">Cadastre um setor primeiro, na seção Setores.</p>;
  return (
    <form className="stack" onSubmit={(e: FormEvent) => {
      e.preventDefault();
      void acao.rodar(async () => {
        await api(`/stores/${lojaId}/workforce/demands`, {
          method: "POST",
          body: {
            sector_id: setor, weekdays: mascara, on_date: quando === "data" ? data : null,
            start_minute: paraMinutos(inicio), end_minute: minutoFim(fim), min_people: Number(minimo),
          },
        });
        await aoSalvar();
        aoFechar();
      });
    }}>
      <h3>Nova faixa de cobertura</h3>
      <div className="fields">
        <label>
          Setor
          <select value={setor} onChange={(e) => setSetor(e.target.value)}>
            {setores.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </label>
        <label>
          Mínimo de pessoas
          <input type="number" inputMode="numeric" min={0} max={50} required value={minimo} onChange={(e) => setMinimo(e.target.value)} />
        </label>
        <label>
          Das
          <input type="time" required value={inicio} onChange={(e) => setInicio(e.target.value)} />
        </label>
        <label>
          Até (24:00 = fim do dia)
          <input required pattern="\d{2}:\d{2}" placeholder="22:00" value={fim} onChange={(e) => setFim(e.target.value)} />
        </label>
      </div>
      <fieldset className="choice">
        <legend>Vale em</legend>
        <label className="check"><input type="radio" checked={quando === "semana"} onChange={() => setQuando("semana")} /> Dias da semana</label>
        <label className="check"><input type="radio" checked={quando === "data"} onChange={() => setQuando("data")} /> Uma data só (substitui os dias da semana)</label>
      </fieldset>
      {quando === "semana" ? (
        <div className="chips" role="group" aria-label="Dias da semana">
          {DIA_CURTO.map((d, i) => (
            <button key={d} type="button" className="chip" aria-pressed={!!(mascara & (1 << i))}
              onClick={() => setMascara(mascara ^ (1 << i))}>{d}</button>
          ))}
        </div>
      ) : (
        <label>
          Data
          <input type="date" required value={data} onChange={(e) => setData(e.target.value)} />
        </label>
      )}
      {acao.erro && <ErrorBox message={acao.erro} />}
      <div className="row">
        <button className="voltar" type="button" onClick={aoFechar}><span aria-hidden>←</span> Voltar</button>
        <button className="primary grow" disabled={acao.ocupado || minutoFim(fim) === null || paraMinutos(inicio) === null}>Salvar faixa</button>
      </div>
    </form>
  );
}

/** Datas com horário máximo de saída (ex.: 24 e 31/12), com a fonte da regra. */
export function LimitesSecao({ lojaId }: { lojaId: string }) {
  const user = useUser();
  const limites = useLoad(() => api<LimiteData[]>(`/stores/${lojaId}/workforce/day-limits`), [lojaId]);
  const acao = useAcao();
  const [dia, setDia] = useState("");
  const [ate, setAte] = useState("21:00");
  const [motivo, setMotivo] = useState("");
  const total = limites.data?.length;
  return (
    <Secao marca="sino" titulo="Saída antecipada em datas"
      resumo={total === undefined ? "Carregando…" : total === 0 ? "Nenhuma data" : `${total} data(s)`}>
      <p className="muted small">Datas em que ninguém pode sair depois de um horário, com a fonte (ex.: cláusula da convenção). A grade bloqueia turno que passe disso.</p>
      <Loaded state={limites}>
        {(lista) => (
          <ul className="plain">
            {lista.map((l) => (
              <li key={l.id} className="item item--linha">
                <span className="item__nome">{dataBR(l.day)} · saída até {hhmmFim(l.latest_end_minute)}<small>{l.reason}</small></span>
                {podeEditarEscalas(user) && (
                  <button className="pequeno danger-text" disabled={acao.ocupado} onClick={() => void acao.rodar(async () => {
                    await api(`/workforce/day-limits/${l.id}`, { method: "DELETE" });
                    await limites.reload();
                  })}>Remover</button>
                )}
              </li>
            ))}
          </ul>
        )}
      </Loaded>
      {acao.erro && <ErrorBox message={acao.erro} />}
      {podeEditarEscalas(user) && (
        <form className="stack" onSubmit={(e: FormEvent) => {
          e.preventDefault();
          void acao.rodar(async () => {
            await api(`/stores/${lojaId}/workforce/day-limits`, {
              method: "POST", body: { day: dia, latest_end_minute: minutoFim(ate), reason: motivo },
            });
            setDia("");
            setMotivo("");
            await limites.reload();
          });
        }}>
          <div className="fields">
            <label>
              Data
              <input type="date" required value={dia} onChange={(e) => setDia(e.target.value)} />
            </label>
            <label>
              Saída até
              <input type="time" required value={ate} onChange={(e) => setAte(e.target.value)} />
            </label>
          </div>
          <label>
            Fonte
            <input required minLength={3} maxLength={200} placeholder="Convenção coletiva, cláusula…" value={motivo} onChange={(e) => setMotivo(e.target.value)} />
          </label>
          <button className="primary" disabled={acao.ocupado}>Adicionar data</button>
        </form>
      )}
    </Secao>
  );
}
