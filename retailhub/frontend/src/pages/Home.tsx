import { useAuth } from "@/stores/auth";

export default function Home() {
  const user = useAuth((s) => s.user);
  return (
    <section>
      <h1 className="text-3xl font-bold">Welcome to RetailHub</h1>
      <p className="mt-2 text-muted-foreground">
        {user ? `Signed in as ${user.email} (${user.role}).` : "The catalogue arrives in the next phase."}
      </p>
    </section>
  );
}
