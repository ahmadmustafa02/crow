import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";

import { SignIn } from "../src/pages/SignIn";

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.unstubAllGlobals();
});

const open = () => render(<SignIn notice={null} onSignedIn={() => undefined} />);

test("switching the design keeps what was typed and is remembered", async () => {
  const page = open();
  await userEvent.type(screen.getByLabelText("Work email"), "officer@kestrelpay.example");
  await userEvent.click(screen.getByRole("button", { name: "Light" }));

  expect(screen.getByRole("heading", { name: "Welcome back" })).toBeTruthy();
  expect(screen.getByLabelText<HTMLInputElement>("Work email").value).toBe(
    "officer@kestrelpay.example",
  );

  page.unmount();
  open();
  expect(screen.getByRole("heading", { name: "Welcome back" })).toBeTruthy();
});

test("the crow closes its eye for a hidden password and opens it for a shown one", async () => {
  const { container } = open();
  const isClosed = () => container.querySelector(".eye-closed") !== null;
  expect(isClosed()).toBe(false);

  await userEvent.click(screen.getByLabelText("Password", { selector: "input" }));
  expect(isClosed()).toBe(true);

  await userEvent.click(screen.getByRole("button", { name: "Show password" }));
  expect(isClosed()).toBe(false);
});

test("a refused sign-in says why and lets the person try again", async () => {
  const refusal = { detail: "The email or password is wrong, or the account is unavailable." };
  vi.stubGlobal("fetch", async () => Response.json(refusal, { status: 401 }));
  open();
  await userEvent.type(screen.getByLabelText("Work email"), "officer@kestrelpay.example");
  await userEvent.type(screen.getByLabelText("Password", { selector: "input" }), "wrong");
  await userEvent.click(screen.getByRole("button", { name: "Sign in" }));

  expect((await screen.findByRole("alert")).textContent).toBe(refusal.detail);
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Sign in" }).disabled).toBe(false);
});
