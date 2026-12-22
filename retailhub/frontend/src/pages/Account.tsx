import { Link } from "react-router";

import { useAuth } from "@/stores/auth";

export default function Account() {
  const user = useAuth((s) => s.user)!;
  return (
    <section>
      <h1 className="text-2xl font-semibold">My account</h1>
      <dl className="mt-4 grid max-w-md grid-cols-[auto_1fr] gap-x-6 gap-y-2">
        <dt className="text-muted-foreground">Name</dt>
        <dd>{user.first_name} {user.last_name}</dd>
        <dt className="text-muted-foreground">Email</dt>
        <dd>{user.email}</dd>
        <dt className="text-muted-foreground">Role</dt>
        <dd>{user.role}</dd>
      </dl>
      <Link to="/account/orders" className="mt-6 inline-block font-medium text-brand hover:underline">My orders →</Link>
    </section>
  );
}
