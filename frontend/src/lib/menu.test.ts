import { describe, expect, it } from "vitest";

import { atalhosDoUsuario, itemAtivo, menuDoUsuario } from "./menu";
import type { Role, User } from "./types";

const u = (role: Role): User => ({ id: "1", store_id: null, email: "x@exemplo.com.br", full_name: "Pessoa Teste", role, is_active: true });
const destinos = (role: Role, ligado: boolean | null = false) =>
  menuDoUsuario(u(role), ligado).flatMap((g) => g.itens.map((i) => i.to));

describe("menu lateral e atalhos", () => {
  it("só o administrador vê Configuração", () => {
    expect(destinos("admin")).toContain("/configuracao");
    for (const r of ["manager", "operator", "auditor", "accountant", "hr", "employee"] as Role[]) {
      expect(destinos(r)).not.toContain("/configuracao");
    }
  });

  it("contabilidade só vê o painel dela e a conta", () => {
    expect(destinos("accountant")).toEqual(["/contabilidade", "/conta"]);
    expect(atalhosDoUsuario(u("accountant"), null).map((a) => a.to)).toEqual(["/contabilidade"]);
  });

  it("funcionário sem estoque; ponto e escala só quando o login está ligado à equipe", () => {
    expect(destinos("employee", false)).toEqual(["/", "/conta"]);
    expect(destinos("employee", true)).toEqual(["/", "/ponto", "/minha-escala", "/ponto/espelho", "/conta"]);
    expect(destinos("operator")).not.toContain("/escalas/periodos");
  });

  it("menu e tela Início mostram os mesmos módulos", () => {
    for (const r of ["admin", "manager", "operator", "auditor", "hr", "employee"] as Role[]) {
      const menu = destinos(r, true).filter((d) => !["/", "/configuracao", "/conta"].includes(d));
      expect(new Set(menu)).toEqual(new Set(atalhosDoUsuario(u(r), true).map((a) => a.to)));
    }
  });

  it("marca a tela atual pelo prefixo mais longo", () => {
    const itens = menuDoUsuario(u("hr"), false).flatMap((g) => g.itens);
    expect(itemAtivo(itens, "/")).toBe("/");
    expect(itemAtivo(itens, "/escalas/equipe/123")).toBe("/escalas/periodos");
    expect(itemAtivo(itens, "/escalas/hoje")).toBe("/escalas/hoje");
    expect(itemAtivo(itens, "/conta")).toBe("/conta");
    expect(itemAtivo(itens, "/escalasx")).toBeNull();
    const admin = menuDoUsuario(u("admin"), false).flatMap((g) => g.itens);
    expect(itemAtivo(admin, "/configuracao/automacao")).toBe("/configuracao");
    expect(itemAtivo(admin, "/sessoes/1/itens/2")).toBe("/inventario");
  });
});
