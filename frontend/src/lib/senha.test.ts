import { describe, expect, it } from "vitest";

import { comoEntra, gerarSenha } from "./senha";

describe("gerarSenha", () => {
  it("tem 14 caracteres (passa do mínimo de 12) e só letras e números fáceis de ler", () => {
    for (let i = 0; i < 50; i++) {
      const s = gerarSenha();
      expect(s).toMatch(/^[a-hjkmnp-z2-9]{4}-[a-hjkmnp-z2-9]{4}-[a-hjkmnp-z2-9]{4}$/);
      expect(s.length).toBeGreaterThanOrEqual(12);
    }
  });
  it("muda a cada vez", () => {
    expect(new Set(Array.from({ length: 20 }, () => gerarSenha())).size).toBe(20);
  });
});

describe("comoEntra", () => {
  it("mostra o e-mail ou a matrícula", () => {
    expect(comoEntra({ email: "a@b.com" })).toBe("a@b.com");
    expect(comoEntra({ email: null, username: "123" })).toBe("matrícula 123");
  });
});
