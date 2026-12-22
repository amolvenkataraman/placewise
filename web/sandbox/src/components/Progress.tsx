// The chips of the packs on their way (progress.ts), and what a screen reader hears of them.

import { useStore } from "@/lib/store";
import { type Chip, progressActions, progressState } from "@/progress";

function ChipItem({ chip }: { chip: Chip }) {
  switch (chip.kind) {
    case "loading":
      return (
        <li className="chip-load" data-pack={chip.pack}>
          <span className="spin" aria-hidden="true" /> <span className="name">{chip.name}</span> <span className="muted">{chip.what}</span>{" "}
          <progress max={1} value={chip.share} aria-label={chip.name} />
        </li>
      );
    case "more":
      return (
        <li className="chip-load">
          <span className="muted">and {chip.count} more</span>
        </li>
      );
    case "failed":
      return (
        <li className="chip-load failed" data-pack={chip.pack}>
          <span aria-hidden="true">⚠</span> <span className="name">{chip.name}</span>{" "}
          <span className="muted" title={chip.error}>
            failed
          </span>{" "}
          <button type="button" data-retry={chip.pack} onClick={() => progressActions.retry(chip.pack)}>
            Retry
          </button>
        </li>
      );
    case "error":
      return (
        <li className="chip-load failed">
          <span aria-hidden="true">⚠</span> <span className="name">{chip.error}</span>{" "}
          <button type="button" data-retry="" onClick={() => progressActions.retry("")}>
            Retry
          </button>
        </li>
      );
  }
}

const key = (chip: Chip) => (chip.kind === "loading" || chip.kind === "failed" ? `${chip.kind}:${chip.pack}` : chip.kind);

export function Progress() {
  const { chips, said } = useStore(progressState);
  return (
    <>
      <ul id="progress" aria-label="Packs loading">
        {chips.map((chip) => (
          <ChipItem key={key(chip)} chip={chip} />
        ))}
      </ul>
      <p id="progress-live" className="sr-only" role="status" aria-live="polite">
        {said}
      </p>
    </>
  );
}
