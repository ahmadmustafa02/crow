export const DESIGNS = { watcher: "Watcher", light: "Light" } as const;
export type Design = keyof typeof DESIGNS;

const KEY = "crow.sign-in-design";

/** The design this browser chose last. Storage can be blocked, and then it is the first one. */
export function loadDesign(): Design {
  try {
    return localStorage.getItem(KEY) === "light" ? "light" : "watcher";
  } catch {
    return "watcher";
  }
}

export function saveDesign(design: Design) {
  try {
    localStorage.setItem(KEY, design);
  } catch {
    // The choice lasts until the page is reloaded.
  }
}
