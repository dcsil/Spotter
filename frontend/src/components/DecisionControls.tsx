import { useState } from "react";
import { ApiError, dismissIncident, dispatchIncident } from "../api/client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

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
    <section className="flex flex-col gap-3" aria-label="Decision">
      <Label className="flex flex-col items-start gap-1.5 text-muted-foreground">
        Dismiss reason (optional)
        <Input
          type="text"
          maxLength={500}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          disabled={pending}
        />
      </Label>
      <div className="flex flex-col gap-2">
        <Button type="button" disabled={pending} onClick={() => decide(() => dispatchIncident(token, incidentId))}>
          Confirm
        </Button>
        <Button
          type="button"
          variant="outline"
          disabled={pending}
          onClick={() => decide(() => dismissIncident(token, incidentId, reason.trim() || null))}
        >
          Dismiss
        </Button>
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}
    </section>
  );
}
