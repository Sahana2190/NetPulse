const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

async function apiRequest(path: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    credentials: "include",
  });
  if (!res.ok) {
    throw new Error(`Request failed with status ${res.status}`);
  }
  return res;
}

export async function apiGet<T>(path: string): Promise<T> {
  return apiRequest(path).then((res) => res.json() as Promise<T>);
}

export async function apiPost<T>(path: string, body: unknown): Promise<T> {
  const res = await apiRequest(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return res.json() as Promise<T>;
}

export async function apiDelete(path: string): Promise<void> {
  await apiRequest(path, { method: "DELETE" });
}
