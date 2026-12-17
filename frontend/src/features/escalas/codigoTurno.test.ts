import { describe, expect, it } from "vitest";

import { codigoSugerido } from "./EscalasPage";

describe("código automático do turno", () => {
  it("usa a inicial do nome e a hora de entrada", () => {
    expect(codigoSugerido("Abertura", 360, [])).toBe("A600");
    expect(codigoSugerido("intermediário", 13 * 60 + 30, [])).toBe("I1330");
    expect(codigoSugerido("Ênfase", null, [])).toBe("E");
  });
  it("não repete um código que já existe", () => {
    expect(codigoSugerido("Abertura", 360, ["A600"])).toBe("A600B");
    expect(codigoSugerido("Abertura", 360, ["a600", "A600B"])).toBe("A600C");
  });
});
