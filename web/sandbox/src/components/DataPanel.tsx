// The Data tab (data.ts): coverage by country, the packs, the sources and the last point's trace.

import { bytes, languageName, packTitle } from "@placewise/map";
import { Fragment, type KeyboardEvent, useEffect, useRef } from "react";

import { BASE, type DataHost, type DataState, VIEWS, dataActions, dataHost, dataState, optedIn, packState } from "@/data";
import { licenceLabel, viewName } from "@/inspector";
import { useStore } from "@/lib/store";
import { drawerState } from "@/pagestate";
import { type CountryReport, DEPTHS, METRICS, type Report, percent, sourceDay, underView } from "@/report";

const SHARES: [string, string][] = [
  ["admin1", "States, provinces"], ["admin2", "Counties, districts"], ["admin3", "Municipalities, wards"], ["locality", "City or town"],
  ["postal", "Postcode"], ["metro", "Metro area"], ["region", "Curated region"], ["park", "Inside a park"],
];

const GAP_TITLES: Record<string, string> = {
  share_alike: "More in a share-alike pack", depth: "Depth", accuracy: "Accuracy", parks: "Parks", unmeasured: "Not measured",
};

/** A label, a bar and its value: the value is always written. */
function Bar({ label, value, note = "" }: { label: string; value: number; note?: string }) {
  return (
    <div className="bar">
      <span className="bar-label">{label}</span>{" "}
      <span className="bar-track" title={`${label}: ${percent(value)}${note}`}>
        <span className="bar-fill" style={{ width: `${(value * 100).toFixed(1)}%` }} />
      </span>{" "}
      <span className="bar-value">{percent(value)}</span>
    </div>
  );
}

function CountryCard({ host, report, code }: { host: DataHost; report: Report; code: string }) {
  const c = underView(report, code, host.view(), optedIn(host));
  if (!c) {
    return (
      <p className="muted">
        {viewName(host.ctx.register, host.view())} doesn't see {host.countryName(code)} as a country of its own.
      </p>
    );
  }
  const level = report.levels.find((l) => l.level === c.level);
  const names = c.names?.city;
  const bars = SHARES.filter(([k]) => c.shares[k] !== undefined);
  const gap = (g: CountryReport["gaps"][number], i: number) => (
    <li key={i} className={`gap gap-${g.kind}`}>
      <strong>{GAP_TITLES[g.kind] ?? g.kind}.</strong> {g.text}{" "}
      {g.kind === "share_alike" && g.packs?.length ? (
        <span className="muted">
          Pack{g.packs.length > 1 ? "s" : ""}:{" "}
          {g.packs.map((p, k) => (
            <Fragment key={p}>
              {k ? ", " : ""}
              <code>{p}</code>
            </Fragment>
          ))}
          .
        </span>
      ) : null}
    </li>
  );
  return (
    <article className="country-card" id="country-card" data-country={code}>
      <header>
        <h3>{c.name}</h3>
        <button type="button" id="country-close" className="plain" onClick={() => dataActions.closeCountry()}>
          All countries
        </button>
      </header>
      <div className="tiles">
        <div>
          <b>{DEPTHS[c.depth]}</b>
          <span>deepest level</span>
        </div>
        {level && (
          <div title={level.meaning}>
            <b>{level.label}</b>
            <span>overall grade</span>
          </div>
        )}
        {c.population ? (
          <div>
            <b>{Intl.NumberFormat("en", { notation: "compact", maximumSignificantDigits: 3 }).format(c.population)}</b>
            <span>people</span>
          </div>
        ) : null}
      </div>
      <h4>Share of people each field answers</h4>
      {bars.length ? bars.map(([k, label]) => <Bar key={k} label={label} value={c.shares[k]} note=" of people" />) : <p className="muted">Not measured.</p>}
      {names && (
        <>
          <h4>City names</h4>
          {names[1] !== null && <Bar label={`In ${c.languages.slice(0, 3).map(languageName).join(", ") || "a local language"}`} value={names[1]} />}
          {names[2] !== null && <Bar label="In English" value={names[2]} />}
          <p className="muted">
            {names[0].toLocaleString("en")} cities
            {report.names_version && report.names_version !== report.version ? `, counted in release ${report.names_version}` : ""}.
          </p>
        </>
      )}
      <h4>Known gaps</h4>
      {c.gaps.length ? <ul className="gaps">{c.gaps.map(gap)}</ul> : <p className="muted">None recorded.</p>}
    </article>
  );
}

function Coverage({ host, state }: { host: DataHost; state: DataState }) {
  const report = host.report();
  const { metric, country, filter } = state;
  if (!report) {
    return (
      <p className="muted">
        {host.library.state.mode === "local" ? (
          <>
            No coverage report beside these packs: start with <code>--coverage FILE</code>, or keep the release's <code>coverage-*.json</code> in
            their folder.
          </>
        ) : (
          "This release has no coverage report."
        )}
      </p>
    );
  }
  const seg = (
    <div className="segments" role="radiogroup" aria-label="Colour the map by">
      {[null, ...METRICS].map((m) => (
        <button
          key={m?.id ?? ""}
          type="button"
          role="radio"
          aria-checked={(m?.id ?? null) === (metric?.id ?? null)}
          data-metric={m?.id ?? ""}
          onClick={() => dataActions.showMap(m?.id ?? null)}
        >
          {m ? m.title : "Plain map"}
        </button>
      ))}
    </div>
  );
  const legend = metric && (
    <>
      <p className="muted">{metric.lead}</p>
      <ul className="legend" aria-label="Legend">
        {metric.steps.map((s, i) => (
          <li key={i}>
            <span className={`swatch step-${i}`} />
            {s}
          </li>
        ))}
        <li>
          <span className="swatch step-none" />
          No data
        </li>
      </ul>
    </>
  );
  if (country) {
    return (
      <>
        {seg}
        {legend}
        <CountryCard host={host} report={report} code={country} />
      </>
    );
  }
  const rows = Object.keys(report.countries)
    .map((code) => ({ code, c: underView(report, code, host.view(), optedIn(host)) }))
    .filter((r): r is { code: string; c: CountryReport } => r.c !== null && r.c.name.toLowerCase().includes(filter.toLowerCase()))
    .sort((a, b) => a.c.name.localeCompare(b.c.name));
  const shown = metric ?? METRICS[0];
  const gaps = Object.values(report.countries).filter((c) => c.gaps.some((g) => g.kind === "share_alike")).length;
  return (
    <>
      {seg}
      {legend}
      <p className="muted">
        Release {report.version}, measured {report.computed}. {gaps} countries have more detail only in a share-alike (OpenStreetMap) pack, off
        unless you opt in.
      </p>
      <label className="field">
        Find a country{" "}
        <input type="search" id="country-filter" value={filter} autoComplete="off" onChange={(event) => dataActions.filter(event.target.value)} />
      </label>
      <table className="list" id="country-table">
        <thead>
          <tr>
            <th scope="col">Country</th>
            <th scope="col">{shown.title}</th>
            <th scope="col">Gaps</th>
          </tr>
        </thead>
        <tbody>
          {rows.length ? (
            rows.map(({ code, c }) => (
              <tr key={code}>
                <th scope="row">
                  <button type="button" className="plain" data-country={code} onClick={() => dataActions.showCountry(code)}>
                    {c.name}
                  </button>
                </th>
                <td>{shown.of(c).text}</td>
                <td>{c.gaps.length}</td>
              </tr>
            ))
          ) : (
            <tr>
              <td colSpan={3} className="muted">
                No country by that name.
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </>
  );
}

const STATES: Record<string, [string, string]> = {
  open: ["●", "in use"], ready: ["○", "here"], fetching: ["↓", "loading"], queued: ["…", "waiting"], checking: ["…", "checking"],
  failed: ["⚠", "failed"], absent: ["·", "not fetched"], refused: ["⊘", "needs opt-in"],
};

function Packs({ host, state }: { host: DataHost; state: DataState }) {
  const { library } = host;
  const { confirming, removing, allNames } = state;
  const confirm = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (confirming) confirm.current?.focus();
  }, [confirming]);
  const entries = Object.entries(library.catalog);
  const stateOf = (name: string) => packState(library, name);
  const order = Object.keys(STATES);
  const row = ([name, p]: (typeof entries)[number]) => {
    const s = stateOf(name);
    const status = library.status(name);
    const progress = s === "fetching" && status.size ? ` ${Math.round(((status.done ?? 0) / status.size) * 100)}%` : "";
    const action = s === "absent" && library.state.mode === "cache" ? "Load" : s === "failed" ? "Retry" : null;
    const covers = p.covers?.includes("*") ? "worldwide" : p.covers?.length ? `${p.covers.length} countr${p.covers.length > 1 ? "ies" : "y"}: ${p.covers.map(host.countryName).join(", ")}` : "";
    return (
      <tr key={name} data-pack={name}>
        <th scope="row" title={covers}>
          {packTitle(name, p, host.countryName)}
          <br />
          <code>{name}</code>
        </th>
        <td className="num">{bytes(p.size)}</td>
        <td title={status.error ?? ""}>
          <span aria-hidden="true">{STATES[s]?.[0] ?? ""}</span> {STATES[s]?.[1] ?? s}
          {progress}
          {action && (
            <>
              {" "}
              <button type="button" className="plain" data-load={name} onClick={() => dataActions.load(name)}>
                {action}
              </button>
            </>
          )}
        </td>
      </tr>
    );
  };
  const sorted = entries.sort(([a], [b]) => order.indexOf(stateOf(a)) - order.indexOf(stateOf(b)) || (a < b ? -1 : 1));
  const table = (list: typeof entries) => (
    <table className="list packs">
      <thead>
        <tr>
          <th scope="col">Pack</th>
          <th scope="col" className="num">
            Size
          </th>
          <th scope="col">State</th>
        </tr>
      </thead>
      <tbody>{list.map(row)}</tbody>
    </table>
  );
  const main = sorted.filter(([, p]) => p.kind !== "names");
  const names = sorted.filter(([, p]) => p.kind === "names");
  const here = entries.filter(([n]) => ["open", "ready"].includes(stateOf(n)));
  const refused = main.filter(([n]) => stateOf(n) === "refused").length;
  const toFetch = main.filter(([n]) => ["absent", "failed"].includes(stateOf(n)));
  const toRemove = entries.filter(([n]) => !BASE.includes(n) && ["open", "ready"].includes(stateOf(n)));
  const sum = (list: typeof entries) => bytes(list.reduce((s, [, p]) => s + (p.size ?? 0), 0));
  const plural = (n: number) => `${n} pack${n === 1 ? "" : "s"}`;
  const ask =
    confirming === "fetch" ? (
      <>
        Fetch {plural(toFetch.length)}, {sum(toFetch)}, into <code>{library.state.cache ?? "the cache"}</code>?
      </>
    ) : confirming === "remove" ? (
      `Delete ${plural(toRemove.length)}, ${sum(toRemove)}, from the cache? What the map shows is fetched again.`
    ) : null;
  return (
    <>
      {library.state.mode === "cache" && (
        <div className="bulk" role="group" aria-label="Every pack">
          <button
            type="button"
            id="packs-fetch-all"
            disabled={!(toFetch.length && !confirming)}
            title="Fetch every pack of the release now, without opening them: then nothing waits for a download"
            onClick={() => dataActions.ask("fetch")}
          >
            Fetch all ({sum(toFetch)})
          </button>{" "}
          <button
            type="button"
            id="packs-remove-all"
            disabled={!(toRemove.length && !confirming && !removing)}
            title="Delete the fetched packs from the cache, to measure a cold start; the base packs stay"
            onClick={() => dataActions.ask("remove")}
          >
            {removing ? "Removing…" : `Remove fetched (${sum(toRemove)})`}
          </button>
          {ask && (
            <p className="confirm" role="alert">
              {ask}{" "}
              <button type="button" id="packs-confirm" ref={confirm} className="primary" onClick={() => dataActions.confirm()}>
                {confirming === "fetch" ? "Fetch" : "Delete"}
              </button>{" "}
              <button type="button" id="packs-cancel" className="plain" onClick={() => dataActions.ask(null)}>
                Cancel
              </button>
            </p>
          )}
        </div>
      )}
      <div className="tiles">
        <div>
          <b>{library.open.length}</b>
          <span>in use</span>
        </div>
        <div>
          <b>
            {here.length} of {entries.length}
          </b>
          <span>{library.state.mode === "static" ? "on this site" : "on this machine"}</span>
        </div>
        <div>
          <b>{bytes(here.reduce((s, [, p]) => s + (p.size ?? 0), 0))}</b>
          <span>of packs</span>
        </div>
      </div>
      <p className="muted">
        {library.state.mode === "cache" ? (
          <>
            Release {library.state.release ?? "unknown"}
            {library.state.offline ? ", offline" : ""}. In <code>{library.state.cache ?? ""}</code>.
          </>
        ) : library.state.mode === "static" ? (
          <>
            Release {library.state.release ?? "unknown"}, read from this site a range at a time: nothing is installed, and the site keeps
            nothing about you.
          </>
        ) : (
          "Packs on this machine, as they are."
        )}{" "}
        {refused ? (
          library.state.mode === "static" ? (
            <>
              Packs marked “needs opt-in” are OpenStreetMap's, under the share-alike ODbL: this site doesn't publish them. With placewise
              itself, set <code>data.share_alike</code> to use them.
            </>
          ) : (
            <>
              Packs marked “needs opt-in” are OpenStreetMap's, under the share-alike ODbL: set <code>data.share_alike</code> to use them.
            </>
          )
        ) : null}
      </p>
      {table(main)}
      {names.length ? (
        <details id="names-packs" open={allNames} onToggle={(event) => dataActions.listNames(event.currentTarget.open)}>
          <summary>{names.length} names packs, one per language</summary>
          {table(names)}
        </details>
      ) : null}
    </>
  );
}

function Sources({ host }: { host: DataHost }) {
  const report = host.report();
  const known = { ...host.library.sources, ...host.ctx.sources };
  const ids = new Set([...Object.keys(report?.sources ?? {}), ...Object.keys(known)]);
  if (!ids.size) return <p className="muted">No sources are listed.</p>;
  const today = new Date().toISOString().slice(0, 10);
  const rows = [...ids]
    .map((id) => ({ id, info: known[id], seen: report?.sources[id], when: sourceDay(report?.sources[id], today) }))
    .sort((a, b) => (b.when.day ?? "").localeCompare(a.when.day ?? "") || (a.info?.name ?? a.id).localeCompare(b.info?.name ?? b.id));
  const dates = rows.filter((r) => r.when.kind === "retrieved").map((r) => r.when.day!).sort();
  const reviews = rows.some((r) => r.seen?.review_by !== undefined);
  return (
    <>
      <p className="muted">
        {dates.length
          ? `Retrieved between ${dates[0]} and ${dates[dates.length - 1]}: the day each was downloaded for this release, not the day its publisher last changed it. `
          : ""}
        {rows.some((r) => r.when.kind === "edited") ? "placewise's own datasets are not downloaded: theirs is the day they were last edited in placewise-data. " : ""}
        {reviews ? "Review by: the day we look for newer data, from how often each source publishes." : ""}
      </p>
      <table className="list" id="source-table">
        <thead>
          <tr>
            <th scope="col">Source</th>
            <th scope="col">Data of</th>
            {reviews ? <th scope="col">Review by</th> : null}
            <th scope="col">Used by</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ id, info, seen, when }) => (
            <tr key={id}>
              <th scope="row">
                {info ? (
                  <>
                    <a href={info.url} target="_blank" rel="noopener" title={info.credit}>
                      {info.name}
                    </a>{" "}
                    <span className="lic">{licenceLabel(info.licence)}</span>
                  </>
                ) : (
                  <code>{id}</code>
                )}
              </th>
              <td className="num">
                {when.day ?? "unknown"}
                {when.kind ? <span className="muted"> {when.kind}</span> : null}
              </td>
              {reviews ? (
                <td className="num" title={seen?.updates ? `It publishes: ${seen.updates}${seen.reviewed ? `; last reviewed ${seen.reviewed}` : ""}` : undefined}>
                  {seen?.review_by ?? "unknown"}
                  {when.overdue ? <span className="straddle"> overdue</span> : null}
                </td>
              ) : null}
              <td title={(seen?.packs ?? []).join(", ")}>{seen ? `${seen.packs.length} pack${seen.packs.length === 1 ? "" : "s"}` : ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

const HOW: Record<string, string> = {
  polygon: "inside its outline", nearest: "the nearest point", score: "the best of the points near it, by size and distance",
  derived: "an outline drawn from addresses and places", overview: "inside its outline", grid: "a grid cell",
};

function Trace({ host }: { host: DataHost }) {
  const last = host.lastAnswer();
  if (!last) return <p className="muted">Double-click the map to resolve a point, and each step of its answer is listed here.</p>;
  const r = last.result;
  const from = (r.sources ?? {}) as Record<string, string>;
  const matches = (r.matches ?? {}) as Record<string, { relation?: string; distance_km?: number }>;
  const code = (r.country as { codes?: Record<string, string> } | null)?.codes?.iso2;
  const { library } = host;
  const regional = code ? Object.entries(library.catalog).filter(([, p]) => p.kind !== "names" && p.covers?.includes(code)) : [];
  const packNote = (name: string, kind: string) =>
    library.open.includes(name)
      ? "open"
      : library.status(name).state === "refused"
        ? "share-alike, not opted in"
        : kind === "postal"
          ? "not open (switch Postcodes on)"
          : kind === "parks"
            ? "not open (from zoom 7)"
            : "not open";
  const name = (field: string) => {
    const v = r[field] as { name?: string; place?: { name?: string } } | string | null | undefined;
    return typeof v === "string" ? v : (v?.name ?? v?.place?.name ?? "");
  };
  const fields = Object.entries(from).filter(([f]) => !["worldview", "licence"].includes(f));
  const disputed = r.disputed as { name?: string; applied_view?: string } | null | undefined;
  const read = library.open.filter((n) => library.catalog[n]?.kind !== "names");
  return (
    <ol className="trace" id="trace">
      <li>
        <h4>The point</h4>
        <p>
          {last.lat.toFixed(5)}, {last.lon.toFixed(5)}, under {viewName(host.ctx.register, host.view())}.
        </p>
      </li>
      <li>
        <h4>Packs read</h4>
        <p>
          {read.map((n, i) => (
            <Fragment key={n}>
              {i ? " " : ""}
              <code>{n}</code>
            </Fragment>
          ))}
        </p>
        {regional.length ? (
          <>
            <p className="muted">For {host.countryName(code!)}:</p>
            <ul>
              {regional.map(([n, p]) => (
                <li key={n}>
                  {packTitle(n, p, host.countryName)}: {packNote(n, p.kind)}
                </li>
              ))}
            </ul>
          </>
        ) : null}
      </li>
      <li>
        <h4>Each field, by the layer that answered</h4>
        <table className="list">
          <thead>
            <tr>
              <th scope="col">Field</th>
              <th scope="col">Answer</th>
              <th scope="col">How</th>
            </tr>
          </thead>
          <tbody>
            {fields.map(([field, source]) => {
              const [layer, how = ""] = source.split(":");
              const m = matches[field];
              const km = m?.distance_km ? `, ${m.distance_km.toFixed(1)} km away` : "";
              return (
                <tr key={field}>
                  <th scope="row">{field}</th>
                  <td>{name(field)}</td>
                  <td>
                    <code>{layer}</code>
                    <br />
                    <span className="muted">{(HOW[how] ?? how) + km}</span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </li>
      <li>
        <h4>Worldview</h4>
        <p>
          {disputed
            ? `${disputed.name ?? "A disputed area"}, answered as ${viewName(host.ctx.register, disputed.applied_view ?? "de_facto")} sees it.`
            : "No disputed area here."}{" "}
          {from.worldview ? (
            <>
              Decided by <code>{from.worldview}</code>.
            </>
          ) : (
            "No worldview rule changed the answer."
          )}
        </p>
      </li>
      <li>
        <h4>The label</h4>
        <p>{String(r.label ?? "none")}</p>
      </li>
    </ol>
  );
}

/** Arrow keys move along the views and the colourings, and choose as they go. */
function arrows(event: KeyboardEvent<HTMLElement>) {
  const el = event.target as HTMLElement;
  const step = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
  const group = el.closest<HTMLElement>('[role="tablist"], [role="radiogroup"]');
  if (!step || !group) return;
  const all = [...group.querySelectorAll<HTMLButtonElement>("button")];
  const next = all[(all.indexOf(el as HTMLButtonElement) + step + all.length) % all.length];
  event.preventDefault();
  next.click();
  next.focus();
}

export function DataPanel() {
  const state = useStore(dataState);
  // drawn while the tab is open: the packs and the answers change it often
  const shown = useStore(drawerState).tab === "data";
  const host = dataHost;
  const { open } = state;
  return (
    <div id="data" onKeyDown={arrows}>
      {host && shown && (
        <>
          <div className="segments views" role="tablist" aria-label="Data views">
            {VIEWS.map(([id, title]) => (
              <button
                key={id}
                type="button"
                role="tab"
                id={`data-${id}`}
                aria-selected={id === open}
                aria-controls="data-view"
                tabIndex={id === open ? 0 : -1}
                onClick={() => dataActions.show(id)}
              >
                {title}
              </button>
            ))}
          </div>
          <div id="data-view" role="tabpanel" aria-labelledby={`data-${open}`}>
            {open === "coverage" ? (
              <Coverage host={host} state={state} />
            ) : open === "packs" ? (
              <Packs host={host} state={state} />
            ) : open === "sources" ? (
              <Sources host={host} />
            ) : (
              <Trace host={host} />
            )}
          </div>
        </>
      )}
    </div>
  );
}
