import { beforeEach, expect, test, vi } from "vitest";

import { get, post, refresh, signIn, whenSignedOut } from "../src/api/client";

const USER = { id: "u1", name: "Hira Javed", email: "h@example.com", role: "officer" };
const token = (value: string) =>
  Response.json({ access_token: value, token_type: "bearer", expires_in: 300, user: USER });
const refused = () => Response.json({ detail: "sign in first" }, { status: 401 });

const fetchMock = vi.fn<typeof fetch>();
const sentToken = (call: number) =>
  (fetchMock.mock.calls[call]?.[1]?.headers as Headers).get("Authorization");

beforeEach(async () => {
  fetchMock.mockReset();
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockResolvedValueOnce(token("first"));
  await signIn("h@example.com", "secret");
  fetchMock.mockClear();
});

test("an expired token is replaced and the request sent again", async () => {
  fetchMock
    .mockResolvedValueOnce(refused())
    .mockResolvedValueOnce(token("second"))
    .mockResolvedValueOnce(Response.json(["case"]));

  expect(await get("/cases")).toEqual(["case"]);

  expect(sentToken(0)).toBe("Bearer first");
  expect(fetchMock.mock.calls[1]?.[0]).toBe("/api/auth/refresh");
  expect(sentToken(2)).toBe("Bearer second");
});

test("an ended session is reported", async () => {
  const signedOut = vi.fn();
  whenSignedOut(signedOut);
  fetchMock.mockImplementation(async () => refused());

  await expect(get("/cases")).rejects.toThrow("Sign in first");

  expect(signedOut).toHaveBeenCalledOnce();
});

test("requests at the same time share one refresh", async () => {
  fetchMock.mockResolvedValueOnce(token("second"));

  await Promise.all([refresh(), refresh()]);

  expect(fetchMock).toHaveBeenCalledOnce();
});

test("the server's reason for a refusal is passed on", async () => {
  fetchMock.mockResolvedValueOnce(
    Response.json({ detail: "the reply has changed since you opened it" }, { status: 409 }),
  );

  await expect(post("/drafts/1/approve", {})).rejects.toMatchObject({
    status: 409,
    message: "The reply has changed since you opened it",
  });
});
