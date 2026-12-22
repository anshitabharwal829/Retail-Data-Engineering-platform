import { type FormEvent } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";

import { useLogin } from "@/api/auth";
import { errorMessage } from "@/api/client";
import { FormError, FormField } from "@/components/layout/FormField";
import { Button } from "@/components/ui/button";
import { AuthCard } from "@/components/layout/AuthCard";
import { safeNext } from "@/lib/next";
import { useAuth } from "@/stores/auth";

export default function Login() {
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  const navigate = useNavigate();
  const login = useLogin();
  const user = useAuth((s) => s.user);

  if (user && !login.isSuccess) return <Navigate to={next} replace />;

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    login.mutate(
      { email: String(form.get("email")), password: String(form.get("password")) },
      { onSuccess: () => navigate(next, { replace: true }) },
    );
  }

  return (
    <AuthCard title="Log in" subtitle="Welcome back — sign in to your RetailHub account.">
      <form onSubmit={onSubmit} className="grid gap-4">
        <FormError message={login.isError ? errorMessage(login.error) : null} />
        <FormField label="Email" id="email" type="email" autoComplete="email" required />
        <FormField label="Password" id="password" type="password" autoComplete="current-password" required />
        <Button type="submit" size="lg" disabled={login.isPending}>
          {login.isPending ? "Logging in…" : "Log in"}
        </Button>
      </form>
      <div className="mt-4 flex justify-between text-sm">
        <Link to="/forgot-password" className="font-semibold text-brand hover:text-brand-800">Forgot password?</Link>
        <Link to={`/register?next=${encodeURIComponent(next)}`} className="font-semibold text-brand hover:text-brand-800">
          Create account
        </Link>
      </div>
    </AuthCard>
  );
}
