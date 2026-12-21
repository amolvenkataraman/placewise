// The right-click menu: every area under the pointer, smallest first, each with what it is. A
// left-click opens the one marked; this opens any of them. Arrow keys move, Enter chooses, Escape
// or a click elsewhere closes it.

import { useEffect, useRef } from "react";
import type { KeyboardEvent } from "react";

import { useStore } from "@/lib/store";
import { menuActions, menuState } from "@/pagestate";

export function AreaMenu() {
  const { items, x, y } = useStore(menuState);
  const root = useRef<HTMLDivElement>(null);
  const open = items.length > 0;

  useEffect(() => {
    if (!open) return;
    root.current?.querySelector<HTMLButtonElement>("button")?.focus();
    const away = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) menuActions.close();
    };
    const escape = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        menuActions.close();
      }
    };
    // a frame later: the right-click that opened it is no click away from it
    const frame = requestAnimationFrame(() => document.addEventListener("pointerdown", away, true));
    document.addEventListener("keydown", escape, true);
    return () => {
      cancelAnimationFrame(frame);
      document.removeEventListener("pointerdown", away, true);
      document.removeEventListener("keydown", escape, true);
    };
  }, [open, x, y]);

  if (!open) return null;
  const keys = (event: KeyboardEvent<HTMLDivElement>) => {
    const all = [...event.currentTarget.querySelectorAll<HTMLButtonElement>("button")];
    const i = all.indexOf(document.activeElement as HTMLButtonElement);
    const step = ({ ArrowDown: 1, ArrowUp: -1 } as Record<string, number>)[event.key];
    if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      all[event.key === "Home" ? 0 : all.length - 1].focus();
    } else if (step) {
      event.preventDefault();
      all[(i + step + all.length) % all.length].focus();
    } else if (event.key === "Tab") {
      menuActions.close();
    }
  };
  // kept inside the window
  const left = Math.max(8, Math.min(x, innerWidth - 288));
  const top = Math.max(8, Math.min(y, innerHeight - 48 - items.length * 44));
  return (
    <div id="area-menu" ref={root} role="menu" aria-label="Areas here" style={{ left, top }} onKeyDown={keys}>
      <p className="area-menu-title" aria-hidden="true">
        Areas here
      </p>
      {items.map((item, i) => (
        <button
          key={`${i}-${item.name}`}
          type="button"
          role="menuitem"
          tabIndex={-1}
          onClick={() => {
            menuActions.close();
            menuActions.choose(i);
          }}
        >
          <span className="area-menu-name">{item.name}</span>
          <span className="area-menu-kind">
            {item.kind}
            {item.picked ? " · a click opens this" : ""}
          </span>
        </button>
      ))}
    </div>
  );
}
