import { useMutation } from "@tanstack/react-query";
import { type FormEvent } from "react";
import { Link, useSearchParams } from "react-router";

import { api, errorMessage } from "@/api/client";
import { FormError, FormField } from "@/components/layout/FormField";
import { Button } from "@/components/ui/button";
import { AuthCard } from "@/components/layout/AuthCard";

export default function ResetPassword() {
  const [params] = useSearchParams();
  const reset = useMutation({
    mutationFn: async (password: string) =>
      (await api.post("/auth/reset-password", { token: params.get("token"), password })).data,
  });

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    reset.mutate(String(new FormData(event.currentTarget).get("password")));
  }

  return (
    <AuthCard title="Choose a new password" subtitle="Pick something at least 8 characters long.">
      {reset.isSuccess ? (
        <p role="status">
          Password changed. <Link to="/login" className="font-semibold text-brand hover:text-brand-800">Log in</Link>
        </p>
      ) : (
        <form onSubmit={onSubmit} className="grid gap-4">
          <FormError message={reset.isError ? errorMessage(reset.error) : null} />
          <FormField label="New password (8+ characters)" id="password" type="password" autoComplete="new-password" required minLength={8} />
          <Button type="submit" size="lg" disabled={reset.isPending}>Change password</Button>
        </form>
      )}
    </AuthCard>
  );
}
