import { apiGet } from "./client";

export interface BackendHealth {
  status: "ok";
}

export function getHealth(): Promise<BackendHealth> {
  return apiGet<BackendHealth>("/health");
}
