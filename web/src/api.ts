// Conversa com o servidor. Escrita sempre com X-QP (anti-CSRF) e JSON; cookies HttpOnly vão sozinhos.
export class ErroApi extends Error {
  constructor(msg: string, public status: number) { super(msg); }
}

async function tratar<T>(r: Response): Promise<T> {
  let j: unknown = null;
  try { j = await r.json(); } catch { /* sem corpo */ }
  if (!r.ok) {
    const msg = (j && typeof j === "object" && "erro" in j) ? String((j as { erro: unknown }).erro) : "Não deu certo. Tente de novo.";
    throw new ErroApi(msg, r.status);
  }
  return j as T;
}

export async function get<T = Record<string, unknown>>(url: string): Promise<T> {
  let r: Response;
  try { r = await fetch(url, { credentials: "same-origin" }); } catch { throw new ErroApi("Sem conexão. Confira a internet.", 0); }
  return tratar<T>(r);
}

export async function post<T = Record<string, unknown>>(url: string, corpo: unknown = {}): Promise<T> {
  let r: Response;
  try {
    r = await fetch(url, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "X-QP": "1" },
      body: JSON.stringify(corpo) });
  } catch { throw new ErroApi("Sem conexão. Confira a internet.", 0); }
  return tratar<T>(r);
}
