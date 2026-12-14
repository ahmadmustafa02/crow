import type { AccessToken, User } from "./types";

const UNREACHABLE = "Crow cannot be reached. Trying again.";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

// Kept in memory only. Reloading the page gets a new one from the refresh cookie, which
// scripts cannot read.
let accessToken: string | null = null;
let refreshing: Promise<User | null> | null = null;
let onSignedOut: () => void = () => {};

export function whenSignedOut(callback: () => void): void {
  onSignedOut = callback;
}

export async function signIn(email: string, password: string): Promise<User> {
  const response = await send("/auth/sign-in", "POST", { email, password });
  return keep((await response.json()) as AccessToken);
}

export async function signOut(): Promise<void> {
  await send("/auth/sign-out", "POST");
  accessToken = null;
}

/**
 * Get a new access token, or null if the session has ended. Requests that need one at the
 * same time share a single call. The server does not count this as activity.
 */
export function refresh(): Promise<User | null> {
  refreshing ??= send("/auth/refresh", "POST")
    .then(async (response) => keep((await response.json()) as AccessToken))
    .catch((error: unknown) => {
      if (error instanceof ApiError && error.status === 401) {
        accessToken = null;
        return null;
      }
      throw error;
    })
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

export async function get<T>(path: string): Promise<T> {
  return (await (await authorised(path, "GET")).json()) as T;
}

export async function post<T>(path: string, body?: unknown): Promise<T> {
  return (await (await authorised(path, "POST", body)).json()) as T;
}

export async function put<T>(path: string, body: unknown): Promise<T> {
  return (await (await authorised(path, "PUT", body)).json()) as T;
}

export async function getFile(path: string): Promise<Blob> {
  return (await authorised(path, "GET")).blob();
}

async function authorised(path: string, method: string, body?: unknown): Promise<Response> {
  try {
    return await send(path, method, body);
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 401) throw error;
    // The token ran out. A refused request did nothing, so it is safe to send again.
    if ((await refresh()) === null) {
      onSignedOut();
      throw error;
    }
    return send(path, method, body);
  }
}

async function send(path: string, method: string, body?: unknown): Promise<Response> {
  const headers = new Headers();
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  if (body !== undefined) headers.set("Content-Type", "application/json");
  let response: Response;
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, UNREACHABLE);
  }
  if (!response.ok) throw new ApiError(response.status, await explain(response));
  return response;
}

async function explain(response: Response): Promise<string> {
  // Sent by the proxy in front of the API, which is what people see when it is down.
  if ([502, 503, 504].includes(response.status)) return UNREACHABLE;
  const body: unknown = await response.json().catch(() => null);
  const detail = body && typeof body === "object" && "detail" in body ? body.detail : null;
  if (typeof detail === "string") return detail.charAt(0).toUpperCase() + detail.slice(1);
  return response.status >= 500
    ? "Crow could not do that. Try again in a moment."
    : "That request was not accepted.";
}

function keep(token: AccessToken): User {
  accessToken = token.access_token;
  return token.user;
}
