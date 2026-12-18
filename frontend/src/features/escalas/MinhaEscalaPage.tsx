import { Link } from "react-router-dom";

import { EmptyState, Loaded, Shell, useLoad } from "../../components/ui";
import { api } from "../../lib/api";
import { gerePessoal, useUser } from "../../lib/auth";
import { dataBR, DIA_LONGO, hhmm, type MinhaEscala } from "../../lib/escalas";

/** ESC-06: a própria escala publicada, no celular. */
export function MinhaEscalaPage() {
  const user = useUser();
  const dados = useLoad(() => api<MinhaEscala>("/workforce/me/schedule"), []);
  return (
    <Shell title="Minha escala" subtitle="Seus turnos e folgas publicados" back="/" icon="escalas">
      <Loaded state={dados}>
        {(m) => !m.linked ? (
          <>
            <EmptyState icon="escalas" title="Seu usuário não está ligado a uma pessoa da equipe."
              text="O DP ou o administrador liga o seu usuário à sua ficha na equipe; depois disso a sua escala aparece aqui." />
            {gerePessoal(user) && <Link className="botao primary" to="/escalas/equipe">Ir para Equipe</Link>}
          </>
        ) : m.days.length === 0 ? (
          <EmptyState icon="escalas" title="Nenhuma escala publicada para você nas próximas semanas." />
        ) : (
          <section className="card">
            <strong>{m.full_name} · {m.store_name}</strong>
            <ul className="plain minha-escala">
              {m.days.map((d) => (
                <li key={d.day} className={d.day === m.today ? "hoje" : d.day < (m.today ?? "") ? "passado" : undefined}>
                  <span>{d.day === m.today ? "Hoje, " : ""}{DIA_LONGO[d.weekday]} {dataBR(d.day)}</span>
                  <span>
                    {d.kind === "compensa" ? "Folga do feriado" : d.kind === "folga" ? "Folga" : (
                      <>
                        {d.shift_code} · {hhmm(d.start_minute ?? 0)} às {hhmm(d.end_minute ?? 0)}
                        {d.break_minutes ? ` · intervalo ${d.break_minutes} min` : ""}
                        {d.sector_name ? ` · ${d.sector_name}` : ""}
                      </>
                    )}
                  </span>
                </li>
              ))}
            </ul>
            <p className="muted small">Escala publicada (revisão {Math.max(...m.days.map((d) => d.revision))}). Controle interno: não substitui o ponto oficial.</p>
          </section>
        )}
      </Loaded>
    </Shell>
  );
}
