import { useParams, useSearchParams } from "react-router-dom";

import { Loaded, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { dataBR, DIA_CURTO, hhmm, type Mural } from "../../lib/escalas";

/** ESC-07: mural A4 por setor. Só nome, turnos e folgas; rascunho marcado em destaque. */
export function MuralPage() {
  const { scheduleId } = useParams();
  const [busca] = useSearchParams();
  const versao = busca.get("versao");
  const mural = useLoad(
    () => api<Mural>(`/workforce/schedules/${scheduleId}/mural${versao ? `?versao=${encodeURIComponent(versao)}` : ""}`),
    [scheduleId, versao],
  );
  return (
    <Shell title="Mural da escala" subtitle="Para imprimir ou afixar" back={`/escalas/periodos/${scheduleId}`} icon="escalas">
      <Loaded state={mural}>
        {(m) => (
          <>
            <div className="row nao-imprimir">
              <button className="primary grow" onClick={() => window.print()}>Imprimir (A4 deitado)</button>
            </div>
            <article className="card mural">
              <div className="mural__cabeca">
                <h2>{m.store_name} · Escala de {dataBR(m.starts_on)} a {dataBR(m.ends_on)}</h2>
                {m.draft
                  ? <span className="mural__rascunho">RASCUNHO: NÃO VALE COMO ESCALA</span>
                  : <span>Revisão {m.revision} · publicada em {new Date(m.published_at!).toLocaleDateString("pt-BR")}</span>}
              </div>
              {m.sectors.map((s) => (
                <table key={s.id}>
                  <thead>
                    <tr>
                      <th>{s.name}</th>
                      {m.days.map((d) => (
                        <th key={d.day} className={d.holiday ? "feriado-col" : d.weekday === 6 ? "dom" : undefined}>
                          {DIA_CURTO[d.weekday]}<br />{d.day.slice(8, 10)}{d.holiday ? "*" : ""}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {s.people.map((p) => (
                      <tr key={p.name}>
                        <td>{p.name}</td>
                        {m.days.map((d) => (
                          <td key={d.day} className={d.holiday ? "feriado-col" : d.weekday === 6 ? "dom" : undefined}>{p.cells[d.day] ?? ""}</td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              ))}
              <p className="mural__legenda">
                <strong>Legenda:</strong>{" "}
                {m.legend.map((t) => `${t.code} = ${hhmm(t.start_minute)} às ${hhmm(t.end_minute)} (intervalo ${t.break_minutes} min)`).join(" · ")}
                {" · FG = folga · FER = feriado sem trabalho · FF = folga do feriado · * = feriado · código com setor (ex.: A Pad) = turno em outro setor"}
              </p>
            </article>
          </>
        )}
      </Loaded>
    </Shell>
  );
}
