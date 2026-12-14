import { useEffect, useRef } from "react";

/** The crow whose eye follows the pointer, and closes while a password is typed. */
export function Watcher({ isEyeClosed }: { isEyeClosed: boolean }) {
  const eye = useRef<SVGCircleElement>(null);
  const pupil = useRef<SVGGElement>(null);

  useEffect(() => {
    function lookAt(x: number, y: number) {
      if (eye.current === null || pupil.current === null) return;
      const box = eye.current.getBoundingClientRect();
      const dx = x - box.x - box.width / 2;
      const dy = y - box.y - box.height / 2;
      const distance = Math.hypot(dx, dy) || 1;
      const reach = Math.min(distance / 12, 30);
      pupil.current.style.transform = `translate(${(dx / distance) * reach}px, ${(dy / distance) * reach}px)`;
    }
    function lookAtField(field: EventTarget | null) {
      if (!(field instanceof HTMLInputElement)) return;
      const box = field.getBoundingClientRect();
      lookAt(box.x + 40, box.y + box.height / 2);
    }
    const onPointer = (event: PointerEvent) => lookAt(event.clientX, event.clientY);
    const onFocus = (event: FocusEvent) => lookAtField(event.target);
    lookAtField(document.activeElement);
    window.addEventListener("pointermove", onPointer);
    document.addEventListener("focusin", onFocus);
    return () => {
      window.removeEventListener("pointermove", onPointer);
      document.removeEventListener("focusin", onFocus);
    };
  }, []);

  return (
    <aside className={isEyeClosed ? "watcher eye-closed" : "watcher"} aria-hidden="true">
      <svg viewBox="125 0 1000 1000" preserveAspectRatio="xMaxYMax slice">
        <g className="watcher-head">
          <path d="M-400 1100C-380 620 -120 270 250 262C560 256 760 440 760 700C760 860 700 980 600 1100Z" />
          <path d="M690 470C850 500 985 590 1064 712C950 756 830 770 722 772Z" />
          <path className="watcher-beak" d="M742 664C850 664 960 684 1064 712" />
          <circle ref={eye} className="watcher-iris" cx="520" cy="500" r="72" />
          <g ref={pupil} className="watcher-pupil">
            <circle cx="520" cy="500" r="34" />
            <circle className="watcher-glint" cx="534" cy="486" r="9" />
          </g>
          <g className="watcher-lid">
            <circle cx="520" cy="500" r="76" />
            <path d="M450 512C490 548 550 548 590 512" />
          </g>
        </g>
      </svg>
      <h2>Nothing moves without Crow seeing it</h2>
    </aside>
  );
}
