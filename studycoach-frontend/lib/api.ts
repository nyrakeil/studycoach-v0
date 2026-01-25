import { env } from "./env";

type FetchJsonOptions = {
  method?: "GET" | "POST";
  body?: any;
  headers?: Record<string, string>;
};

export async function fetchJson<T>(path: string, opts: FetchJsonOptions = {}): Promise<T> {
  const url = `${env.apiBaseUrl}${path}`;

  const res = await fetch(url, {
    method: opts.method ?? "GET",
    headers: {
      "Content-Type": "application/json",
      ...(opts.headers ?? {}),
    },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });

  if (!res.ok) {
    const text = await res.text().catch(() => "");
    throw new Error(`API ${res.status}: ${text || res.statusText}`);
  }

  return (await res.json()) as T;
}
