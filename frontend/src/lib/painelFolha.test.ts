import { describe, expect, it } from "vitest";

import { podeIrPara, rotaDoCaminho, somaLojas, ultimoDiaDoMes, valorMedida, type LojaFolha, type TotaisFolha } from "./contabilidade";

const zero: TotaisFolha = {
  people: 0, planned_minutes: 0, worked_minutes: 0, extra_minutes: 0, special_minutes: 0, night_minutes: 0,
  night_reduced_minutes: 0, balance_minutes: 0, faltas_injustificadas: 0, faltas_justificadas: 0, faltas_em_analise: 0,
  atrasos: 0, pending_days: 0, people_pending: 0,
};
const loja = (nome: string, meses: [string, "fechado" | "aberto", TotaisFolha | null][]): LojaFolha => ({
  store_id: nome, store_name: nome, adjustments_pending: 0,
  current: { month: meses[meses.length - 1][0], state: meses[meses.length - 1][1], version: null, totals: meses[meses.length - 1][2] },
  trend: meses.map(([month, state, totals]) => ({ month, state, version: null, totals })),
});

describe("indicadores da folha (etapa 7.3)", () => {
  it("soma as lojas só nos meses em que todas têm número", () => {
    const a = loja("A", [["2026-11", "fechado", { ...zero, extra_minutes: 60 }], ["2026-12", "aberto", { ...zero, extra_minutes: 30 }]]);
    const b = loja("B", [["2026-11", "aberto", null], ["2026-12", "fechado", { ...zero, extra_minutes: 15 }]]);
    const s = somaLojas([a, b]);
    expect(s[0].totals).toBeNull();
    expect(s[1].totals?.extra_minutes).toBe(45);
    expect(s[1].state).toBe("aberto");
  });

  it("faltas somam os três tipos e o caminho leva às ocorrências do mês", () => {
    expect(valorMedida({ ...zero, faltas_injustificadas: 1, faltas_justificadas: 2, faltas_em_analise: 3 }, "faltas")).toBe(6);
    expect(ultimoDiaDoMes("2027-02")).toBe("2027-02-28");
    expect(rotaDoCaminho({ texto: "Ir", destino: "ponto_ocorrencias" }, "2026-12"))
      .toBe("/escalas/ocorrencias?inicio=2026-12-01&fim=2026-12-31");
  });
});

describe("caminhos por perfil", () => {
  const u = (role: string) => ({ role }) as unknown as Parameters<typeof podeIrPara>[0];
  it("só mostra o botão a quem abre a tela de destino", () => {
    expect(podeIrPara(u("admin"), { texto: "x", destino: "config_contabilidade" })).toBe(true);
    expect(podeIrPara(u("manager"), { texto: "x", destino: "config_contabilidade" })).toBe(false);
    expect(podeIrPara(u("hr"), { texto: "x", destino: "ponto_ocorrencias" })).toBe(true);
    expect(podeIrPara(u("accountant"), { texto: "x", destino: "ponto_fechamento" })).toBe(false);
  });
});
