import { useEffect, useState } from "react";

export default function App() {
  const [status, setStatus] = useState("checking…");

  useEffect(() => {
    fetch("/api/v1/ready")
      .then((response) => setStatus(response.ok ? "ready" : "not ready"))
      .catch(() => setStatus("unreachable"));
  }, []);

  return (
    <main style={{ fontFamily: "system-ui, sans-serif", padding: "2rem" }}>
      <h1>Hello from RetailHub</h1>
      <p role="status">API: {status}</p>
    </main>
  );
}
