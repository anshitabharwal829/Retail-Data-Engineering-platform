import "./index.css";

import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import App from "./App";
import { ErrorBoundary } from "./components/layout/ErrorBoundary";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {/* Last resort: the routes have their own boundaries inside the layout */}
    <ErrorBoundary area="RetailHub">
      <App />
    </ErrorBoundary>
  </StrictMode>,
);
