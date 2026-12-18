import { describe, expect, it } from "vitest";

import type { Celula, Grade } from "../../lib/escalas";

import { trocaDeDia } from "./GradePage";

const cel = (day: string, kind: Celula["kind"], extra: Partial<Celula> = {}): Celula => ({
  employee_id: "p1", day, kind, shift_code: null, sector_id: null, start_minute: null, end_minute: null,
  break_minutes: null, break_start_minute: null, ...extra,
});

const grade = (cells: Celula[]) => ({
  cells,
  shifts: [{ id: "t-a", code: "A", start_minute: 300, end_minute: 924 }],
} as unknown as Grade);

describe("trocar o dia da folga de feriado", () => {
  const ff = cel("2027-01-13", "compensa");

  it("leva a FF para o dia novo e traz o turno de lá", () => {
    const turno = cel("2027-01-15", "turno", { shift_code: "A", start_minute: 300, end_minute: 924, sector_id: "s1" });
    expect(trocaDeDia(grade([ff, turno]), ff, "2027-01-15")).toEqual([
      { employee_id: "p1", day: "2027-01-15", kind: "compensa" },
      { employee_id: "p1", day: "2027-01-13", kind: "turno", shift_id: "t-a", sector_id: "s1" },
    ]);
  });

  it("troca com uma folga comum", () => {
    expect(trocaDeDia(grade([ff, cel("2027-01-17", "folga")]), ff, "2027-01-17")[1]).toEqual(
      { employee_id: "p1", day: "2027-01-13", kind: "folga" });
  });

  it("dia novo vazio deixa o antigo em branco", () => {
    expect(trocaDeDia(grade([ff]), ff, "2027-01-20")[1]).toEqual({ employee_id: "p1", day: "2027-01-13", kind: "vazio" });
  });
});
