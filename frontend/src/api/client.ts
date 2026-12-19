import type {
  Drone,
  DroneTask,
  EventDetails,
  Incident,
  PoseInput,
  Station,
  Supervisor,
  TokenResponse,
  Zone,
  ZoneInput,
} from "./types";

const apiUrl = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

let onUnauthorized: () => void = () => {};

/** Called on any 401 from an authenticated request; the auth provider uses it to log out. */
export function setUnauthorizedHandler(handler: () => void) {
  onUnauthorized = handler;
}

async function request(
  path: string,
  options: { token?: string; method?: string; body?: unknown } = {},
): Promise<Response> {
  const headers: Record<string, string> = {};
  if (options.token) headers.Authorization = `Bearer ${options.token}`;
  if (options.body !== undefined) headers["Content-Type"] = "application/json";

  const response = await fetch(`${apiUrl}${path}`, {
    method: options.method ?? "GET",
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  });

  if (!response.ok) {
    if (response.status === 401 && options.token) onUnauthorized();
    let message = `${response.status} ${response.statusText}`;
    try {
      const data = await response.json();
      if (typeof data.detail === "string") message = data.detail;
    } catch {
      // keep the status text
    }
    throw new ApiError(response.status, message);
  }
  return response;
}

async function json<T>(
  path: string,
  options?: Parameters<typeof request>[1],
): Promise<T> {
  return (await request(path, options)).json() as Promise<T>;
}

export function login(email: string, password: string) {
  return json<TokenResponse>("/v1/auth/login", {
    method: "POST",
    body: { email, password },
  });
}

export function getMe(token: string) {
  return json<Supervisor>("/v1/auth/me", { token });
}

export function getEvent(token: string, eventId: string) {
  return json<EventDetails>(`/v1/events/${eventId}`, { token });
}

export function listStations(token: string, eventId: string) {
  return json<Station[]>(`/v1/events/${eventId}/stations`, { token });
}

export function createZone(token: string, eventId: string, videoSessionId: string, zone: ZoneInput) {
  return json<Zone>(`/v1/events/${eventId}/zones`, {
    token,
    method: "POST",
    body: { ...zone, video_session_id: videoSessionId },
  });
}

export function updateZone(token: string, eventId: string, zoneId: string, zone: ZoneInput) {
  return json<Zone>(`/v1/events/${eventId}/zones/${zoneId}`, { token, method: "PUT", body: zone });
}

export async function deleteZone(token: string, eventId: string, zoneId: string) {
  await request(`/v1/events/${eventId}/zones/${zoneId}`, { token, method: "DELETE" });
}

export function listDrones(token: string) {
  return json<Drone[]>("/v1/drones", { token });
}

export function createTask(token: string, droneId: string, target: { station_id: string } | { pose: PoseInput }) {
  return json<DroneTask>(`/v1/drones/${droneId}/tasks`, {
    token,
    method: "POST",
    body: target,
  });
}

export function listNewIncidents(token: string, eventId: string) {
  return json<Incident[]>(
    `/v1/incidents?status=new&event_id=${encodeURIComponent(eventId)}`,
    { token },
  );
}

export function markSeen(token: string, id: string) {
  return json<Incident>(`/v1/incidents/${id}/seen`, { token, method: "POST" });
}

export function dispatchIncident(token: string, id: string) {
  return json<Incident>(`/v1/incidents/${id}/dispatch`, {
    token,
    method: "POST",
  });
}

export function dismissIncident(
  token: string,
  id: string,
  reason: string | null,
) {
  return json<Incident>(`/v1/incidents/${id}/dismiss`, {
    token,
    method: "POST",
    body: { reason },
  });
}

export async function getMapImageBlob(
  token: string,
  eventId: string,
  videoSessionId: string,
) {
  return (
    await request(
      `/v1/events/${eventId}/video-sessions/${videoSessionId}/map-image`,
      { token },
    )
  ).blob();
}

export async function getSnapshotBlob(token: string, id: string) {
  return (await request(`/v1/incidents/${id}/snapshot`, { token })).blob();
}

export async function getCropBlob(token: string, id: string) {
  return (await request(`/v1/incidents/${id}/crop`, { token })).blob();
}
