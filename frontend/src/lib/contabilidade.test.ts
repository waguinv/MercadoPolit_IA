import { describe, expect, it } from "vitest";

import { comBom, ehContador, podeVerContabilidade, rotaDoCaminho, tamanho, textoPrazo } from "./contabilidade";
import { telaDoEndereco } from "./telas";
import type { User } from "./types";

const pessoa = (role: User["role"]) => ({ id: "1", email: "x@exemplo.com.br", full_name: "Pessoa 0", role, store_id: null }) as unknown as User;

describe("contabilidade", () => {
  it("diz o prazo em palavras", () => {
    expect(textoPrazo(null)).toBe("prazo não definido");
    expect(textoPrazo(0)).toBe("vence hoje");
    expect(textoPrazo(1)).toBe("vence amanhã");
    expect(textoPrazo(5)).toBe("faltam 5 dias");
    expect(textoPrazo(-1)).toBe("venceu ontem");
    expect(textoPrazo(-3)).toBe("venceu há 3 dias");
  });

  it("leva cada bloqueio ao lugar de resolver", () => {
    expect(rotaDoCaminho({ texto: "", destino: "ponto_fechamento" }, "2026-12")).toBe("/escalas/fechamento?mes=2026-12");
    expect(rotaDoCaminho({ texto: "", destino: "config_contabilidade" }, "2026-12")).toBe("/contabilidade/codigos");
    expect(rotaDoCaminho({ texto: "", destino: "entrega" }, "2026-12", "abc")).toBe("/contabilidade/entregas/abc");
  });

  it("devolve a marca UTF-8 que o navegador tira, sem duplicar", () => {
    expect(comBom("a;b")).toBe("﻿a;b");
    expect(comBom("﻿a;b")).toBe("﻿a;b");
  });

  it("separa quem vê o módulo e quem é da contabilidade", () => {
    expect(podeVerContabilidade(pessoa("operator"))).toBe(false);
    expect(podeVerContabilidade(pessoa("auditor"))).toBe(true);
    expect(ehContador(pessoa("accountant"))).toBe(true);
    expect(ehContador(pessoa("admin"))).toBe(false);
  });

  it("mostra o tamanho e reconhece as telas do módulo", () => {
    expect(tamanho(512)).toBe("512 bytes");
    expect(tamanho(2048)).toBe("2,0 KB");
    expect(telaDoEndereco("/contabilidade")?.codigo).toBe("CTB-01");
    expect(telaDoEndereco("/contabilidade/competencias/2026-12")?.codigo).toBe("CTB-02");
    expect(telaDoEndereco("/contabilidade/entregas/abc")?.codigo).toBe("CTB-03");
    expect(telaDoEndereco("/contabilidade/codigos")?.codigo).toBe("CTB-04");
  });
});
