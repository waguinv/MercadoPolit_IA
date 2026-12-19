/** Senha fácil de ler e digitar no celular: 3 grupos de 4 letras e números, sem os que se confundem (0/o, 1/l/i). */
const LETRAS = "abcdefghjkmnpqrstuvwxyz23456789";

export function gerarSenha(aleatorio: (n: number) => Uint32Array = (n) => crypto.getRandomValues(new Uint32Array(n))): string {
  const v = aleatorio(12);
  const c = Array.from(v, (x) => LETRAS[x % LETRAS.length]);
  return [c.slice(0, 4), c.slice(4, 8), c.slice(8, 12)].map((g) => g.join("")).join("-");
}

/** Como a pessoa entra no app: e-mail ou matrícula. */
export function comoEntra(u: { email: string | null; username?: string | null }): string {
  return u.email ?? (u.username ? `matrícula ${u.username}` : "sem login");
}
