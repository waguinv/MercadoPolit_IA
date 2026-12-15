import { duracao, REGIME } from "../../lib/escalas";

export interface VinculoForm { inicio: string; regime: string; horasSemana: string; intervalo: string; obs: string }

export const vinculoVazio = (): VinculoForm => ({ inicio: "", regime: "5x2", horasSemana: "44", intervalo: "60", obs: "" });

/** "44" ou "44:00" ou "36,5" → minutos */
export function horasParaMinutos(texto: string): number {
  const t = texto.trim();
  const hm = /^(\d{1,2}):(\d{2})$/.exec(t);
  if (hm) return Number(hm[1]) * 60 + Number(hm[2]);
  return Math.round(Number(t.replace(",", ".")) * 60);
}

export const vinculoParaApi = (v: VinculoForm) => ({
  starts_on: v.inicio, regime: v.regime, weekly_minutes: horasParaMinutos(v.horasSemana),
  daily_break_minutes: Number(v.intervalo), note: v.obs || null,
});

/** Campos do vínculo: data de início, regime, carga semanal e intervalo diário. */
export function VinculoCampos({ valor, mudar }: { valor: VinculoForm; mudar: (v: VinculoForm) => void }) {
  const set = (k: keyof VinculoForm) => (e: { target: { value: string } }) => mudar({ ...valor, [k]: e.target.value });
  const semana = horasParaMinutos(valor.horasSemana);
  const dias = valor.regime === "6x1" ? 6 : 5;
  const porDia = Number.isFinite(semana) && semana > 0 ? Math.floor(semana / dias) : null;
  return (
    <>
      <div className="fields">
        <label>
          Vale a partir de
          <input type="date" required value={valor.inicio} onChange={set("inicio")} />
        </label>
        <label>
          Regime
          <select value={valor.regime} onChange={set("regime")}>
            {Object.entries(REGIME).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </label>
        <label>
          Horas por semana
          <input required inputMode="decimal" pattern="\d{1,2}([.,]\d+|:\d{2})?" value={valor.horasSemana} onChange={set("horasSemana")} />
        </label>
        <label>
          Intervalo por dia (min)
          <input type="number" inputMode="numeric" required min={0} max={600} value={valor.intervalo} onChange={set("intervalo")} />
        </label>
      </div>
      {porDia !== null && <p className="muted small">Dá {duracao(porDia)} de trabalho por dia, em {dias} dias.</p>}
      <label>
        Observação (opcional)
        <input maxLength={300} placeholder="Ex.: acordo de compensação assinado" value={valor.obs} onChange={set("obs")} />
      </label>
    </>
  );
}
