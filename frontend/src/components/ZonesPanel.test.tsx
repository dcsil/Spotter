// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import L from "leaflet";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createZone, deleteZone, listStations, updateZone } from "../api/client";
import type { Drone, EventDetails, Station, Zone } from "../api/types";
import { cornerIcons, cornerMarkers, lastMap, maps, recordingMapContainer, resetMaps, stubLayout } from "../test/mapHarness";
import ZonesPanel from "./ZonesPanel";

vi.mock("../api/client", () => ({
  createZone: vi.fn(),
  updateZone: vi.fn(),
  deleteZone: vi.fn(),
  listStations: vi.fn(),
}));

// Real react-leaflet and Leaflet; the only change is that the map instance is recorded so tests can fire map events.
vi.mock("react-leaflet", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-leaflet")>();
  return { ...actual, MapContainer: recordingMapContainer(actual.MapContainer) };
});

const mCreate = vi.mocked(createZone);
const mUpdate = vi.mocked(updateZone);
const mDelete = vi.mocked(deleteZone);
const mStations = vi.mocked(listStations);

const stations: Station[] = [
  { id: "s1", name: "North Lot", latitude: 35.0, longitude: -80.0 },
  { id: "s2", name: "South Lot", latitude: 35.01, longitude: -80.0 },
];

const geo = (pts: [number, number][]) => pts.map(([latitude, longitude]) => ({ latitude, longitude }));

const zone = (over: Partial<Zone> = {}): Zone => ({
  id: "z1",
  name: "Gate",
  type: "monitor",
  video_session_id: "vs1",
  polygon: null,
  geo_polygon: geo([
    [35.0101, -80.0001],
    [35.0101, -79.9999],
    [35.0099, -79.9999],
  ]),
  pin_x: null,
  pin_y: null,
  capacity: null,
  revision: 1,
  ...over,
});

const event = (over: Partial<EventDetails> = {}): EventDetails => ({
  id: "evt1",
  name: "Fair",
  map_image_ref: null,
  video_sessions: [{ id: "vs1", drone_id: "d1", drone_name: "Drone One", stream_path: "p" }],
  zones: [],
  ...over,
});

const flyingDrone: Drone = {
  id: "d1",
  name: "Drone One",
  model: null,
  online: true,
  last_seen_at: null,
  camera_hfov_deg: null,
  telemetry: { latitude: 35.005, longitude: -80.0, altitude_m: 50, gimbal_pitch_deg: -90, gimbal_yaw_deg: 0 },
  task: null,
};

let onChanged: ReturnType<typeof vi.fn<() => Promise<void>>>;

async function setup(ev: EventDetails = event(), drones: Drone[] = []) {
  const utils = render(<ZonesPanel token="tok" event={ev} drones={drones} onChanged={onChanged} onClose={vi.fn()} />);
  // The map mounts once stations (or a drone) give it somewhere to open.
  await waitFor(() => expect(maps.length).toBe(1));
  return { ...utils, user: userEvent.setup() };
}

/** A click on the map at a ground position, through Leaflet's own event system. */
const clickMap = (lat: number, lng: number) => act(() => void lastMap().fire("click", { latlng: L.latLng(lat, lng) }));

/** The draft's corners as [lat, lng] pairs, read from the real corner markers on the map. */
const corners = () => cornerMarkers(lastMap()).map((m) => [m.getLatLng().lat, m.getLatLng().lng]);

const SQUARE: [number, number][] = [
  [35.0001, -80.0001],
  [35.0001, -79.9999],
  [35.0, -79.9999],
];

async function drawSquare() {
  for (const [la, ln] of SQUARE) clickMap(la, ln);
}

beforeEach(() => {
  stubLayout();
  resetMaps();
  onChanged = vi.fn(async () => {});
  mStations.mockResolvedValue(stations);
  mCreate.mockResolvedValue(zone());
  mUpdate.mockResolvedValue(zone());
  mDelete.mockResolvedValue(undefined);
  vi.spyOn(window, "confirm").mockReturnValue(true);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

describe("drawing a zone: clicks and corners", () => {
  it("shows no form until Draw is pressed, and disables Draw without a video session", async () => {
    const { user } = await setup();
    expect(screen.queryByLabelText("Name")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Draw a new zone" }));
    expect(screen.getByLabelText("Name")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Draw a new zone" })).toBeNull();
  });

  it("disables Draw when the event has no video session", async () => {
    await setup(event({ video_sessions: [] }));
    expect(screen.getByRole("button", { name: "Draw a new zone" })).toBeDisabled();
  });

  it("adds a corner for each map click and draws the draft", async () => {
    const { user, container } = await setup();
    await user.click(screen.getByRole("button", { name: "Draw a new zone" }));
    expect(corners()).toEqual([]);

    clickMap(35.0001, -80.0001);
    expect(corners()).toEqual([[35.0001, -80.0001]]);
    expect(cornerIcons(container)).toHaveLength(1);
    // Fewer than 3 corners: the draft is a polyline.
    expect(container.querySelectorAll("path.leaflet-interactive").length).toBe(0);

    clickMap(35.0001, -79.9999);
    clickMap(35.0, -79.9999);
    expect(corners()).toEqual(SQUARE);
    expect(cornerIcons(container)).toHaveLength(3);
  });

  it("ignores map clicks when no zone is being drawn", async () => {
    const { container } = await setup();
    clickMap(35.0001, -80.0001);
    expect(cornerIcons(container)).toHaveLength(0);
  });

  it("converts a real pixel click on the map into the coordinates under it", async () => {
    const { user, container } = await setup();
    await user.click(screen.getByRole("button", { name: "Draw a new zone" }));
    const map = lastMap();
    const pane = container.querySelector<HTMLElement>(".leaflet-container")!;
    const centre = map.getCenter();
    // The container reports a 800x600 size and a 0,0 origin, so (400, 300) is the map centre.
    fireEvent.click(pane, { clientX: 400, clientY: 300 });
    expect(corners()).toHaveLength(1);
    const [lat, lng] = corners()[0];
    expect(lat).toBeCloseTo(centre.lat, 4);
    expect(lng).toBeCloseTo(centre.lng, 4);
  });

  it("moves a corner when its marker is dragged (handler level: no real pixel drag in jsdom)", async () => {
    const { user } = await setup();
    await user.click(screen.getByRole("button", { name: "Draw a new zone" }));
    await drawSquare();
    const second = cornerMarkers(lastMap())[1];
    // Leaflet's drag gesture needs real pointer geometry; setLatLng + dragend is what a finished drag does.
    act(() => {
      second.setLatLng([35.0005, -79.9995]);
      second.fire("dragend");
    });
    expect(corners()).toEqual([SQUARE[0], [35.0005, -79.9995], SQUARE[2]]);
  });

  it("removes a corner when its marker is clicked, without adding one at that spot", async () => {
    const { user, container } = await setup();
    await user.click(screen.getByRole("button", { name: "Draw a new zone" }));
    await drawSquare();
    fireEvent.click(cornerIcons(container)[1]);
    expect(corners()).toEqual([SQUARE[0], SQUARE[2]]);
  });

  it("caps the draft at 100 corners", async () => {
    const { user, container } = await setup();
    await user.click(screen.getByRole("button", { name: "Draw a new zone" }));
    for (let i = 0; i < 105; i++) clickMap(35 + i * 1e-5, -80);
    expect(cornerIcons(container)).toHaveLength(100);
  });

  it("Cancel drops the draft and its corners, and calls nothing", async () => {
    const { user, container } = await setup();
    await user.click(screen.getByRole("button", { name: "Draw a new zone" }));
    await drawSquare();
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByLabelText("Name")).toBeNull();
    expect(cornerIcons(container)).toHaveLength(0);
    expect(screen.getByRole("button", { name: "Draw a new zone" })).toBeInTheDocument();
    expect(mCreate).not.toHaveBeenCalled();
    // Clicks after cancelling do nothing.
    clickMap(35.0002, -80.0);
    expect(cornerIcons(container)).toHaveLength(0);
  });

  it("starts a fresh draft after a cancel", async () => {
    const { user, container } = await setup();
    await user.click(screen.getByRole("button", { name: "Draw a new zone" }));
    await user.type(screen.getByLabelText("Name"), "Old");
    await drawSquare();
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    await user.click(screen.getByRole("button", { name: "Draw a new zone" }));
    expect(screen.getByLabelText("Name")).toHaveValue("");
    expect(cornerIcons(container)).toHaveLength(0);
  });
});

describe("the form and its validation messages", () => {
  async function openForm() {
    const ctx = await setup();
    await ctx.user.click(screen.getByRole("button", { name: "Draw a new zone" }));
    return ctx;
  }
  const save = () => screen.getByRole("button", { name: "Save zone" });

  it("starts with defaults and the name message, and Save disabled", async () => {
    await openForm();
    expect(screen.getByLabelText("Name")).toHaveValue("");
    expect(screen.getByLabelText("Type")).toHaveValue("restricted");
    expect(screen.getByLabelText("Capacity")).toHaveValue("");
    expect(screen.getByText("Give the zone a name.")).toBeInTheDocument();
    expect(save()).toBeDisabled();
  });

  it("offers the three zone types", async () => {
    await openForm();
    const options = within(screen.getByLabelText("Type")).getAllByRole("option").map((o) => o.textContent);
    expect(options).toEqual(["restricted", "monitor", "landing"]);
  });

  it("asks for at least 3 corners once the name is given, and clears the message at 3", async () => {
    const { user } = await openForm();
    await user.type(screen.getByLabelText("Name"), "Lot A");
    expect(screen.getByText("Click the map to place at least 3 corners.")).toBeInTheDocument();
    clickMap(35.0001, -80.0001);
    clickMap(35.0001, -79.9999);
    expect(screen.getByText("Click the map to place at least 3 corners.")).toBeInTheDocument();
    expect(save()).toBeDisabled();
    clickMap(35.0, -79.9999);
    expect(screen.queryByText(/at least 3 corners/)).toBeNull();
    expect(screen.getByText(/Drag a corner to move it/)).toBeInTheDocument();
    expect(save()).toBeEnabled();
  });

  it("goes back to the corner message when a corner is removed from a valid draft", async () => {
    const { user, container } = await openForm();
    await user.type(screen.getByLabelText("Name"), "Lot A");
    await drawSquare();
    expect(save()).toBeEnabled();
    fireEvent.click(cornerIcons(container)[0]);
    expect(screen.getByText("Click the map to place at least 3 corners.")).toBeInTheDocument();
    expect(save()).toBeDisabled();
  });

  it("treats a whitespace-only name as missing", async () => {
    const { user } = await openForm();
    await user.type(screen.getByLabelText("Name"), "   ");
    await drawSquare();
    expect(screen.getByText("Give the zone a name.")).toBeInTheDocument();
    expect(save()).toBeDisabled();
  });

  it.each(["abc", "1.5", "-2", "100001"])("rejects capacity %s", async (bad) => {
    const { user } = await openForm();
    await user.type(screen.getByLabelText("Name"), "Lot A");
    await drawSquare();
    await user.type(screen.getByLabelText("Capacity"), bad);
    expect(screen.getByText("Capacity is a whole number of people, or empty.")).toBeInTheDocument();
    expect(save()).toBeDisabled();
  });

  it.each(["0", "40", "100000", "  7  ", "1e3"])("accepts capacity %s", async (ok) => {
    const { user } = await openForm();
    await user.type(screen.getByLabelText("Name"), "Lot A");
    await drawSquare();
    await user.type(screen.getByLabelText("Capacity"), ok);
    expect(screen.queryByText(/whole number of people/)).toBeNull();
    expect(save()).toBeEnabled();
  });

  it("does not call the API when the form is submitted with a problem (Enter key)", async () => {
    const { user } = await openForm();
    await user.type(screen.getByLabelText("Name"), "Lot A{Enter}");
    expect(mCreate).not.toHaveBeenCalled();
  });

  it("shows the Watched-by picker only with more than one video session", async () => {
    await openForm();
    expect(screen.queryByLabelText("Watched by")).toBeNull();
    cleanup();
    resetMaps();
    const two = event({
      video_sessions: [
        { id: "vs1", drone_id: "d1", drone_name: "Drone One", stream_path: "a" },
        { id: "vs2", drone_id: "d2", drone_name: "Drone Two", stream_path: "b" },
      ],
    });
    const { user } = await setup(two);
    await user.click(screen.getByRole("button", { name: "Draw a new zone" }));
    expect(screen.getByLabelText("Watched by")).toHaveValue("vs1");
  });
});

describe("saving a new zone", () => {
  async function fill(ev: EventDetails = event()) {
    const ctx = await setup(ev);
    await ctx.user.click(screen.getByRole("button", { name: "Draw a new zone" }));
    await ctx.user.type(screen.getByLabelText("Name"), "  Lot A ");
    await drawSquare();
    return ctx;
  }
  const save = () => screen.getByRole("button", { name: "Save zone" });

  it("calls createZone with a null capacity, trimmed name and {latitude, longitude} corners", async () => {
    const { user } = await fill();
    await user.click(save());
    await waitFor(() => expect(mCreate).toHaveBeenCalledTimes(1));
    expect(mCreate).toHaveBeenCalledWith("tok", "evt1", "vs1", {
      name: "Lot A",
      type: "restricted",
      capacity: null,
      geo_polygon: [
        { latitude: 35.0001, longitude: -80.0001 },
        { latitude: 35.0001, longitude: -79.9999 },
        { latitude: 35.0, longitude: -79.9999 },
      ],
    });
  });

  it("sends a numeric capacity and the chosen type", async () => {
    const { user } = await fill();
    await user.selectOptions(screen.getByLabelText("Type"), "landing");
    await user.type(screen.getByLabelText("Capacity"), "250");
    await user.click(save());
    await waitFor(() => expect(mCreate).toHaveBeenCalled());
    const body = mCreate.mock.calls[0][3];
    expect(body.capacity).toBe(250);
    expect(typeof body.capacity).toBe("number");
    expect(body.type).toBe("landing");
  });

  it("sends capacity 0 as the number 0, not null", async () => {
    const { user } = await fill();
    await user.type(screen.getByLabelText("Capacity"), "0");
    await user.click(save());
    await waitFor(() => expect(mCreate).toHaveBeenCalled());
    expect(mCreate.mock.calls[0][3].capacity).toBe(0);
  });

  it("uses the video session picked in Watched by", async () => {
    const two = event({
      video_sessions: [
        { id: "vs1", drone_id: "d1", drone_name: "Drone One", stream_path: "a" },
        { id: "vs2", drone_id: "d2", drone_name: "Drone Two", stream_path: "b" },
      ],
    });
    const { user } = await fill(two);
    await user.selectOptions(screen.getByLabelText("Watched by"), "vs2");
    await user.click(save());
    await waitFor(() => expect(mCreate).toHaveBeenCalled());
    expect(mCreate.mock.calls[0][2]).toBe("vs2");
  });

  it("refreshes via onChanged and closes the form after saving", async () => {
    const { user, container } = await fill();
    await user.click(save());
    await waitFor(() => expect(screen.queryByLabelText("Name")).toBeNull());
    expect(onChanged).toHaveBeenCalledTimes(1);
    expect(mUpdate).not.toHaveBeenCalled();
    expect(cornerIcons(container)).toHaveLength(0);
  });

  it("disables the buttons while the request is in flight", async () => {
    let release!: () => void;
    mCreate.mockReturnValue(new Promise((r) => (release = () => r(zone()))));
    const { user } = await fill();
    await user.click(save());
    expect(save()).toBeDisabled();
    expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
    await act(async () => release());
    await waitFor(() => expect(screen.queryByLabelText("Name")).toBeNull());
  });
});

describe("API errors", () => {
  it.each([
    ["self-crossing", "Zone outline crosses itself."],
    ["tiny area", "Zone is too small (under 1 square metre)."],
  ])("shows the API's %s message and keeps the draft", async (_n, message) => {
    mCreate.mockRejectedValue(new Error(message));
    const { user, container } = await setup();
    await user.click(screen.getByRole("button", { name: "Draw a new zone" }));
    await user.type(screen.getByLabelText("Name"), "Bow tie");
    await user.type(screen.getByLabelText("Capacity"), "12");
    await drawSquare();
    await user.click(screen.getByRole("button", { name: "Save zone" }));

    expect(await screen.findByText(message)).toHaveClass("error");
    // Draft, form values and corners are all still there; nothing was refreshed.
    expect(screen.getByLabelText("Name")).toHaveValue("Bow tie");
    expect(screen.getByLabelText("Capacity")).toHaveValue("12");
    expect(corners()).toEqual(SQUARE);
    expect(cornerIcons(container)).toHaveLength(3);
    expect(onChanged).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Save zone" })).toBeEnabled();
  });

  it("falls back to a generic message for a non-Error rejection", async () => {
    mCreate.mockRejectedValue("boom");
    const { user } = await setup();
    await user.click(screen.getByRole("button", { name: "Draw a new zone" }));
    await user.type(screen.getByLabelText("Name"), "A");
    await drawSquare();
    await user.click(screen.getByRole("button", { name: "Save zone" }));
    expect(await screen.findByText("Request failed")).toBeInTheDocument();
  });

  it("clears the error on the next successful save", async () => {
    mCreate.mockRejectedValueOnce(new Error("Zone outline crosses itself."));
    const { user } = await setup();
    await user.click(screen.getByRole("button", { name: "Draw a new zone" }));
    await user.type(screen.getByLabelText("Name"), "A");
    await drawSquare();
    await user.click(screen.getByRole("button", { name: "Save zone" }));
    await screen.findByText("Zone outline crosses itself.");
    await user.click(screen.getByRole("button", { name: "Save zone" }));
    await waitFor(() => expect(screen.queryByLabelText("Name")).toBeNull());
    expect(screen.queryByText("Zone outline crosses itself.")).toBeNull();
    expect(mCreate).toHaveBeenCalledTimes(2);
  });

  it("keeps the draft when onChanged (the refresh) fails", async () => {
    onChanged.mockRejectedValue(new Error("Reload failed"));
    const { user } = await setup();
    await user.click(screen.getByRole("button", { name: "Draw a new zone" }));
    await user.type(screen.getByLabelText("Name"), "A");
    await drawSquare();
    await user.click(screen.getByRole("button", { name: "Save zone" }));
    expect(await screen.findByText("Reload failed")).toBeInTheDocument();
    expect(screen.getByLabelText("Name")).toHaveValue("A");
  });

  it("shows a failed delete and leaves the zone listed", async () => {
    mDelete.mockRejectedValue(new Error("Forbidden"));
    const { user } = await setup(event({ zones: [zone()] }));
    await user.click(screen.getByRole("button", { name: "Remove" }));
    expect(await screen.findByText("Forbidden")).toBeInTheDocument();
    expect(onChanged).not.toHaveBeenCalled();
    expect(screen.getByText(/Gate/)).toBeInTheDocument();
  });
});

describe("editing and removing an existing zone", () => {
  it("loads the zone into the form and its corners onto the map", async () => {
    const z = zone({ capacity: 30, type: "monitor" });
    const { user, container } = await setup(event({ zones: [z] }));
    await user.click(screen.getByRole("button", { name: "Edit" }));
    expect(screen.getByLabelText("Name")).toHaveValue("Gate");
    expect(screen.getByLabelText("Type")).toHaveValue("monitor");
    expect(screen.getByLabelText("Capacity")).toHaveValue("30");
    expect(screen.queryByLabelText("Watched by")).toBeNull();
    expect(cornerIcons(container)).toHaveLength(3);
    expect(corners()).toEqual([
      [35.0101, -80.0001],
      [35.0101, -79.9999],
      [35.0099, -79.9999],
    ]);
  });

  it("calls updateZone (not createZone) with the edited body and refreshes", async () => {
    const { user } = await setup(event({ zones: [zone({ capacity: 30 })] }));
    await user.click(screen.getByRole("button", { name: "Edit" }));
    await user.clear(screen.getByLabelText("Name"));
    await user.type(screen.getByLabelText("Name"), "Back gate");
    await user.clear(screen.getByLabelText("Capacity"));
    const moved = cornerMarkers(lastMap())[0];
    act(() => {
      moved.setLatLng([35.02, -80.02]);
      moved.fire("dragend");
    });
    clickMap(35.03, -80.03);
    await user.click(screen.getByRole("button", { name: "Save zone" }));

    await waitFor(() => expect(mUpdate).toHaveBeenCalledTimes(1));
    expect(mUpdate).toHaveBeenCalledWith("tok", "evt1", "z1", {
      name: "Back gate",
      type: "monitor",
      capacity: null,
      geo_polygon: [
        { latitude: 35.02, longitude: -80.02 },
        { latitude: 35.0101, longitude: -79.9999 },
        { latitude: 35.0099, longitude: -79.9999 },
        { latitude: 35.03, longitude: -80.03 },
      ],
    });
    expect(mCreate).not.toHaveBeenCalled();
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.queryByLabelText("Name")).toBeNull());
  });

  it("falls back to restricted for a zone type the editor does not know", async () => {
    const { user } = await setup(event({ zones: [zone({ type: "weird" as Zone["type"] })] }));
    await user.click(screen.getByRole("button", { name: "Edit" }));
    expect(screen.getByLabelText("Type")).toHaveValue("restricted");
  });

  it("offers no Edit for a zone with only a frame outline, but still Remove", async () => {
    await setup(event({ zones: [zone({ geo_polygon: null, polygon: [[0, 0], [1, 0], [1, 1]] })] }));
    expect(screen.queryByRole("button", { name: "Edit" })).toBeNull();
    expect(screen.getByText(/frame outline only/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Remove" })).toBeInTheDocument();
  });

  it("Cancel while editing leaves the zone untouched", async () => {
    const { user } = await setup(event({ zones: [zone()] }));
    await user.click(screen.getByRole("button", { name: "Edit" }));
    await user.type(screen.getByLabelText("Name"), "xx");
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(mUpdate).not.toHaveBeenCalled();
    expect(screen.getByText(/Gate/)).toBeInTheDocument();
  });

  it("deletes after confirmation, calls deleteZone and refreshes via onChanged", async () => {
    const { user } = await setup(event({ zones: [zone()] }));
    await user.click(screen.getByRole("button", { name: "Remove" }));
    expect(window.confirm).toHaveBeenCalledWith('Remove zone "Gate"? Alerts already raised in it stay.');
    await waitFor(() => expect(mDelete).toHaveBeenCalledWith("tok", "evt1", "z1"));
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
  });

  it("does nothing when the confirmation is declined", async () => {
    vi.mocked(window.confirm).mockReturnValue(false);
    const { user } = await setup(event({ zones: [zone()] }));
    await user.click(screen.getByRole("button", { name: "Remove" }));
    expect(mDelete).not.toHaveBeenCalled();
    expect(onChanged).not.toHaveBeenCalled();
  });
});

describe("the list, nearest-station labels and Go to", () => {
  it("labels each zone with its type or capacity and the nearest station", async () => {
    const near = zone({ id: "za", name: "Gate", capacity: null, type: "restricted" });
    const far = zone({
      id: "zb",
      name: "Plaza",
      capacity: 80,
      geo_polygon: geo([
        [35.0001, -80.0001],
        [35.0001, -79.9999],
        [35.0, -79.9999],
      ]),
    });
    await setup(event({ zones: [near, far] }));
    const items = await screen.findAllByRole("listitem");
    // Gate sits at 35.01 (South Lot); Plaza at 35.0 (North Lot).
    await waitFor(() => expect(items[0]).toHaveTextContent("Gate · restricted · near South Lot"));
    expect(items[1]).toHaveTextContent("Plaza · crowd, up to 80 · near North Lot");
  });

  it("omits the station label when no stations load", async () => {
    mStations.mockRejectedValue(new Error("down"));
    const { container } = render(
      <ZonesPanel token="tok" event={event({ zones: [zone()] })} drones={[]} onChanged={onChanged} onClose={vi.fn()} />,
    );
    await waitFor(() => expect(mStations).toHaveBeenCalled());
    // The map still opens on the zone.
    await waitFor(() => expect(maps.length).toBe(1));
    expect(container.querySelector("li")).toHaveTextContent("Gate · monitor");
    expect(container.querySelector("li")).not.toHaveTextContent("near");
  });

  it("lists drones (live) first and then stations in Go to", async () => {
    await setup(event(), [flyingDrone]);
    const select = await screen.findByLabelText("Go to");
    await waitFor(() => expect(within(select).getAllByRole("option")).toHaveLength(4));
    const labels = within(select).getAllByRole("option").map((o) => o.textContent);
    expect(labels).toEqual(["Pick a station or the drone", "Drone One (live)", "North Lot", "South Lot"]);
  });

  it("leaves out drones that are offline, without a pose, or not in this event", async () => {
    const drones: Drone[] = [
      { ...flyingDrone, id: "d1", online: false },
      { ...flyingDrone, id: "d2", name: "Other", telemetry: flyingDrone.telemetry },
      { ...flyingDrone, id: "d3", name: "NoPose", telemetry: { latitude: 1 } },
    ];
    await setup(event(), drones);
    const select = await screen.findByLabelText("Go to");
    await waitFor(() => expect(within(select).getAllByRole("option")).toHaveLength(3));
    expect(within(select).queryByText(/live/)).toBeNull();
  });

  it("hides Go to when there is nothing to go to", async () => {
    mStations.mockResolvedValue([]);
    render(<ZonesPanel token="tok" event={event()} drones={[]} onChanged={onChanged} onClose={vi.fn()} />);
    await waitFor(() => expect(mStations).toHaveBeenCalled());
    expect(screen.queryByLabelText("Go to")).toBeNull();
    expect(screen.getByText("Waiting for the drone's position…")).toBeInTheDocument();
  });

  it("flies the map to the picked station, every time it is picked", async () => {
    const { user } = await setup();
    const select = await screen.findByLabelText("Go to");
    await waitFor(() => expect(within(select).getAllByRole("option")).toHaveLength(3));
    const fly = vi.spyOn(lastMap(), "flyTo").mockReturnValue(lastMap());
    await user.selectOptions(select, "station:s2");
    expect(fly).toHaveBeenCalledTimes(1);
    expect(fly.mock.calls[0][0]).toEqual([35.01, -80.0]);
    expect(fly.mock.calls[0][1]).toBeGreaterThanOrEqual(18);
    // The select snaps back to the placeholder so the same place can be picked again.
    expect(select).toHaveValue("");
    await user.selectOptions(select, "station:s2");
    expect(fly).toHaveBeenCalledTimes(2);
  });

  it("flies to a flying drone's position", async () => {
    const { user } = await setup(event(), [flyingDrone]);
    const select = await screen.findByLabelText("Go to");
    await waitFor(() => expect(within(select).getAllByRole("option")).toHaveLength(4));
    const fly = vi.spyOn(lastMap(), "flyTo").mockReturnValue(lastMap());
    await user.selectOptions(select, "drone:d1");
    expect(fly.mock.calls[0][0]).toEqual([35.005, -80.0]);
  });

  it("calls the Close handler", async () => {
    const onClose = vi.fn();
    const user = userEvent.setup();
    render(<ZonesPanel token="tok" event={event()} drones={[]} onChanged={onChanged} onClose={onClose} />);
    await user.click(screen.getByRole("button", { name: "Close" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
