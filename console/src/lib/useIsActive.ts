import { useEffect, useState } from "react";

const MINUTE_MS = 60_000;
const SIGNS = ["pointermove", "pointerdown", "keydown", "wheel"] as const;

/**
 * Whether the person has used the page lately, by default in the last minute. Screens stop updating when they
 * have not, because every request would count as activity and keep the session open (BR-3).
 */
export function useIsActive(idleAfterMinutes = 1): boolean {
  const [isActive, setIsActive] = useState(true);

  useEffect(() => {
    const idleAfter = idleAfterMinutes * MINUTE_MS;
    let timer = setTimeout(() => setIsActive(false), idleAfter);
    const onSign = () => {
      clearTimeout(timer);
      timer = setTimeout(() => setIsActive(false), idleAfter);
      setIsActive(true);
    };
    for (const sign of SIGNS) window.addEventListener(sign, onSign, { passive: true });
    return () => {
      clearTimeout(timer);
      for (const sign of SIGNS) window.removeEventListener(sign, onSign);
    };
  }, [idleAfterMinutes]);

  return isActive;
}
