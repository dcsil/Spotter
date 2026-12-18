// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it } from "vitest";
import type { Incident } from "../api/types";
import IncidentList from "./IncidentList";

function incident(id: string, at: string): Incident {
  return {
    id,
    zone_id: "zone_restricted_1",
    zone_name: id,
    type: "zone_breach",
    confidence: 0.8,
    status: "new",
    has_snapshot: false,
    has_crop: false,
    detection_count: 1,
    first_captured_at: at,
    last_captured_at: at,
    created_at: at,
    first_seen_at: null,
    decided_by: null,
    decided_at: null,
    dismiss_reason: null,
  };
}

function names() {
  return screen.getAllByRole("button").map((button) => button.textContent ?? "");
}

beforeEach(() => {
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
});

afterEach(cleanup);

it("keeps the list order while the pointer is over it", async () => {
  const user = userEvent.setup();
  const older = incident("older", "2026-10-20T12:00:00Z");
  const newer = incident("newer", "2026-10-20T12:01:00Z");
  const { rerender } = render(
    <IncidentList incidents={[older, newer]} zones={[]} selectedId={null} onSelect={() => {}} />,
  );
  expect(names()[0]).toContain("newer");

  await user.hover(screen.getByRole("list"));
  const arrived = incident("arrived", "2026-10-20T12:02:00Z");
  const swapped = incident("older", "2026-10-20T12:03:00Z");
  rerender(<IncidentList incidents={[swapped, newer, arrived]} zones={[]} selectedId={null} onSelect={() => {}} />);

  const order = names();
  expect(order[0]).toContain("arrived");
  expect(order[1]).toContain("newer");
  expect(order[2]).toContain("older");

  await user.unhover(screen.getByRole("list"));
  rerender(<IncidentList incidents={[swapped, newer, arrived]} zones={[]} selectedId={null} onSelect={() => {}} />);
  expect(names()[0]).toContain("older");
});
