// The parts of an answer the Explore tab shows (inspector.ts): every field with the pack layer it
// came from and that layer's sources and licences, each worldview's answer, and every place's names.

import type { AreaResult, Result } from "placewise";
import { Fragment, type ReactNode } from "react";

import {
  AREA_FIELDS,
  type Context,
  FIELDS,
  type NameBlock,
  type NearJson,
  type PlaceJson,
  type ViewAnswer,
  type ViewAnswers,
  licenceLabel,
  viewName,
} from "@/inspector";
import { worldviewActions } from "@/pagestate";

const None = ({ text = "none" }: { text?: string }) => <span className="none">{text}</span>;

/** Grey lines where text is on its way. */
export function Skeleton({ lines }: { lines: number }) {
  return (
    <div className="skeleton" aria-hidden="true">
      {Array.from({ length: lines }, (_, i) => (
        <span key={i} />
      ))}
    </div>
  );
}

/** Items with `between` between them. */
function joined(items: ReactNode[], between: ReactNode = " ") {
  return items.map((item, i) => (
    <Fragment key={i}>
      {i ? between : null}
      {item}
    </Fragment>
  ));
}

/** A decision of the register, linked to the Decisions tab, with its computed status. */
export function DecisionLink({ ctx, id, wv }: { ctx: Context; id: string | null; wv: string }) {
  if (!id) return <None />;
  const d = ctx.register?.decisions.find((x) => x.id === id);
  const title = d ? `${id}: ${d.title}` : `Decision ${id} of placewise-data's register`;
  const suffix = wv === "de_facto" ? "" : `&wv=${wv}`;
  return (
    <>
      <a className="decision-link" href={`#decision=${encodeURIComponent(id)}${suffix}`} title={title}>
        {id}
      </a>
      {d && (
        <>
          {" "}
          <span className={`badge status-${d.status}`} title={`Computed status: ${d.status}`}>
            {d.status}
          </span>
        </>
      )}
    </>
  );
}

/** The layer of a source string ("world/countries", "world/worldview:0008") with the licences of its
 * data: the place's own source (`own`) where the answer names it, else every source of the layer. */
function Provenance({ ctx, source, own }: { ctx: Context; source: string | undefined; own?: string }) {
  if (!source) return <None text="-" />;
  const key = source.split(":")[0];
  const ids = ctx.layerSources[key] ?? ctx.layerSources[key.split("/")[0]] ?? [];
  const chips = (own && ctx.sources[own] ? [own] : ids).map((s) => {
    const info = ctx.sources[s];
    if (!info) {
      return (
        <span className="src" title={s}>
          {s}
        </span>
      );
    }
    const sa = info.family === "share-alike";
    return (
      <a className={`src${sa ? " odbl" : ""}`} href={info.url} target="_blank" rel="noopener" title={`${info.name}\nLicence: ${info.licence_name}\n${info.credit}`}>
        {s} <span className="lic">{licenceLabel(info.licence)}</span>
      </a>
    );
  });
  return (
    <>
      <code title={`The pack layer that answered, and how: ${source}`}>{key}</code> {joined(chips)}
    </>
  );
}

function Place({ p }: { p: PlaceJson | null | undefined }) {
  if (!p?.name) return <None />;
  return (
    <>
      {p.name}{" "}
      <code className="pid" title={p.name}>
        {p.id}
      </code>
    </>
  );
}

function ShortPlace({ id, names }: { id: string | null; names: Record<string, string> }) {
  if (!id) return <None />;
  const name = names[id];
  return name ? <span title={id}>{name}</span> : <code>{id}</code>;
}

/** The km of a nearby entry: the point's, or an area's least to greatest. */
function km(n: NearJson, range?: [number, number]): string {
  return range ? `${range[0].toFixed(1)}–${range[1].toFixed(1)} km` : `${n.distance_km.toFixed(1)} km`;
}

/** The main answer: label, every field with its source and licence; for an area, the fields that
 * straddle it too. */
export function Answer({ ctx, r, wv, area }: { ctx: Context; r: Result; wv: string; area?: AreaResult }) {
  const sources = (r.sources ?? {}) as Record<string, string>;
  const rows: ReactNode[] = [];
  const range = (key: string) => area?.distances?.[key];
  for (const [field, label] of area ? [...FIELDS.slice(0, 3), ["admin3", "Admin 3"] as [string, string], ...FIELDS.slice(3)] : FIELDS) {
    const p = r[field] as PlaceJson | null;
    if (!p) continue;
    rows.push(
      <tr key={field} data-field={field}>
        <th>{label}</th>
        <td>
          <Place p={p} />
        </td>
        <td>
          <Provenance ctx={ctx} source={sources[field]} own={p.source} />
        </td>
      </tr>,
    );
  }
  if (r.tz) {
    rows.push(
      <tr key="tz" data-field="tz">
        <th>Time zone</th>
        <td>
          <code>{String(r.tz)}</code>
        </td>
        <td>
          <Provenance ctx={ctx} source={sources.tz} />
        </td>
      </tr>,
    );
  }
  for (const [field, label] of [["regions", "Regions"], ["within", "Within"]] as const) {
    const list = (r[field] ?? []) as PlaceJson[];
    if (list.length) {
      rows.push(
        <tr key={field} data-field={field}>
          <th>{label}</th>
          <td>{joined(list.map((p) => <Place p={p} />), <br />)}</td>
          <td>
            <Provenance ctx={ctx} source={sources[field]} />
          </td>
        </tr>,
      );
    }
  }
  for (const [field, label] of [["water", "Water"], ["airport", "Airport"]] as const) {
    const n = r[field] as NearJson | null;
    if (n) {
      rows.push(
        <tr key={field} data-field={field}>
          <th>{label}</th>
          <td>
            <Place p={n.place} />{" "}
            <span className="muted">
              {n.relation}, {km(n, range(field))}
            </span>
          </td>
          <td>
            <Provenance ctx={ctx} source={sources[field]} />
          </td>
        </tr>,
      );
    }
  }
  const near = (r.near ?? []) as NearJson[];
  if (near.length) {
    rows.push(
      <tr key="near" data-field="near">
        <th>Near</th>
        <td>
          {joined(
            near.map((n, k) => (
              <>
                <Place p={n.place} /> <span className="muted">{km(n, range(`near.${k}`))}</span>
              </>
            )),
            <br />,
          )}
        </td>
        <td>
          <Provenance ctx={ctx} source={sources.near} />
        </td>
      </tr>,
    );
  }
  const d = r.disputed as { name: string; claimants: string[]; administered_by: string | null; applied_view: string; decision: string | null } | null;
  if (d) {
    rows.push(
      <tr key="disputed" data-field="disputed">
        <th>Disputed</th>
        <td>
          {d.name}{" "}
          <div className="muted">
            claimed by{" "}
            {d.claimants.length
              ? joined(
                  d.claimants.map((c) => <code title={viewName(ctx.register, c)}>{c}</code>),
                  ", ",
                )
              : "-"}
            ; administered by {d.administered_by ?? "-"}; view applied <code title={viewName(ctx.register, d.applied_view)}>{d.applied_view}</code>
          </div>
        </td>
        <td>
          decision <DecisionLink ctx={ctx} id={d.decision} wv={wv} />
        </td>
      </tr>,
    );
  }
  if (sources.worldview) {
    const id = sources.worldview.slice(sources.worldview.lastIndexOf(":") + 1);
    rows.push(
      <tr key="worldview" data-field="worldview">
        <th>Worldview</th>
        <td>
          <code>{sources.worldview}</code>
        </td>
        <td>
          decision <DecisionLink ctx={ctx} id={id} wv={wv} />
        </td>
      </tr>,
    );
  }
  for (const field of area?.straddles ?? []) {
    const label = AREA_FIELDS.find(([f]) => f === field)?.[1] ?? field;
    rows.push(
      <tr key={`straddles-${field}`} data-field={field} className="straddles">
        <th>{label}</th>
        <td colSpan={2}>
          <span className="straddle" title="Not the same everywhere in the area, or not proven to be">
            straddles the area
          </span>
        </td>
      </tr>,
    );
  }
  return (
    <>
      <p className="answer-label" id="answer-label">
        {String(r.label ?? "") || <None text="no label: its fields straddle" />}
      </p>
      <div className="scroll">
        <table className="fields" aria-label="Every field of the answer, its source and licence">
          <thead>
            <tr>
              <th scope="col">Field</th>
              <th scope="col">Answer</th>
              <th scope="col">Source and licence</th>
            </tr>
          </thead>
          <tbody>{rows}</tbody>
        </table>
      </div>
    </>
  );
}

/** Each view's answer: the views that differ from de facto in full, the others listed. `current` the
 * worldview the map shows. */
export function Views({ ctx, views, current }: { ctx: Context; views: ViewAnswers; current: string }) {
  const answers = views.answers;
  const base = answers.find(([v]) => v === "de_facto")?.[1];
  const same = (a: ViewAnswer) => JSON.stringify(a) === JSON.stringify(base);
  const differ = answers.filter(([v, a]) => v === "de_facto" || !same(a));
  const agree = answers.filter(([v, a]) => v !== "de_facto" && same(a));
  // columns no view shown fills are left out: the table fits the drawer
  const [admin2, water] = [differ.some(([, a]) => a.admin2), differ.some(([, a]) => a.water)];
  const row = (view: string, a: ViewAnswer) => {
    // the disputed area's decision is shown apart only when it isn't the worldview rule's
    const other = a.disputed?.[1] && a.disputed[1] !== a.decision;
    return (
      <tr key={view} data-view={view} data-answer={JSON.stringify(a)} className={view === current ? "current" : undefined}>
        <th scope="row">
          <button
            type="button"
            className={`view${view === current ? " current" : ""}`}
            data-wv={view}
            title={`${view}: ${viewName(ctx.register, view)}. Show the map under this view`}
            onClick={() => worldviewActions.choose(view)}
          >
            {view}
          </button>
        </th>
        <td>{a.country && a.country_name ? <span title={a.country}>{a.country_name}</span> : <ShortPlace id={a.country} names={views.names} />}</td>
        <td>
          <ShortPlace id={a.admin1} names={views.names} />
        </td>
        {admin2 && (
          <td>
            <ShortPlace id={a.admin2} names={views.names} />
          </td>
        )}
        <td>
          {a.disputed ? (
            <>
              {a.disputed[0]}
              {other && (
                <>
                  {" "}
                  <span className="muted">
                    (<DecisionLink ctx={ctx} id={a.disputed[1]} wv={view} />)
                  </span>
                </>
              )}
            </>
          ) : (
            <None text="no" />
          )}
        </td>
        {water && <td>{a.water ? a.water : <None text="-" />}</td>}
        <td>
          <DecisionLink ctx={ctx} id={a.decision} wv={view} />
        </td>
      </tr>
    );
  };
  return (
    <>
      <div className="scroll">
        <table id="compare" className="compare" aria-label="The point's answer under each worldview">
          <caption>
            Each view's answer ({differ.length - 1} of {answers.length - 1} views differ from de facto)
          </caption>
          <thead>
            <tr>
              <th scope="col">View</th>
              <th scope="col">Country</th>
              <th scope="col">Admin 1</th>
              {admin2 && <th scope="col">Admin 2</th>}
              <th scope="col">Disputed</th>
              {water && <th scope="col">Water</th>}
              <th scope="col">Decision</th>
            </tr>
          </thead>
          <tbody>{differ.map(([v, a]) => row(v, a))}</tbody>
        </table>
      </div>
      <p className="muted same-views">
        As de facto:{" "}
        {agree.length
          ? joined(
              agree.map(([v, a]) => (
                <button
                  type="button"
                  className={`view small${v === current ? " current" : ""}`}
                  data-view={v}
                  data-wv={v}
                  data-answer={JSON.stringify(a)}
                  title={`${v}: ${viewName(ctx.register, v)}`}
                  onClick={() => worldviewActions.choose(v)}
                >
                  {v}
                </button>
              )),
            )
          : "none"}
      </p>
    </>
  );
}

/** Every place's names in every language, each with its source; a place with none is not a list. */
export function Names({ ctx, blocks }: { ctx: Context; blocks: NameBlock[] }) {
  return (
    <>
      {blocks.map(({ label, place, found }, i) => {
        if (!found || !found.names.length) {
          return (
            <p key={i} className="names-empty" aria-disabled="true">
              {label}: {place.name} <span className="muted">no other names in the open packs</span>
            </p>
          );
        }
        return (
          <details key={i} className="names" data-layer={place.layer}>
            <summary>
              {label}: {found.name ?? place.name}{" "}
              <span className="muted">
                {found.names.length} names{found.name_en ? `; English ${found.name_en}` : ""}
              </span>
            </summary>
            <table className="names-table">
              <thead>
                <tr>
                  <th scope="col">Name</th>
                  <th scope="col">Language</th>
                  <th scope="col">Kind</th>
                  <th scope="col">Source</th>
                </tr>
              </thead>
              <tbody>
                {found.names.map((n, k) => {
                  const info = ctx.sources[n.source];
                  return (
                    <tr key={k}>
                      <td lang={n.tag}>{n.text}</td>
                      <td>
                        <code>{n.tag}</code>
                      </td>
                      <td>{n.kind}</td>
                      <td>
                        {info ? (
                          <span title={`${info.name}\nLicence: ${info.licence_name}`}>
                            {n.source} <span className="lic">{info.licence}</span>
                          </span>
                        ) : (
                          n.source
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </details>
        );
      })}
    </>
  );
}
