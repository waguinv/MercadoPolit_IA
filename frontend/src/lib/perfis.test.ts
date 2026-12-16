import { describe, expect, it } from "vitest";

import { canManage, ehDP, gerePessoal, usaEstoque } from "./auth";
import { podePrepararEntrega, podeVerContabilidade } from "./contabilidade";
import { podeEditarEscalas, podeVerEscalas } from "./escalas";
import { ROLE, ROLE_AJUDA } from "./format";
import type { Role, User } from "./types";

const u = (role: Role): User => ({ id: "1", store_id: null, email: "x@exemplo.com.br", full_name: "Pessoa Teste", role, is_active: true });
const TODOS: Role[] = ["admin", "manager", "operator", "auditor", "accountant", "hr", "employee"];
const quem = (f: (x: User) => boolean) => TODOS.filter((r) => f(u(r)));

describe("perfis", () => {
  it("DP vê escalas e contabilidade, sem estoque", () => {
    expect(quem(usaEstoque)).toEqual(["admin", "manager", "operator", "auditor"]);
    expect(quem(podeVerEscalas)).toEqual(["admin", "manager", "auditor", "hr"]);
    expect(quem(podeEditarEscalas)).toEqual(["admin", "manager", "hr"]);
    expect(quem(podeVerContabilidade)).toEqual(["admin", "manager", "auditor", "hr"]);
    expect(quem(podePrepararEntrega)).toEqual(["admin", "manager", "hr"]);
    expect(quem(gerePessoal)).toEqual(["admin", "hr"]);
    expect(quem(ehDP)).toEqual(["hr"]);
  });

  it("Funcionário não ganha nenhuma tela de gestão", () => {
    const f = u("employee");
    for (const pode of [usaEstoque, podeVerEscalas, podeEditarEscalas, podeVerContabilidade, gerePessoal, canManage]) {
      expect(pode(f)).toBe(false);
    }
  });

  it("todo papel tem nome e explicação", () => {
    for (const r of TODOS) {
      expect(ROLE[r]).toBeTruthy();
      expect(ROLE_AJUDA[r]).toBeTruthy();
    }
  });
});
