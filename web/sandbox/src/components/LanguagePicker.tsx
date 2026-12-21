// The language the map and its answers name places in, beside the worldview: each place's own
// (local), the browser's locale, a common language, one a names pack holds, or any BCP 47 tag or
// list of them typed in (`pt-BR`, `zh-Hant-HK, en`), which the engine falls back along
// (docs/naming.md, "Resolution order").

import { useState } from "react";

import { languageActions, languageState } from "@/pagestate";
import { useStore } from "@/lib/store";
import { languageList } from "@/route";

const OTHER = "other";

export function LanguagePicker() {
  const { value, common, more, browser } = useStore(languageState);
  const [typing, setTyping] = useState(false);
  const [note, setNote] = useState("");
  const listed = [...common, ...more, ...(browser ? [browser] : [])].some(([tag]) => tag === value);
  const apply = (text: string) => {
    const list = languageList(text);
    if (text.trim() && !list) {
      setNote(`“${text.trim().slice(0, 40)}” is not a language tag: write BCP 47 tags such as pt-BR, separated by commas.`);
      return;
    }
    setNote("");
    setTyping(false);
    languageActions.choose(list ?? "local");
  };
  return (
    <div className="view-pick language-pick">
      <label htmlFor="language">Names in</label>
      <select
        id="language"
        title="The language labels and answers are named in: a locale, or a list to fall back along"
        value={typing ? OTHER : value}
        onChange={(event) => {
          if (event.target.value === OTHER) {
            setTyping(true);
            return;
          }
          setTyping(false);
          setNote("");
          languageActions.choose(event.target.value);
        }}
      >
        {common.slice(0, 1).map(([tag, label]) => (
          <option key={tag} value={tag}>
            {label}
          </option>
        ))}
        {browser && <option value={browser[0]}>{browser[1]}</option>}
        {!listed && value && <option value={value}>{value.split(",").join(", ")}</option>}
        <optgroup label="Languages">
          {common.slice(1).map(([tag, label]) => (
            <option key={tag} value={tag}>
              {label}
            </option>
          ))}
        </optgroup>
        {more.length > 0 && (
          <optgroup label="More languages">
            {more.map(([tag, label]) => (
              <option key={tag} value={tag}>
                {label}
              </option>
            ))}
          </optgroup>
        )}
        <option value={OTHER}>Another locale or a list…</option>
      </select>
      {typing && (
        <div className="language-pop">
          <input
            id="language-tag"
            aria-label="Language tags, in order"
            aria-describedby="language-note"
            placeholder="pt-BR, en"
            defaultValue={value === "local" ? "" : value.split(",").join(", ")}
            autoFocus
            autoComplete="off"
            spellCheck={false}
            onKeyDown={(event) => {
              if (event.key === "Enter") apply(event.currentTarget.value);
              if (event.key === "Escape") {
                event.stopPropagation();
                setTyping(false);
                setNote("");
              }
            }}
            onBlur={(event) => {
              if (event.currentTarget.value.trim() && !note) apply(event.currentTarget.value);
            }}
          />
          <p id="language-note" role="status" aria-live="polite">
            {note || "A locale (pt-BR), or tags to fall back along, separated by commas. Enter applies it."}
          </p>
        </div>
      )}
    </div>
  );
}
