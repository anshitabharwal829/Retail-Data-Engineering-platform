import { useMutation } from "@tanstack/react-query";

import { useAuth } from "@/stores/auth";
import type { TokenResponse } from "@/types/auth";

import { api } from "./client";

export interface RegisterInput {
  email: string;
  password: string;
  first_name: string;
  last_name: string;
}

function signInWith(data: TokenResponse) {
  useAuth.getState().signIn(data.user, data.access_token);
}

export function useLogin() {
  return useMutation({
    mutationFn: async (input: { email: string; password: string }) =>
      (await api.post<TokenResponse>("/auth/login", input)).data,
    onSuccess: signInWith,
  });
}

export function useRegister() {
  return useMutation({
    mutationFn: async (input: RegisterInput) =>
      (await api.post<TokenResponse>("/auth/register", input)).data,
    onSuccess: signInWith,
  });
}

export function useForgotPassword() {
  return useMutation({
    mutationFn: async (email: string) =>
      (await api.post<{ message: string }>("/auth/forgot-password", { email })).data,
  });
}

export async function logout() {
  try {
    await api.post("/auth/logout");
  } finally {
    useAuth.getState().signOut();
  }
}
