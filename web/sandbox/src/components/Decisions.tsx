// The Decisions tab (decisions.ts): the register's entries with their computed status, and an entry
// open: its status and approval, what it depends on, its focus looked up under each of its views, and
// its text. The text is the register's markdown, rendered and escaped by markdown.ts.

import { useLayoutEffect, useMemo, useRef } from "react";

import {
  type Cells,
  type Decision,
  type Dependency,
  type Named,
  type Register,
  STATUS_TITLES,
  type Status,
  decisionsActions,
  decisionsState,
  entryLink,
  fullName,
  shortHash,
  titleIdentifiers,
} from "@/decisions";
import { useStore } from "@/lib/store";
import { renderMarkdown } from "@/markdown";
import { worldviewActions, worldviewState } from "@/pagestate";
import { DE_FACTO } from "@/route";

const suffixOf = (wv: string) => (wv === DE_FACTO ? "" : `&wv=${wv}`);

function StatusBadge({ status, extra = "" }: { status: Status; extra?: string }) {
  return (
    <span className={`badge status-${status}`} title={STATUS_TITLES[status] + extra}>
      {status}
    </span>
  );
}

/** The entry's computed status, and whether it is to be looked at closely. */
function Badges({ decision, register }: { decision: Decision; register: Register }) {
  const reasons = decision.expiry.reasons.length ? `:\n${decision.expiry.reasons.join("\n")}` : "";
  return (
    <>
      <StatusBadge status={decision.status} extra={reasons} />
      {register.closer.has(decision.id) && (
        <>
          {" "}
          <span className="badge closer" title={decision.closer_look?.why ?? "Listed under “Needs a closer look” in INDEX.md"}>
            Needs a closer look
          </span>
        </>
      )}
    </>
  );
}

/** One dependency: what it is, its hash, and whether it changed since approval. */
function DependencyItem({ d, register, wv }: { d: Dependency; register: Register; wv: string }) {
  let what;
  let state = null;
  if (d.kind === "decision") {
    const target = register.decisions.find((x) => x.id === d.ref);
    what = (
      <a href={`#decision=${encodeURIComponent(d.ref)}${suffixOf(wv)}`}>
        <span className="id">{d.ref}</span>
        {target?.title ?? ""}
      </a>
    );
    if (d.status) state = <StatusBadge status={d.status} />;
  } else {
    const named = fullName(register, d.ref.trim());
    what = (
      <>
        <span className="muted">{d.kind === "input" ? "sources.lock.json" : "dataset"}</span>{" "}
        <code title={named} className={named ? "named" : undefined}>
          {d.ref}
        </code>
      </>
    );
    state = (
      <code className="hash" title={`pinned ${d.pinned ?? "none"}\ncurrent ${d.current ?? "missing"}${d.approved ? `\napproved ${d.approved}` : ""}`}>
        {shortHash(d.pinned)}
      </code>
    );
  }
  let marker = null;
  if (d.changed_since_approval) {
    marker = (
      <span className="badge changed" title={`Approved ${shortHash(d.approved)}, now ${shortHash(d.current)}${d.kind === "decision" ? ` (${d.status})` : ""}`}>
        changed since approval
      </span>
    );
  } else if (d.changed) {
    marker = (
      <span className="badge changed" title={`Pinned ${shortHash(d.pinned)}, now ${shortHash(d.current)}`}>
        changed since pinned
      </span>
    );
  }
  return (
    <li className={`dep dep-${d.kind}${d.changed_since_approval || d.changed ? " is-changed" : ""}`} data-key={d.key}>
      {what} {state}
      {marker && <> {marker}</>}
    </li>
  );
}

function PlaceName({ place }: { place: Named | null }) {
  if (!place?.name) return <span className="none">none</span>;
  return <span title={place.id || undefined}>{place.name}</span>;
}

/** A view's answer cells, or where they are coming. */
function AnswerCells({ cells }: { cells: Cells | undefined }) {
  if (!cells) {
    return (
      <td colSpan={4} className="pending">
        looking up…
      </td>
    );
  }
  if ("error" in cells) {
    return (
      <td colSpan={4} className="error">
        {cells.error}
      </td>
    );
  }
  return (
    <>
      <td>{cells.label}</td>
      <td>
        <PlaceName place={cells.country} />
      </td>
      <td>
        <PlaceName place={cells.admin1} />
      </td>
      <td>
        {cells.disputed ? (
          <>
            {cells.disputed.name ?? "yes"} <span className="muted">({cells.disputed.applied_view ?? ""})</span>
          </>
        ) : (
          <span className="none">no</span>
        )}
      </td>
    </>
  );
}

/** The entry's text: markdown, its links to other entries kept in the Sandbox, its identifiers named. */
function EntryBody({ decision, register, wv }: { decision: Decision; register: Register; wv: string }) {
  const body = useRef<HTMLElement>(null);
  const rendered = useMemo(() => {
    try {
      return { html: renderMarkdown(decision.markdown, entryLink(wv)).html };
    } catch (error) {
      return { text: String(error) };
    }
  }, [decision, wv]);
  useLayoutEffect(() => {
    if (body.current && "html" in rendered) titleIdentifiers(body.current, register);
  }, [rendered, register]);
  return "html" in rendered ? (
    <article id="entry-body" ref={body} className="markdown" dangerouslySetInnerHTML={{ __html: rendered.html ?? "" }} />
  ) : (
    <article id="entry-body" ref={body} className="markdown">
      {rendered.text}
    </article>
  );
}

function NavButton({ id, label, target }: { id: string; label: string; target: Decision | undefined }) {
  return (
    <button
      type="button"
      id={id}
      title={target ? `${target.id} ${target.title}` : ""}
      disabled={!target}
      data-id={target?.id ?? ""}
      onClick={() => target && decisionsActions.go(target.id)}
    >
      {label}
    </button>
  );
}

function Entry({ decision, register, rows, wv }: { decision: Decision; register: Register; rows: Record<string, Cells>; wv: string }) {
  const i = register.decisions.indexOf(decision);
  const { lat, lon, zoom } = decision.focus;
  return (
    <>
      <nav className="entry-nav" aria-label="Decision navigation">
        <NavButton id="prev" label="← Prev" target={register.decisions[i - 1]} />
        <button type="button" id="to-list" onClick={() => decisionsActions.toList()}>
          All decisions
        </button>
        <span id="position">
          {i + 1} / {register.decisions.length}
        </span>
        <NavButton id="next" label="Next →" target={register.decisions[i + 1]} />
      </nav>
      <h2 id="entry-title">
        <span className="id">{decision.id}</span> {decision.title}
      </h2>
      <p id="entry-meta">
        <Badges decision={decision} register={register} />{" "}
        <span className="muted">
          focus {lat}, {lon}, zoom {zoom}
        </span>
      </p>
      <div className="scroll">
        <table id="views-table">
          <caption>The focus point looked up live under each view</caption>
          <thead>
            <tr>
              <th scope="col">View</th>
              <th scope="col">Register's label</th>
              <th scope="col">Label</th>
              <th scope="col">Country</th>
              <th scope="col">Admin-1</th>
              <th scope="col">Disputed</th>
            </tr>
          </thead>
          <tbody>
            {decision.views.map((view) => {
              const expected = view === DE_FACTO ? decision.label : (decision.view_labels[view] ?? "");
              const current = view === wv;
              return (
                <tr key={view} data-view={view} className={current ? "current" : undefined}>
                  <th>
                    <button
                      type="button"
                      className={`view${current ? " current" : ""}`}
                      data-wv={view}
                      title={`${view}: ${fullName(register, view) ?? view}. Show the map under this view`}
                      onClick={() => worldviewActions.choose(view)}
                    >
                      {view}
                    </button>
                  </th>
                  <td className="expected">{expected}</td>
                  <AnswerCells cells={rows[view]} />
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <details id="entry-deps-box" open>
        <summary>Depends on</summary>
        <p id="entry-approval" className="muted">
          {decision.approval ? (
            <>
              Approved by {decision.approval.by} on {decision.approval.date}
              {decision.status === "expired" && (
                <>
                  ; <strong>expired</strong>: {decision.expiry.reasons.join("; ")}
                </>
              )}
            </>
          ) : (
            `Not approved (${decision.recorded_status}). Hashes are the pins the record was written against.`
          )}
        </p>
        <ul id="entry-deps">
          {decision.dependencies.map((d) => (
            <DependencyItem key={d.key} d={d} register={register} wv={wv} />
          ))}
        </ul>
      </details>
      <EntryBody decision={decision} register={register} wv={wv} />
    </>
  );
}

export function Decisions() {
  const { loaded, register, entry, rows } = useStore(decisionsState);
  const { wv } = useStore(worldviewState);
  const count = (s: string) => register?.decisions.filter((d) => d.status === s).length ?? 0;
  return (
    <>
      <section id="entry" hidden={!entry}>
        {entry && register && <Entry decision={entry} register={register} rows={rows} wv={wv} />}
      </section>
      <section id="decisions" hidden={!!entry}>
        <h1>Decisions</h1>
        <p id="decisions-count" className="muted">
          {register
            ? `${register.decisions.length} entries: ${count("approved")} approved, ${count("expired")} expired, ` +
              `${count("proposed")} proposed; ${register.closer.size} to look at closely`
            : loaded
              ? "No register is served: start `placewise sandbox --decisions DIR`."
              : ""}
        </p>
        <ol id="decision-list">
          {register?.decisions.map((d) => (
            <li
              key={d.id}
              className={`${register.closer.has(d.id) ? "closer" : ""}${d.id === entry?.id ? " current" : ""} status-${d.status}`}
              data-id={d.id}
            >
              <a href={`#decision=${encodeURIComponent(d.id)}${suffixOf(wv)}`}>
                <span className="id">{d.id}</span> {d.title}
              </a>{" "}
              <Badges decision={d} register={register} /> <div className="label">{d.label}</div>
            </li>
          ))}
        </ol>
      </section>
    </>
  );
}
