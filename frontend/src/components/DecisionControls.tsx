import { useState } from "react";
import { ApiError, dismissIncident, dispatchIncident } from "../api/client";

interface Props {
  token: string;
  incidentId: string;
  /** Called after a decision succeeds or the incident turned out to be decided already. */
  onDone: () => void;
}

export default function DecisionControls({ token, incidentId, onDone }: Props) {
  const [reason, setReason] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function decide(action: () => Promise<unknown>) {
    setPending(true);
    setError(null);
    try {
      await action();
      setReason("");
      onDone();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setError("Already decided by someone else.");
        onDone();
      } else {
        setError(err instanceof Error ? err.message : "Request failed");
      }
    } finally {
      setPending(false);
    }
  }

  return (
    <section className="panel decision" aria-label="Decision">
      <label>
        Dismiss reason (optional)
        <input
          type="text"
          maxLength={500}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          disabled={pending}
        />
      </label>
      <div className="actions">
        <button
          type="button"
          className="dispatch"
          disabled={pending}
          onClick={() => decide(() => dispatchIncident(token, incidentId))}
        >
          Dispatch
        </button>
        <button
          type="button"
          disabled={pending}
          onClick={() =>
            decide(() =>
              dismissIncident(token, incidentId, reason.trim() || null),
            )
          }
        >
          Dismiss
        </button>
      </div>
      {error && <p className="error">{error}</p>}
    </section>
  );
}
