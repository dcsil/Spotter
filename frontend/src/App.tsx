import { useEffect, useState } from "react";
import "./App.css";

const apiUrl = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

type HealthState =
  | { status: "idle" }
  | { status: "ok" }
  | { status: "error"; message: string };

export default function App() {
  const [health, setHealth] = useState<HealthState>({ status: "idle" });

  useEffect(() => {
    let cancelled = false;

    async function checkHealth() {
      try {
        const response = await fetch(`${apiUrl}/health`);
        if (!response.ok) {
          throw new Error(`${response.status} ${response.statusText}`);
        }
        if (!cancelled) {
          setHealth({ status: "ok" });
        }
      } catch (err) {
        if (!cancelled) {
          const message = err instanceof Error ? err.message : "Request failed";
          setHealth({ status: "error", message });
        }
      }
    }

    void checkHealth();
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <main className="app">
      <header>
        <h1>Spotter</h1>
        <p className="tagline">Supervisor dashboard (Demo 1)</p>
      </header>

      <section className="panel" aria-label="Setup status">
        <dl>
          <div>
            <dt>API</dt>
            <dd>
              <code>{apiUrl}</code>
            </dd>
          </div>
          <div>
            <dt>Health</dt>
            <dd>
              {health.status === "idle" && "Checking…"}
              {health.status === "ok" && "OK"}
              {health.status === "error" && (
                <span className="error">Unreachable ({health.message})</span>
              )}
            </dd>
          </div>
        </dl>
        <p className="hint">
          Alert feed and decisions land here (#11). Run the API with{" "}
          <code>docker compose up -d backend</code> or see{" "}
          <code>backend/README.md</code>.
        </p>
      </section>
    </main>
  );
}
