import { describe, expect, it } from "vitest";

import { DECISOES, horaJornada, horas, mesAnterior, minutoDe, somaDias, valorIndicador } from "./ponto";

describe("ponto", () => {
  it("lê horário digitado e recusa o que não é hora", () => {
    expect(minutoDe("06:30")).toBe(390);
    expect(minutoDe(" 6:05 ")).toBe(365);
    expect(minutoDe("24:00")).toBeNull();
    expect(minutoDe("06:60")).toBeNull();
    expect(minutoDe("")).toBeNull();
  });

  it("mostra a saída depois da meia-noite como do dia seguinte", () => {
    expect(horaJornada(1320)).toBe("22:00");
    expect(horaJornada(1450)).toBe("00:10 (dia seguinte)");
  });

  it("soma dias atravessando mês e ano", () => {
    expect(somaDias("2026-12-31", 1)).toBe("2027-01-01");
    expect(somaDias("2027-01-01", -6)).toBe("2026-12-26");
  });

  it("mostra horas como a contabilidade lança e Sem dados sem base", () => {
    expect(horas(0)).toBe("0:00");
    expect(horas(152)).toBe("2:32");
    expect(horas(-45)).toBe("-0:45");
    expect(mesAnterior("2027-01")).toBe("2026-12");
    expect(valorIndicador({ value: null, numerator: 0, denominator: 0, formula: "" })).toBe("Sem dados");
  });

  it("entrada pendente nunca vira falta sozinha: a primeira opção é falta em análise", () => {
    expect(DECISOES.sem_entrada[0].kind).toBe("falta_em_analise");
    expect(DECISOES.sem_entrada.map((d) => d.kind)).toContain("sem_ocorrencia");
  });
});
