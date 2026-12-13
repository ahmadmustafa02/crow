import { useEffect, useState } from "react";

const IDLE_AFTER_MS = 60_000;
const SIGNS = ["pointermove", "pointerdown", "keydown", "wheel"] as const;

/**
 * Whether the person has used the page in the last minute. Screens stop updating when they
 * have not, because every request would count as activity and keep the session open (BR-3).
 */
export function useIsActive(): boolean {
  const [isActive, setIsActive] = useState(true);

  useEffect(() => {
    let timer = setTimeout(() => setIsActive(false), IDLE_AFTER_MS);
    const onSign = () => {
      clearTimeout(timer);
      timer = setTimeout(() => setIsActive(false), IDLE_AFTER_MS);
      setIsActive(true);
    };
    for (const sign of SIGNS) window.addEventListener(sign, onSign, { passive: true });
    return () => {
      clearTimeout(timer);
      for (const sign of SIGNS) window.removeEventListener(sign, onSign);
    };
  }, []);

  return isActive;
}
