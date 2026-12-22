// The Places tab's links (quicklinks.ts): each opens its place under the worldview and language
// shown.

import { Fragment } from "react";

import { useStore } from "@/lib/store";
import { worldviewState } from "@/pagestate";
import { GROUPS, quickHash } from "@/quicklinks";

export function Places() {
  const { wv, lang } = useStore(worldviewState);
  return (
    <div id="quicklinks">
      {GROUPS.map((g) => (
        <Fragment key={g.title}>
          <h2>{g.title}</h2>
          <ul className="quicklinks">
            {g.links.map((l) => (
              <li key={l.name}>
                <a href={quickHash(l, wv, lang)} data-ql={l.name}>
                  {l.name}
                </a>
              </li>
            ))}
          </ul>
        </Fragment>
      ))}
    </div>
  );
}
