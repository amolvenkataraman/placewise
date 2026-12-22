// The tooltip by the pointer (gestures.ts): the area's name, what it is, and how many more lie there.
// It sits right of the pointer, or left of it where it would leave the window.

import { useLayoutEffect, useRef } from "react";

import { tipState } from "@/gestures";
import { useStore } from "@/lib/store";

export function Tip() {
  const { area, x, y } = useStore(tipState);
  const ref = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const tip = ref.current;
    if (!tip || !area) return;
    const right = x + 16 + tip.offsetWidth > innerWidth - 8;
    tip.style.transform = `translate(${right ? x - 12 - tip.offsetWidth : x + 16}px, ${Math.min(innerHeight - 40, y + 16)}px)`;
  }, [area, x, y]);
  return (
    <div id="tip" ref={ref} role="presentation" hidden={!area}>
      {area && (
        <>
          <strong>{area.name}</strong> <span>{area.kind}</span>
          {area.more > 0 && <small>{area.more} more here: right-click to choose</small>}
        </>
      )}
    </div>
  );
}
