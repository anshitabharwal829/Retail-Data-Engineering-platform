import { create } from "zustand";

import type { User } from "@/types/auth";

// "checking" = page just loaded and we are trying to restore the session
type Status = "checking" | "signed-in" | "signed-out";

interface AuthState {
  status: Status;
  user: User | null;
  accessToken: string | null; // memory only, never localStorage
  signIn: (user: User, accessToken: string) => void;
  signOut: () => void;
}

export const useAuth = create<AuthState>()((set) => ({
  status: "checking",
  user: null,
  accessToken: null,
  signIn: (user, accessToken) => set({ status: "signed-in", user, accessToken }),
  signOut: () => set({ status: "signed-out", user: null, accessToken: null }),
}));
