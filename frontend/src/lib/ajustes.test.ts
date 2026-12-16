import { describe, expect, it } from "vitest";

import { minutoPedido, SITUACAO_AJUSTE } from "./ponto";

describe("pedido de ajuste (PON-08)", () => {
  it("converte o horário pedido e soma 24 h depois da meia-noite", () => {
    expect(minutoPedido("06:30", false)).toBe(390);
    expect(minutoPedido("01:15", true)).toBe(1440 + 75);
    expect(minutoPedido("25:00", false)).toBeNull();
    expect(minutoPedido("", true)).toBeNull();
  });

  it("tem rótulo em português para cada situação", () => {
    expect(Object.keys(SITUACAO_AJUSTE).sort()).toEqual(["aprovado", "cancelado", "pendente", "recusado"]);
    expect(SITUACAO_AJUSTE.pendente.label).toBe("Esperando decisão");
  });
});
