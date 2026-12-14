import "@fontsource-variable/figtree";
import "./styles.css";
import "./sign-in.css";
import "./console.css";
import "./control-room.css";
import "./missing-money.css";
import "./customer.css";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";

import { ApiError } from "./api/client";
import { App } from "./App";
import { SessionProvider } from "./auth/SessionProvider";
import { Phone } from "./pages/Phone";

const queries = new QueryClient({
  defaultOptions: {
    queries: {
      // Asking again does not change a refusal, only a failure.
      retry: (count, error) =>
        count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
    },
  },
});

const root = document.getElementById("root");
if (root === null) throw new Error("index.html has no #root");

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queries}>
      <BrowserRouter>
        <Routes>
          {/* The customer in the live demo, who has no account. */}
          <Route path="phone/:code" element={<Phone />} />
          <Route
            path="*"
            element={
              <SessionProvider>
                <App />
              </SessionProvider>
            }
          />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
