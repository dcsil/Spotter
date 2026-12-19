// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Incident } from "../api/types";
import IncidentDetail from "./IncidentDetail";

vi.mock("../api/client", () => ({
  markSeen: vi.fn(async () => ({})),
  getSnapshotBlob: vi.fn(async () => new Blob(["frame"], { type: "image/jpeg" })),
  getCropBlob: vi.fn(async () => new Blob(["crop"], { type: "image/jpeg" })),
}));

function incident(overrides: Partial<Incident> = {}): Incident {
  return {
    id: "inc_1",
    zone_id: "zone_restricted_1",
    zone_name: "Restricted Area",
    type: "zone_breach",
    confidence: 0.8,
    status: "new",
    has_snapshot: true,
    has_crop: false,
    detection_count: 1,
    first_captured_at: "2026-10-20T12:00:00Z",
    last_captured_at: "2026-10-20T12:00:00Z",
    created_at: "2026-10-20T12:00:00Z",
    first_seen_at: "2026-10-20T12:00:01Z",
    decided_by: null,
    decided_at: null,
    dismiss_reason: null,
    ...overrides,
  };
}

beforeEach(() => {
  vi.stubGlobal("URL", {
    createObjectURL: (blob: Blob) => `blob:${blob.size}`,
    revokeObjectURL: () => {},
  });
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("shows the full frame alone when the alert has no close-up", async () => {
  render(<IncidentDetail token="t" incident={incident()} event={null} />);
  expect(await screen.findByAltText("Alert snapshot")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "See closeup" })).not.toBeInTheDocument();
});

it("opens the close-up from a button under the snapshot", async () => {
  const user = userEvent.setup();
  render(<IncidentDetail token="t" incident={incident({ has_crop: true })} event={null} />);
  expect(await screen.findByAltText("Alert snapshot")).toBeInTheDocument();
  expect(screen.queryByAltText("Close-up of the person")).not.toBeInTheDocument();
  await user.click(await screen.findByRole("button", { name: "See closeup" }));
  await waitFor(() => {
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });
  expect(screen.getByRole("heading", { name: "Close-up" })).toBeInTheDocument();
  expect(screen.getByAltText("Close-up of the person")).toBeInTheDocument();
});
