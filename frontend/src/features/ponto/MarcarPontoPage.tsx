import { useRef, useState } from "react";
import { Link } from "react-router-dom";

import { EmptyState, ErrorBox, Loaded, Shell, useLoad } from "../../components/ui";
import { api, errorMessage } from "../../lib/api";
import { gerePessoal, useUser } from "../../lib/auth";
import { newClientKey } from "../../lib/countQueue";
import { dataBR, duracao, hhmm } from "../../lib/escalas";
import { AVISO_PONTO, horaJornada, ROTULO_LOCAL, ROTULO_MARCACAO, type Marcacao, type MeuDia, type TipoMarcacao } from "../../lib/ponto";

/** Posição do celular, se a pessoa permitir; sem permissão ou sem sinal, segue sem ela (o servidor sinaliza). */
function posicao(): Promise<{ latitude: number; longitude: number } | null> {
  if (!("geolocation" in navigator)) return Promise.resolve(null);
  return new Promise((ok) => {
    navigator.geolocation.getCurrentPosition(
      (p) => ok({ latitude: p.coords.latitude, longitude: p.coords.longitude }),
      () => ok(null),
      { enableHighAccuracy: true, timeout: 8000, maximumAge: 60000 },
    );
  });
}

/** PON-01: a própria pessoa marca o ponto no celular, com a hora do servidor. */
export function MarcarPontoPage() {
  const user = useUser();
  const dia = useLoad(() => api<MeuDia>("/workforce/me/punch-day"), []);
  return (
    <Shell title="Marcar ponto" subtitle="Entrada, intervalo e saída" back="/" icon="escalas">
      <Loaded state={dia}>
        {(d) => !d.linked ? (
          <>
            <EmptyState icon="escalas" title="Seu usuário não está ligado a uma pessoa da equipe."
              text="O DP ou o administrador liga o seu usuário à sua ficha na equipe; depois disso você marca o ponto aqui." />
            {gerePessoal(user) && <Link className="botao primary" to="/escalas/equipe">Ir para Equipe</Link>}
          </>
        ) : <Conteudo d={d} recarregar={dia.reload} />}
      </Loaded>
      <p className="muted small">{AVISO_PONTO}</p>
    </Shell>
  );
}

function Conteudo({ d, recarregar }: { d: MeuDia; recarregar: () => Promise<void> }) {
  const [localizacao, setLocalizacao] = useState(d.store_has_location);
  const [ocupado, setOcupado] = useState<TipoMarcacao | null>(null);
  const [erro, setErro] = useState<string | null>(null);
  const [feito, setFeito] = useState<Marcacao | null>(null);
  // O mesmo pedido é reenviado se a internet cair no meio: o servidor não duplica a marcação.
  const pedidos = useRef<Partial<Record<TipoMarcacao, string>>>({});

  async function marcar(kind: TipoMarcacao) {
    setErro(null);
    setFeito(null);
    if (!navigator.onLine) {
      setErro("Sem internet: a marcação não foi feita. Tente de novo quando a conexão voltar.");
      return;
    }
    setOcupado(kind);
    try {
      pedidos.current[kind] ??= newClientKey();
      const pos = localizacao ? await posicao() : null;
      const m = await api<Marcacao>("/workforce/me/punches", {
        method: "POST", body: { kind, client_request_id: pedidos.current[kind], ...(pos ?? {}) },
      });
      delete pedidos.current[kind];
      setFeito(m);
      await recarregar();
    } catch (e) {
      setErro(`A marcação não foi feita: ${errorMessage(e)}`);
    } finally {
      setOcupado(null);
    }
  }

  const e = d.expected;
  return (
    <>
      <section className="card stack-tight">
        <strong className="break">{d.full_name} · {d.store_name}</strong>
        <span>Jornada de {dataBR(d.journey_day)}{d.now_minute !== null ? ` · hora do servidor ao abrir: ${horaJornada(d.now_minute)}` : ""}</span>
        {e ? (
          <span>Turno {e.shift_code}: <strong>{hhmm(e.start_minute)} às {hhmm(e.end_minute)}</strong>
            {e.break_minutes ? ` · intervalo de ${duracao(e.break_minutes)}` : ""}{e.sector_name ? ` · ${e.sector_name}` : ""}</span>
        ) : (
          <span className="muted">{d.day_off ? "Hoje é sua folga na escala publicada." : "Sem turno na escala publicada para hoje."}</span>
        )}
      </section>

      {feito && (
        <p className="notice ok" role="status">
          {ROTULO_MARCACAO[feito.kind]} marcada às {horaJornada(feito.minute)} ({ROTULO_LOCAL[feito.location_status]}).
        </p>
      )}
      {erro && <ErrorBox message={erro} />}

      <section className="card stack">
        {d.allowed.length === 0 && <p className="muted">Nenhuma marcação disponível agora.</p>}
        {d.allowed.map((k, i) => (
          <button key={k} className={i === 0 ? "primary block" : "block"} disabled={ocupado !== null} onClick={() => void marcar(k)}>
            {ocupado === k ? "Marcando…" : `Marcar ${ROTULO_MARCACAO[k].toLowerCase()}`}
          </button>
        ))}
        {d.store_has_location && (
          <label className="check">
            <input type="checkbox" checked={localizacao} onChange={(ev) => setLocalizacao(ev.target.checked)} />
            Enviar minha localização (só a distância até a loja fica guardada)
          </label>
        )}
        <p className="muted small">A hora que vale é a do servidor, não a do celular. Sem internet, a marcação não é feita.</p>
      </section>

      <section className="card">
        <strong>Marcações desta jornada</strong>
        {d.punches.length === 0 ? <p className="muted">Nenhuma ainda.</p> : (
          <ul className="plain minha-escala">
            {d.punches.map((p) => (
              <li key={p.id}>
                <span>{ROTULO_MARCACAO[p.kind]}</span>
                <span>{horaJornada(p.minute)} · {ROTULO_LOCAL[p.location_status]}</span>
              </li>
            ))}
          </ul>
        )}
        <p className="muted small">Marcou errado ou esqueceu? Peça o ajuste: o gestor ou o DP decide, sem apagar a sua marcação.</p>
        <div className="row">
          <Link to="/ponto/ajustes">Pedir ajuste</Link>
          <Link to="/ponto/espelho">Ver meu espelho do mês</Link>
        </div>
      </section>
    </>
  );
}
