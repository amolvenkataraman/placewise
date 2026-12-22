// The card of an area clicked on the map (card.ts): where it lies, what it is, its facts, the
// worldviews that see it otherwise, the other areas there, and its names.

import { Fragment } from "react";

import { Skeleton } from "@/components/Answer";
import { kindOf } from "@/card";
import { type CardPanel, type Context, type Fact, licenceLabel, viewName } from "@/inspector";
import { worldviewActions } from "@/pagestate";

function Head({ card }: { card: CardPanel }) {
  return (
    <>
      <h2 id="card-title">{card.name}</h2>
      <p className="card-kind">{kindOf(card.area)}</p>
    </>
  );
}

function FactValue({ ctx, value }: { ctx: Context; value: Fact[1] }) {
  if ("text" in value) return <>{value.text}</>;
  if ("codes" in value) {
    return (
      <>
        {value.codes.map((c, i) => (
          <Fragment key={i}>
            {i ? " " : null}
            <code>{c}</code>
          </Fragment>
        ))}
      </>
    );
  }
  return (
    <>
      {value.sources.map((s, i) => {
        const info = ctx.sources[s];
        return (
          <Fragment key={s}>
            {i ? " " : null}
            {info ? (
              <a className="src" href={info.url} target="_blank" rel="noopener" title={info.credit}>
                {info.name} <span className="lic">{licenceLabel(info.licence)}</span>
              </a>
            ) : (
              s
            )}
          </Fragment>
        );
      })}
    </>
  );
}

/** The names, read once the card is drawn: a list to open, or a line saying there are none. */
function CardNames({ card }: { card: CardPanel }) {
  if (card.names === undefined) return null;
  if (card.names === null) {
    return (
      <p className="card-names names-empty" aria-busy="true">
        Names in every language <span className="muted">looking…</span>
      </p>
    );
  }
  if (!card.names.names.length) {
    return (
      <p className="card-names names-empty" aria-disabled="true">
        Names in every language <span className="muted">none: the open packs hold no other names for it</span>
      </p>
    );
  }
  return (
    <details className="card-names">
      <summary>
        Names in every language <span className="muted">{card.names.names.length}</span>
      </summary>
      <table className="names-table">
        <thead>
          <tr>
            <th scope="col">Name</th>
            <th scope="col">Language</th>
            <th scope="col">Kind</th>
          </tr>
        </thead>
        <tbody>
          {card.names.names.map((n, i) => (
            <tr key={i}>
              <td lang={n.tag} dir="auto">
                {n.text}
              </td>
              <td>
                <code>{n.tag}</code>
              </td>
              <td>{n.kind}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

export function Card({ ctx, card, current }: { ctx: Context; card: CardPanel; current: string }) {
  if (!card.ready) {
    return (
      <article className="card">
        <nav className="crumbs" aria-label="Where it is">
          <Skeleton lines={1} />
        </nav>
        <Head card={card} />
        <Skeleton lines={4} />
      </article>
    );
  }
  return (
    <article className="card">
      <nav className="crumbs" aria-label="Where it is">
        <ol>
          {card.steps.map((s, i) => (
            <li key={s.id}>
              <button type="button" data-step={i} onClick={() => card.open(s)}>
                {s.name}
              </button>
            </li>
          ))}
          <li aria-current="true">{card.name}</li>
        </ol>
      </nav>
      <Head card={card} />
      <dl className="facts">
        {card.facts.map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>
              <FactValue ctx={ctx} value={v} />
            </dd>
          </div>
        ))}
      </dl>
      {card.differ.length > 0 && (
        <section className="card-views">
          <h3>
            Seen otherwise by {card.differ.length} worldview{card.differ.length > 1 ? "s" : ""}
          </h3>
          <p>
            {card.differ.map((v, i) => (
              <Fragment key={v}>
                {i ? " " : null}
                <button
                  type="button"
                  className={`chip view${v === current ? " current" : ""}`}
                  data-wv={v}
                  title="Show the map under this worldview"
                  onClick={() => worldviewActions.choose(v)}
                >
                  {viewName(ctx.register, v)}
                </button>
              </Fragment>
            ))}
          </p>
        </section>
      )}
      {card.rest.length > 0 && (
        <section>
          <h3>Also here</h3>
          <ul className="also">
            {card.rest.map((o, i) => (
              <li key={`${o.id}-${i}`}>
                <button type="button" data-other={i} onClick={() => card.open(o)}>
                  {o.name}
                </button>{" "}
                <span className="muted">{kindOf(o)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <CardNames card={card} />
      <p>
        <button type="button" className="primary" id="card-resolve" onClick={() => card.resolve()}>
          Resolve this exact point
        </button>{" "}
        <span className="muted">or double-click the map</span>
      </p>
    </article>
  );
}
