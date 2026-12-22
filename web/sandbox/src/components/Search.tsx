// The search box and its suggestions (search.ts), as an ARIA combobox.

import { useStore } from "@/lib/store";
import { searchActions, searchState } from "@/search";

export function Search() {
  const { text, found, active, open, error } = useStore(searchState);
  return (
    <div className="search">
      <label htmlFor="search" className="sr-only">
        Search places
      </label>
      <input
        id="search"
        type="search"
        placeholder="Search places"
        autoComplete="off"
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={open}
        aria-controls="suggestions"
        aria-activedescendant={open && active >= 0 ? `suggestion-${active}` : undefined}
        value={text}
        onChange={(event) => searchActions.input(event.target.value)}
        onKeyDown={(event) => {
          if (searchActions.key(event.key)) event.preventDefault();
        }}
        onBlur={() => searchActions.blur()}
      />
      <kbd aria-hidden="true">/</kbd>
      <ul id="suggestions" role="listbox" aria-label="Suggestions" hidden={!open}>
        {error ? (
          <li role="option" aria-disabled="true" className="error">
            {error}
          </li>
        ) : found.length ? (
          found.map((e, i) => (
            <li
              key={i}
              role="option"
              id={`suggestion-${i}`}
              data-index={i}
              aria-selected={i === active}
              onMouseDown={(event) => {
                event.preventDefault();
                searchActions.pick(i);
              }}
            >
              <span dir="auto">{e.name}</span> <span className="muted">{e.about}</span>
            </li>
          ))
        ) : (
          <li role="option" aria-disabled="true" className="none">
            No places found
          </li>
        )}
      </ul>
    </div>
  );
}
