const BASE = "/api";

export class ApiError extends Error {
  code: string;
  constructor(message: string, code = "error") {
    super(message);
    this.code = code;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  const text = await res.text();
  let body: any = {};
  try {
    body = text ? JSON.parse(text) : {};
  } catch {
    body = { detail: text.slice(0, 200) };
  }
  if (!res.ok) {
    const message =
      body?.error?.message ||
      (typeof body?.detail === "string" ? body.detail : null) ||
      "Не удалось выполнить запрос";
    throw new ApiError(message, body?.error?.code || "http_error");
  }
  return body as T;
}

const post = <T>(path: string, payload?: unknown) =>
  request<T>(path, { method: "POST", body: JSON.stringify(payload ?? {}) });

export const api = {
  state: () => request<import("./types").GameState>("/state"),
  advance: (days: number) =>
    post<import("./types").AdvanceResult>("/day/advance", { days }),
  supply: (store_id: number, items: { product_id: number; qty: number }[]) =>
    post<{ state: import("./types").GameState }>("/supply", { store_id, items }),
  withdraw: (store_id: number, amount_cents: number) =>
    post<{ state: import("./types").GameState }>(`/stores/${store_id}/withdraw`, {
      amount_cents,
    }),
  upgrade: (store_id: number) =>
    post<{ state: import("./types").GameState }>(`/stores/${store_id}/upgrade`),
  createStore: (name: string, city: string) =>
    post<{ state: import("./types").GameState }>("/stores", { name, city }),
  setPrice: (store_id: number, product_id: number, price_cents: number) =>
    post<{ state: import("./types").GameState }>(
      `/stores/${store_id}/stock/${product_id}/price`,
      { price_cents },
    ),
  addRule: (payload: {
    store_id: number;
    product_id: number | null;
    threshold: number;
    order_qty: number;
  }) => post<{ state: import("./types").GameState }>("/rules", payload),
  toggleRule: (rule_id: number, enabled: boolean) =>
    request<{ state: import("./types").GameState }>(`/rules/${rule_id}`, {
      method: "PATCH",
      body: JSON.stringify({ enabled }),
    }),
  deleteRule: (rule_id: number) =>
    request<{ state: import("./types").GameState }>(`/rules/${rule_id}`, {
      method: "DELETE",
    }),
  resetAdaptation: (store_id: number | null) =>
    post<{ state: import("./types").GameState }>("/adaptation/reset", { store_id }),
  resetGame: () => post<{ state: import("./types").GameState }>("/game/reset"),
  catalog: (store_id: number) =>
    request<import("./types").Catalog>(`/catalog?store_id=${store_id}`),
  operations: (params: Record<string, string | number | undefined>) => {
    const search = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== "" && v !== null) search.set(k, String(v));
    });
    return request<import("./types").OperationsPage>(
      `/operations?${search.toString()}`,
    );
  },
  summary: (store_id?: number) =>
    request<import("./types").Summary>(
      `/analytics/summary${store_id ? `?store_id=${store_id}` : ""}`,
    ),
  reconcile: (store_id?: number) =>
    request<import("./types").Reconcile>(
      `/analytics/reconcile${store_id ? `?store_id=${store_id}` : ""}`,
    ),
};
