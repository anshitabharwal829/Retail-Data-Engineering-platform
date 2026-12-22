import { Link } from "react-router";

export default function NotFound() {
  return (
    <section className="text-center">
      <h1 className="text-2xl font-semibold">Page not found</h1>
      <Link to="/" className="mt-4 inline-block text-brand hover:underline">Go home</Link>
    </section>
  );
}
