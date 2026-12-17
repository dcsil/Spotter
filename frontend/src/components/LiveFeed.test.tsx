// @vitest-environment jsdom
import "@testing-library/jest-dom/vitest";
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Zone } from "../api/types";
import LiveFeed, { clockText, feedMessages, hlsUrl, PROBE_MS, type FeedStatus } from "./LiveFeed";

const { FakeHls, players } = vi.hoisted(() => {
  const players: InstanceType<typeof FakeHls>[] = [];
  class FakeHls {
    static isSupported = vi.fn(() => true);
    static Events = { ERROR: "hlsError", MANIFEST_PARSED: "hlsManifestParsed" };
    static ErrorTypes = { NETWORK_ERROR: "networkError", MEDIA_ERROR: "mediaError", OTHER_ERROR: "otherError" };
    static ErrorDetails = { BUFFER_STALLED_ERROR: "bufferStalledError" };
    latency = 0;
    handlers = new Map<string, ((event: string, data: unknown) => void)[]>();
    loadSource = vi.fn();
    attachMedia = vi.fn();
    startLoad = vi.fn();
    stopLoad = vi.fn();
    recoverMediaError = vi.fn();
    destroy = vi.fn();
    constructor() {
      players.push(this);
    }
    on(event: string, fn: (event: string, data: unknown) => void) {
      this.handlers.set(event, [...(this.handlers.get(event) ?? []), fn]);
    }
    emit(event: string, data: unknown = {}) {
      for (const fn of this.handlers.get(event) ?? []) fn(event, data);
    }
  }
  return { FakeHls, players };
});

vi.mock("hls.js", () => ({ default: FakeHls }));

// The overlay's projection has its own tests; here it only matters whether it is shown.
vi.mock("./ZoneOverlay", () => ({ default: () => <svg aria-label="Zones on the video" /> }));

const fetchMock = vi.fn<typeof fetch>();
const respond = (ok: boolean) => fetchMock.mockResolvedValue(new Response(null, { status: ok ? 200 : 404 }));

const zone: Zone = {
  id: "z1",
  name: "Gate",
  type: "restricted",
  video_session_id: "vs1",
  polygon: null,
  geo_polygon: [
    { latitude: 35.0101, longitude: -80.0001 },
    { latitude: 35.0101, longitude: -79.9999 },
    { latitude: 35.0099, longitude: -79.9999 },
  ],
  pin_x: null,
  pin_y: null,
  capacity: null,
  revision: 1,
};

let onStatusChange: ReturnType<typeof vi.fn<(s: FeedStatus) => void>>;

function setup(streamPath: string | null | undefined = "drone1", zones: Zone[] = []) {
  const utils = render(<LiveFeed streamPath={streamPath} zones={zones} onStatusChange={onStatusChange} />);
  const video = utils.container.querySelector("video")!;
  return { ...utils, video };
}

const player = () => players[players.length - 1];
const fatal = (type: string, details = "fragLoadError") =>
  act(() => player().emit(FakeHls.Events.ERROR, { fatal: true, type, details }));
const manifestParsed = () => act(() => player().emit(FakeHls.Events.MANIFEST_PARSED));
const startsPlaying = (video: HTMLVideoElement) => act(() => void video.dispatchEvent(new Event("playing")));
const advance = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));
const message = () => screen.queryByRole("status")?.textContent ?? null;

/** Plays, as hls.js would on a stream that is up: manifest loaded, then the video starts. */
function playLive(video: HTMLVideoElement) {
  manifestParsed();
  startsPlaying(video);
}

beforeEach(() => {
  vi.useFakeTimers();
  players.length = 0;
  FakeHls.isSupported.mockReturnValue(true);
  onStatusChange = vi.fn();
  vi.stubGlobal("fetch", fetchMock);
  respond(false);
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => {});
  vi.spyOn(HTMLMediaElement.prototype, "load").mockImplementation(() => {});
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

describe("status without a stream", () => {
  it("says no drone is assigned and never starts a player or sets a video src", async () => {
    const { video } = setup(null);
    expect(message()).toBe("No drone assigned to this event.");
    expect(players).toHaveLength(0);
    expect(video).not.toHaveAttribute("src");
    expect(video.querySelector("source")).toBeNull();
    await advance(PROBE_MS * 3);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(onStatusChange).toHaveBeenLastCalledWith("none");
  });

  it("says it is connecting while the event is still loading, without a player", () => {
    render(<LiveFeed onStatusChange={onStatusChange} />);
    expect(message()).toBe("Connecting to live video…");
    expect(players).toHaveLength(0);
  });

  it("says the browser can't play HLS, and does not retry", async () => {
    FakeHls.isSupported.mockReturnValue(false);
    setup();
    expect(message()).toBe("This browser can't play the live video.");
    expect(players).toHaveLength(0);
    await advance(PROBE_MS * 3);
    expect(fetchMock).not.toHaveBeenCalled();
    expect(onStatusChange).toHaveBeenLastCalledWith("unsupported");
  });
});

describe("connecting and playing", () => {
  it("loads the session's HLS playlist into the video and says it is connecting", () => {
    const { video } = setup();
    expect(message()).toBe("Connecting to live video…");
    expect(onStatusChange).toHaveBeenLastCalledWith("connecting");
    expect(players).toHaveLength(1);
    expect(player().loadSource).toHaveBeenCalledWith(hlsUrl("drone1"));
    expect(player().attachMedia).toHaveBeenCalledWith(video);
  });

  it("clears the message and reports playing once the video plays", () => {
    const { video } = setup();
    playLive(video);
    expect(message()).toBeNull();
    expect(onStatusChange).toHaveBeenLastCalledWith("playing");
    expect(video).not.toHaveClass("dimmed");
  });

  it("drops the player and says no drone when the stream_path goes away", () => {
    const { video, rerender } = setup();
    playLive(video);
    rerender(<LiveFeed streamPath={null} onStatusChange={onStatusChange} />);
    expect(player().destroy).toHaveBeenCalled();
    expect(message()).toBe("No drone assigned to this event.");
  });
});

describe("stale frame and event errors", () => {
  it("dims the video and clears the old frame when the stream changes or goes away", () => {
    const { video, rerender } = setup();
    playLive(video);
    expect(video).not.toHaveClass("dimmed");
    const load = vi.mocked(HTMLMediaElement.prototype.load);
    load.mockClear();
    rerender(<LiveFeed streamPath="drone2" onStatusChange={onStatusChange} />);
    expect(video).toHaveClass("dimmed");
    expect(load).toHaveBeenCalledTimes(1);
    expect(message()).toBe("Connecting to live video…");
    playLive(video);
    expect(video).not.toHaveClass("dimmed");
    rerender(<LiveFeed streamPath={null} onStatusChange={onStatusChange} />);
    expect(video).toHaveClass("dimmed");
    expect(load).toHaveBeenCalledTimes(2);
  });

  it("keeps the last frame when the stream is lost", () => {
    const { video } = setup();
    playLive(video);
    const load = vi.mocked(HTMLMediaElement.prototype.load);
    load.mockClear();
    fatal(FakeHls.ErrorTypes.NETWORK_ERROR);
    fatal(FakeHls.ErrorTypes.NETWORK_ERROR);
    expect(video).toHaveClass("dimmed");
    expect(load).not.toHaveBeenCalled();
  });

  it("says the event details are unavailable when the event failed to load", () => {
    const { container, rerender } = render(<LiveFeed onStatusChange={onStatusChange} />);
    const video = container.querySelector("video")!;
    expect(message()).toBe("Connecting to live video…");
    rerender(<LiveFeed failed onStatusChange={onStatusChange} />);
    expect(message()).toBe("Event details unavailable.");
    expect(onStatusChange).toHaveBeenLastCalledWith("unavailable");
    expect(video).toHaveClass("dimmed");
    expect(players).toHaveLength(0);
  });
});

describe("stream not up yet", () => {
  it("shows the waiting message, keeps checking every 5 s, and plays once the stream appears", async () => {
    const { video } = setup();
    fatal(FakeHls.ErrorTypes.NETWORK_ERROR, "manifestLoadError");
    expect(message()).toBe("No live video. Waiting for the drone to stream…");
    expect(onStatusChange).toHaveBeenLastCalledWith("waiting");
    // A missing playlist can't be fixed with startLoad; the player stops and the page checks instead.
    expect(player().startLoad).not.toHaveBeenCalled();
    expect(player().stopLoad).toHaveBeenCalled();

    expect(fetchMock).not.toHaveBeenCalled();
    await advance(PROBE_MS);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe(hlsUrl("drone1"));
    await advance(PROBE_MS);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(players).toHaveLength(1);
    expect(message()).toBe("No live video. Waiting for the drone to stream…");

    respond(true);
    await advance(PROBE_MS);
    expect(players).toHaveLength(2);
    expect(players[0].destroy).toHaveBeenCalled();
    expect(player().loadSource).toHaveBeenCalledWith(hlsUrl("drone1"));
    expect(player().attachMedia).toHaveBeenCalledWith(video);
    // Still waiting until the picture actually moves.
    expect(message()).toBe("No live video. Waiting for the drone to stream…");

    playLive(video);
    expect(message()).toBeNull();
    expect(onStatusChange).toHaveBeenLastCalledWith("playing");
    await advance(PROBE_MS * 3);
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });

  it("keeps waiting when the playlist answers but the new player fails again", async () => {
    setup();
    fatal(FakeHls.ErrorTypes.NETWORK_ERROR, "manifestLoadError");
    respond(true);
    await advance(PROBE_MS);
    expect(players).toHaveLength(2);
    respond(false);
    fatal(FakeHls.ErrorTypes.NETWORK_ERROR, "manifestLoadError");
    expect(message()).toBe("No live video. Waiting for the drone to stream…");
    await advance(PROBE_MS);
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("treats an unreachable server like a missing stream", async () => {
    setup();
    fetchMock.mockRejectedValue(new TypeError("Failed to fetch"));
    fatal(FakeHls.ErrorTypes.NETWORK_ERROR, "manifestLoadError");
    await advance(PROBE_MS * 2);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(players).toHaveLength(1);
    expect(message()).toBe("No live video. Waiting for the drone to stream…");
  });

  it("stops checking once unmounted", async () => {
    const { unmount } = setup();
    fatal(FakeHls.ErrorTypes.NETWORK_ERROR, "manifestLoadError");
    unmount();
    expect(player().destroy).toHaveBeenCalled();
    await advance(PROBE_MS * 3);
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe("stream drops while playing", () => {
  it("reloads once in place, then says it is reconnecting and plays again when the stream is back", async () => {
    const { video } = setup();
    playLive(video);

    fatal(FakeHls.ErrorTypes.NETWORK_ERROR);
    expect(player().startLoad).toHaveBeenCalledTimes(1);
    expect(message()).toBeNull();

    fatal(FakeHls.ErrorTypes.NETWORK_ERROR);
    expect(message()).toBe("Live video lost. Reconnecting…");
    expect(onStatusChange).toHaveBeenLastCalledWith("lost");
    // The last frame stays on screen, paused and dimmed.
    expect(player().stopLoad).toHaveBeenCalled();
    expect(player().destroy).not.toHaveBeenCalled();
    expect(HTMLMediaElement.prototype.pause).toHaveBeenCalled();
    expect(video).toHaveClass("dimmed");

    await advance(PROBE_MS);
    expect(message()).toBe("Live video lost. Reconnecting…");
    respond(true);
    await advance(PROBE_MS);
    expect(players).toHaveLength(2);
    // Still lost while the new player connects.
    expect(message()).toBe("Live video lost. Reconnecting…");

    playLive(video);
    expect(message()).toBeNull();
    expect(video).not.toHaveClass("dimmed");
    expect(onStatusChange).toHaveBeenLastCalledWith("playing");
  });

  it("ignores a late 'playing' from the stopped player", () => {
    const { video } = setup();
    playLive(video);
    fatal(FakeHls.ErrorTypes.NETWORK_ERROR);
    fatal(FakeHls.ErrorTypes.NETWORK_ERROR);
    startsPlaying(video);
    expect(message()).toBe("Live video lost. Reconnecting…");
  });

  it("allows another in-place reload after the video has played again", () => {
    const { video } = setup();
    playLive(video);
    fatal(FakeHls.ErrorTypes.NETWORK_ERROR);
    startsPlaying(video);
    fatal(FakeHls.ErrorTypes.NETWORK_ERROR);
    expect(player().startLoad).toHaveBeenCalledTimes(2);
    expect(message()).toBeNull();
  });

  it("ignores non-fatal errors that are not a stall", () => {
    const { video } = setup();
    playLive(video);
    act(() => player().emit(FakeHls.Events.ERROR, { fatal: false, type: FakeHls.ErrorTypes.NETWORK_ERROR }));
    expect(player().startLoad).not.toHaveBeenCalled();
    expect(message()).toBeNull();
  });

  it("says the stream stalled instead of staying live, then plays again", () => {
    const { video } = setup();
    playLive(video);
    act(() =>
      player().emit(FakeHls.Events.ERROR, {
        fatal: false,
        type: FakeHls.ErrorTypes.MEDIA_ERROR,
        details: FakeHls.ErrorDetails.BUFFER_STALLED_ERROR,
      }),
    );
    expect(message()).toBe("Live video stalled.");
    expect(onStatusChange).toHaveBeenLastCalledWith("stalled");
    expect(video).toHaveClass("dimmed");
    expect(player().stopLoad).not.toHaveBeenCalled();
    startsPlaying(video);
    expect(message()).toBeNull();
    expect(onStatusChange).toHaveBeenLastCalledWith("playing");
  });

  it("treats the video waiting as a stall only after it has been playing", () => {
    const { video } = setup();
    act(() => void video.dispatchEvent(new Event("waiting")));
    expect(onStatusChange).toHaveBeenLastCalledWith("connecting");
    playLive(video);
    act(() => void video.dispatchEvent(new Event("waiting")));
    expect(onStatusChange).toHaveBeenLastCalledWith("stalled");
    expect(message()).toBe("Live video stalled.");
  });
});

describe("decode errors", () => {
  it("retries a decode error once before showing a message", () => {
    const { video } = setup();
    playLive(video);
    fatal(FakeHls.ErrorTypes.MEDIA_ERROR, "bufferAppendError");
    expect(player().recoverMediaError).toHaveBeenCalledTimes(1);
    expect(message()).toBeNull();

    fatal(FakeHls.ErrorTypes.MEDIA_ERROR, "bufferAppendError");
    expect(player().recoverMediaError).toHaveBeenCalledTimes(1);
    expect(message()).toBe("Live video lost. Reconnecting…");
  });

  it("gives up straight away on other fatal errors", () => {
    setup();
    fatal(FakeHls.ErrorTypes.OTHER_ERROR, "internalException");
    expect(player().recoverMediaError).not.toHaveBeenCalled();
    expect(player().startLoad).not.toHaveBeenCalled();
    expect(message()).toBe("No live video. Waiting for the drone to stream…");
  });
});

describe("never a clip", () => {
  it("only ever loads the HLS playlist, in every state", async () => {
    const { video, rerender } = setup();
    fatal(FakeHls.ErrorTypes.NETWORK_ERROR, "manifestLoadError");
    respond(true);
    await advance(PROBE_MS);
    playLive(video);
    fatal(FakeHls.ErrorTypes.MEDIA_ERROR);
    fatal(FakeHls.ErrorTypes.MEDIA_ERROR);
    await advance(PROBE_MS);
    rerender(<LiveFeed streamPath={null} onStatusChange={onStatusChange} />);
    FakeHls.isSupported.mockReturnValue(false);
    rerender(<LiveFeed streamPath="drone2" onStatusChange={onStatusChange} />);

    const loaded = [...players.flatMap((p) => p.loadSource.mock.calls.map((c) => c[0])), ...fetchMock.mock.calls.map((c) => c[0])];
    expect(loaded.length).toBeGreaterThan(0);
    for (const url of loaded) expect(url).toMatch(/\/index\.m3u8$/);
    expect(video).not.toHaveAttribute("src");
    expect(document.querySelector("video[src], source")).toBeNull();
    expect(onStatusChange.mock.calls.map((c) => c[0])).toEqual(["connecting", "waiting", "playing", "lost", "none", "unsupported"]);
    for (const status of Object.keys(feedMessages)) expect(feedMessages[status as keyof typeof feedMessages]).not.toMatch(/clip/i);
  });
});

describe("zones on the video", () => {
  const overlay = () => screen.queryByLabelText("Zones on the video");
  const toggle = () => screen.queryByLabelText("Zones on video");

  it("shows the zones and the toggle only while the video plays", () => {
    const { video } = setup("drone1", [zone]);
    expect(overlay()).toBeNull();
    expect(toggle()).toBeNull();
    playLive(video);
    expect(overlay()).toBeInTheDocument();
    expect(toggle()).toBeChecked();
    fatal(FakeHls.ErrorTypes.NETWORK_ERROR);
    fatal(FakeHls.ErrorTypes.NETWORK_ERROR);
    expect(overlay()).toBeNull();
    expect(toggle()).toBeNull();
  });

  it("hides the zones when the toggle is unticked", () => {
    const { video } = setup("drone1", [zone]);
    playLive(video);
    act(() => toggle()!.click());
    expect(overlay()).toBeNull();
    expect(toggle()).not.toBeChecked();
  });

  it("offers no toggle without ground zones", () => {
    const { video } = setup("drone1", [{ ...zone, geo_polygon: null }]);
    playLive(video);
    expect(toggle()).toBeNull();
  });
});

describe("dev clock", () => {
  it("formats the local time as HH:MM:SS.mmm", () => {
    expect(clockText(new Date(2026, 11, 10, 9, 4, 5, 7))).toBe("09:04:05.007");
    expect(clockText(new Date(2026, 11, 10, 23, 59, 59, 999))).toBe("23:59:59.999");
  });

  it("shows the computer's clock and the player's latency next to the video, and keeps ticking", async () => {
    vi.setSystemTime(new Date(2026, 11, 10, 15, 4, 5, 67));
    const { video } = setup();
    const clock = screen.getByLabelText("Dev clock");
    expect(clock).toHaveTextContent("15:04:05.067 · latency —");
    playLive(video);
    player().latency = 1.834;
    await advance(1000);
    expect(clock).toHaveTextContent(/^15:04:06\.\d{3} · latency 1\.83 s$/);
  });
});
