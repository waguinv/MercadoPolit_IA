import { describe, expect, it } from "vitest";

import { horasParaMinutos } from "../features/escalas/vinculo";

import { dataBR, diasDaMascara, duracao, escalaEditavel, hhmm, hhmmFim, paraMinutos, valorRegra } from "./escalas";
import { telaDoEndereco } from "./telas";

describe("horários da escala", () => {
  it("converte minutos em hora e hora em minutos", () => {
    expect(hhmm(948)).toBe("15:48");
    expect(hhmm(1440 + 60)).toBe("01:00");
    expect(paraMinutos("06:00")).toBe(360);
    expect(paraMinutos("24:00")).toBeNull();
    expect(paraMinutos("6h")).toBeNull();
  });

  it("mostra duração do jeito que se fala", () => {
    expect(duracao(528)).toBe("8h48");
    expect(duracao(60)).toBe("1h");
    expect(duracao(45)).toBe("45 min");
  });

  it("aceita carga semanal em horas, decimal ou hh:mm", () => {
    expect(horasParaMinutos("44")).toBe(2640);
    expect(horasParaMinutos("36,5")).toBe(2190);
    expect(horasParaMinutos("42:30")).toBe(2550);
  });

  it("mostra valor de regra e data sem fuso", () => {
    expect(valorRegra({ kind: "minutes", value: 660 })).toBe("11h");
    expect(valorRegra({ kind: "bool", value: true })).toBe("Sim");
    expect(dataBR("2026-12-16")).toBe("16/12/2026");
  });

  it("só rascunho e correção podem ser editados", () => {
    expect(escalaEditavel("rascunho")).toBe(true);
    expect(escalaEditavel("em_correcao")).toBe(true);
    expect(escalaEditavel("publicada")).toBe(false);
  });

  it("faixas de cobertura em texto", () => {
    expect(diasDaMascara(127)).toBe("todos os dias");
    expect(diasDaMascara(31)).toBe("seg a sex");
    expect(diasDaMascara(1 | 64)).toBe("seg, dom");
    expect(hhmmFim(1440)).toBe("24:00");
  });

  it("telas do módulo têm código, sem confundir a lista com a pessoa", () => {
    expect(telaDoEndereco("/escalas")?.codigo).toBe("ESC-01");
    expect(telaDoEndereco("/escalas/regras")?.codigo).toBe("ESC-02");
    expect(telaDoEndereco("/escalas/equipe")?.codigo).toBe("FUN-01");
    expect(telaDoEndereco("/escalas/equipe/abc")?.codigo).toBe("FUN-02");
    expect(telaDoEndereco("/escalas/periodos")?.codigo).toBe("ESC-03");
    expect(telaDoEndereco("/escalas/periodos/xyz")?.codigo).toBe("ESC-04");
    expect(telaDoEndereco("/escalas/periodos/xyz/publicar")?.codigo).toBe("ESC-05");
    expect(telaDoEndereco("/minha-escala")?.codigo).toBe("ESC-06");
    expect(telaDoEndereco("/escalas/periodos/xyz/mural")?.codigo).toBe("ESC-07");
    expect(telaDoEndereco("/ponto")?.codigo).toBe("PON-01");
    expect(telaDoEndereco("/escalas/hoje")?.codigo).toBe("PON-02");
    expect(telaDoEndereco("/escalas/ocorrencias")?.codigo).toBe("PON-03");
    expect(telaDoEndereco("/escalas/espelho")?.codigo).toBe("PON-04");
    expect(telaDoEndereco("/escalas/fechamento")?.codigo).toBe("PON-05");
    expect(telaDoEndereco("/escalas/indicadores")?.codigo).toBe("PON-06");
    expect(telaDoEndereco("/ponto/espelho")?.codigo).toBe("PON-07");
  });
});
