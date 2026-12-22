import { type FormEvent } from "react";
import { Link } from "react-router";

import { useForgotPassword } from "@/api/auth";
import { errorMessage } from "@/api/client";
import { FormError, FormField } from "@/components/layout/FormField";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";

export default function ForgotPassword() {
  const forgot = useForgotPassword();

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    forgot.mutate(String(new FormData(event.currentTarget).get("email")));
  }

  return (
    <Card className="mx-auto max-w-sm">
      <h1 className="mb-6 text-2xl font-semibold">Reset your password</h1>
      {forgot.isSuccess ? (
        <p role="status">{forgot.data.message} (Development: the link is in the backend log.)</p>
      ) : (
        <form onSubmit={onSubmit} className="grid gap-4">
          <FormError message={forgot.isError ? errorMessage(forgot.error) : null} />
          <FormField label="Email" id="email" type="email" autoComplete="email" required />
          <Button type="submit" disabled={forgot.isPending}>Send reset link</Button>
        </form>
      )}
      <Link to="/login" className="mt-4 inline-block text-sm text-brand hover:underline">Back to log in</Link>
    </Card>
  );
}
