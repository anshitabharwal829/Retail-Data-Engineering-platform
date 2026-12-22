import { type FormEvent, useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";

import { useRegister } from "@/api/auth";
import { errorMessage } from "@/api/client";
import { FormError, FormField } from "@/components/layout/FormField";
import { Button } from "@/components/ui/button";
import { AuthCard } from "@/components/layout/AuthCard";
import { safeNext } from "@/lib/next";
import { check, type FieldErrors, formValues, registerSchema } from "@/lib/validation";
import { useAuth } from "@/stores/auth";

export default function Register() {
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  const navigate = useNavigate();
  const register = useRegister();
  const user = useAuth((s) => s.user);
  const [errors, setErrors] = useState<FieldErrors>({});

  if (user && !register.isSuccess) return <Navigate to={next} replace />;

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const result = check(registerSchema, formValues(new FormData(event.currentTarget)));
    if (!result.ok) {
      setErrors(result.errors);
      return;
    }
    setErrors({});
    register.mutate(result.data, { onSuccess: () => navigate(next, { replace: true }) });
  }

  const error = register.isError ? errorMessage(register.error) : null;

  return (
    <AuthCard title="Create your account" subtitle="Save addresses, track orders and check out faster.">
      <form noValidate onSubmit={onSubmit} className="grid gap-4">
        <FormError message={error} />
        <div className="grid grid-cols-2 gap-3">
          <FormField label="First name" id="first_name" autoComplete="given-name" required maxLength={100} error={errors.first_name} />
          <FormField label="Last name" id="last_name" autoComplete="family-name" required maxLength={100} error={errors.last_name} />
        </div>
        <FormField label="Email" id="email" type="email" autoComplete="email" required error={errors.email} />
        <FormField
          label="Password (8+ characters)"
          id="password"
          type="password"
          autoComplete="new-password"
          required
          minLength={8}
          error={errors.password}
        />
        <FormField label="Confirm password" id="confirm" type="password" autoComplete="new-password" required error={errors.confirm} />
        <Button type="submit" size="lg" disabled={register.isPending}>
          {register.isPending ? "Creating account…" : "Sign up"}
        </Button>
      </form>
      <p className="mt-4 text-sm">
        Already have an account?{" "}
        <Link to={`/login?next=${encodeURIComponent(next)}`} className="font-semibold text-brand hover:text-brand-800">Log in</Link>
      </p>
    </AuthCard>
  );
}
