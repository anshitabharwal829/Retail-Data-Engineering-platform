import axios, { type AxiosError, type InternalAxiosRequestConfig } from "axios";

import { useAuth } from "@/stores/auth";
import type { TokenResponse } from "@/types/auth";

export const api = axios.create({ baseURL: "/api/v1", withCredentials: true });

api.interceptors.request.use((config) => {
  const token = useAuth.getState().accessToken;
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

// Refresh tokens are single use, so concurrent callers must share one request
let refreshing: Promise<boolean> | null = null;

export function refreshSession(): Promise<boolean> {
  refreshing ??= axios
    .post<TokenResponse>("/api/v1/auth/refresh", null, { withCredentials: true })
    .then(({ data }) => {
      useAuth.getState().signIn(data.user, data.access_token);
      return true;
    })
    .catch(() => {
      useAuth.getState().signOut();
      return false;
    })
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

type RetryConfig = InternalAxiosRequestConfig & { _retried?: boolean };

api.interceptors.response.use(undefined, async (error: AxiosError) => {
  const config = error.config as RetryConfig | undefined;
  const isAuthCall = config?.url?.startsWith("/auth/");
  if (error.response?.status === 401 && config && !config._retried && !isAuthCall) {
    config._retried = true;
    if (await refreshSession()) return api(config);
  }
  throw error;
});

/** The API's error message, or a generic one. */
export function errorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map((d) => d.msg.replace(/^Value error, /, "")).join(". ");
    if (!error.response) return "Cannot reach the server. Check your connection.";
  }
  return "Something went wrong. Please try again.";
}
