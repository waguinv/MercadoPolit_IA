import { describe, expect, it } from "vitest";

import { chaveColada, dolar, limiteDigitado, usoDoLimite } from "./assistente";

describe("assistente", () => {
  it("formata dólares sem esconder valores pequenos", () => {
    expect(dolar("0")).toBe("US$ 0,00");
    expect(dolar("0.0440")).toBe("US$ 0,04");
    expect(dolar("0.004")).toBe("menos de US$ 0,01");
    expect(dolar("12.5")).toBe("US$ 12,50");
  });

  it("aceita limite com vírgula ou ponto, de 0 a 1000", () => {
    expect(limiteDigitado("5,5")).toBe("5.50");
    expect(limiteDigitado("20")).toBe("20.00");
    expect(limiteDigitado("0")).toBe("0.00");
    expect(limiteDigitado("1000.01")).toBeNull();
    expect(limiteDigitado("-1")).toBeNull();
    expect(limiteDigitado("dez")).toBeNull();
  });

  it("calcula o uso do limite sem passar de 100%", () => {
    expect(usoDoLimite({ monthly_limit_usd: "0.00", spent_month_usd: "1" })).toBe(0);
    expect(usoDoLimite({ monthly_limit_usd: "10.00", spent_month_usd: "2.5" })).toBe(25);
    expect(usoDoLimite({ monthly_limit_usd: "1.00", spent_month_usd: "3" })).toBe(100);
  });
});

describe("chave colada", () => {
  it("limpa espaços e quebras e confere o começo", () => {
    expect(chaveColada("  sk-ant-api03-abcdefghij\n12345 ")).toEqual({ chave: "sk-ant-api03-abcdefghij12345", ok: true });
    expect(chaveColada("sk-proj-abcdefghijklmnopqrst").ok).toBe(false);
    expect(chaveColada("sk-ant-curta").ok).toBe(false);
    expect(chaveColada("").ok).toBe(false);
  });
});
