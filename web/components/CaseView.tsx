"use client";
import { useMemo, useState } from "react";
import type { Case, Claim, Edge } from "@/lib/data";

const WIDTH = 760, ROW = 46, NODE_W = 172, NODE_H = 28;
const key = (e: Edge) => `${e.from}>${e.to}`;
const fmt = (x: number) => x.toLocaleString("en-US", { maximumFractionDigits: 2 });
const day = (t: string) => t.replace("T", " ").slice(0, 16);

function sentence(c: Claim): string {
  const when = c.start && !c.start.startsWith("1970") ? ` from ${day(c.start)} to ${day(c.end!)}` : c.end ? ` up to ${day(c.end)}` : "";
  const v = c.value == null ? "" : fmt(c.value);
  switch (c.type) {
    case "SUM_IN": return `${c.account} received ${v} ${c.currency}${when}.`;
    case "SUM_OUT": return `${c.account} sent ${v} ${c.currency}${when}.`;
    case "COUNT_SOURCES": return `${v} accounts paid ${c.account}${when}.`;
    case "COUNT_DESTINATIONS": return `${c.account} paid ${v} accounts${when}.`;
    case "PASS_THROUGH_RATIO": return `Money out was ${v} times money in, in ${c.currency}${when}.`;
    case "TIME_GAP": return `${v} minutes passed between two transactions of ${c.account}.`;
    case "PATH_EXISTS": return `Money can be followed from ${c.account} to ${c.target} in ${c.txn_ids!.length} step${c.txn_ids!.length > 1 ? "s" : ""}.`;
    case "CYCLE_EXISTS": return `Money left ${c.account} and came back in ${c.txn_ids!.length} steps.`;
    case "PEER_PERCENTILE": return `Total ${c.metric === "SUM_IN" ? "received" : "sent"} in ${c.currency} is at or above ${v}% of active accounts${when}.`;
    default: return c.type;
  }
}

/** Columns by distance from the alerted account: payers to the left, payees to the right. */
function layout(account: string, edges: Edge[]) {
  const level = new Map<string, number>([[account, 0]]);
  for (let pass = 0; pass < 5; pass++)
    for (const e of edges) {
      const a = level.get(e.from), b = level.get(e.to);
      if (a !== undefined && b === undefined) level.set(e.to, a + 1);
      if (b !== undefined && a === undefined) level.set(e.from, b - 1);
    }
  for (const e of edges) for (const n of [e.from, e.to]) if (!level.has(n)) level.set(n, 1);
  const columns = [...new Set(level.values())].sort((a, b) => a - b);
  const width = Math.max(WIDTH, columns.length * 250);
  const members = columns.map((c) => [...level].filter(([, l]) => l === c).map(([n]) => n).sort());
  const height = Math.max(4, ...members.map((m) => m.length)) * ROW + 24;
  const at = new Map<string, { x: number; y: number }>();
  members.forEach((names, i) => {
    const x = columns.length === 1 ? width / 2 : NODE_W / 2 + 8 + (i * (width - NODE_W - 16)) / (columns.length - 1);
    names.forEach((n, j) => at.set(n, { x, y: height / 2 + (j - (names.length - 1) / 2) * ROW }));
  });
  return { at, width, height };
}

export default function CaseView({ c }: { c: Case }) {
  const [active, setActive] = useState<string | null>(null);
  const { at, width, height } = useMemo(() => layout(c.account, c.edges), [c]);
  const claim = c.claims.find((x) => x.id === active);
  const lit = new Set(claim?.edges ?? []);
  const litNodes = new Set([...lit].flatMap((k) => k.split(">")));
  const listed = claim ? c.edges.filter((e) => lit.has(key(e))) : c.edges;
  const groups: [string, Claim[]][] = [
    ["Points to suspicion", c.claims.filter((x) => x.supports === "suspicion")],
    ["Points to innocence", c.claims.filter((x) => x.supports === "innocence")],
  ];

  return (
    <div className="case-grid">
      <section aria-labelledby="claims-h">
        <h2 id="claims-h">Claims</h2>
        <p className="muted small">Select a claim to see its transactions in the graph.</p>
        {groups.map(([title, list]) => (
          <div key={title} className="claim-group">
            <h3>{title}</h3>
            {list.length === 0 && <p className="muted small">None submitted.</p>}
            {list.map((x) => (
              <button key={x.id} className="claim" aria-pressed={active === x.id}
                onClick={() => setActive(active === x.id ? null : x.id)}>
                <span>{sentence(x)}</span>
                <span className={`check ${x.status}`}>
                  {x.status === "supported" ? "✓ Matches the data" : `✕ ${x.reason}`}
                  {x.transaction_count > 0 && ` · ${x.transaction_count} transaction${x.transaction_count > 1 ? "s" : ""}`}
                </span>
              </button>
            ))}
          </div>
        ))}
      </section>

      <section aria-labelledby="graph-h">
        <h2 id="graph-h">Money flow</h2>
        <div className="graph" tabIndex={0} role="region" aria-label="Money flow graph, scrollable">
          <svg viewBox={`0 0 ${width} ${height}`} style={{ minWidth: Math.min(width, 640) }} role="img"
            aria-label={`Accounts that paid ${c.account} on the left, accounts it paid on the right. The table below lists the same transactions.`}>
            <defs>
              {["idle", "lit"].map((n) => (
                <marker key={n} id={`arrow-${n}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">
                  <path d="M0 0 8 4 0 8z" className={`arrow ${n}`} />
                </marker>
              ))}
            </defs>
            {c.edges.map((e) => {
              const a = at.get(e.from)!, b = at.get(e.to)!, right = b.x >= a.x ? 1 : -1;
              const x1 = a.x + (right * NODE_W) / 2, x2 = b.x - (right * NODE_W) / 2, bend = Math.max(40, Math.abs(x2 - x1) / 2) * right;
              const on = lit.has(key(e));
              return <path key={key(e)} className={`edge ${on ? "lit" : claim ? "dim" : ""}`} markerEnd={`url(#arrow-${on ? "lit" : "idle"})`}
                strokeWidth={Math.min(4, 1 + Math.log2(e.count + 1) / 2)}
                d={`M${x1} ${a.y + right * 3} C${x1 + bend} ${a.y + right * 3} ${x2 - bend} ${b.y + right * 3} ${x2} ${b.y + right * 3}`} />;
            })}
            {[...at].map(([n, p]) => (
              <g key={n} className={`node ${n === c.account ? "alerted" : ""} ${claim && !litNodes.has(n) && n !== c.account ? "dim" : ""}`}>
                <rect x={p.x - NODE_W / 2} y={p.y - NODE_H / 2} width={NODE_W} height={NODE_H} rx="4" />
                <text x={p.x} y={p.y + 4} textAnchor="middle">{n}</text>
              </g>
            ))}
          </svg>
        </div>
        <p className="muted small">
          Payers on the left, the alerted account outlined, payees on the right.
          {c.hidden.sources + c.hidden.destinations > 0 && ` Not drawn: ${c.hidden.sources} other payers and ${c.hidden.destinations} other payees.`}
        </p>

        <h3 aria-live="polite">{claim ? "Payments between the accounts in this claim" : "Transactions in the graph"}</h3>
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Transactions, scrollable">
          <table>
            <thead><tr><th>Time</th><th>From</th><th>To</th><th className="right">Amount</th><th>Type</th></tr></thead>
            <tbody>
              {listed.flatMap((e) => e.transactions.map((t) => ({ ...t, e }))).sort((a, b) => a.time.localeCompare(b.time)).slice(0, 60).map((t) => (
                <tr key={t.id}><td>{day(t.time)}</td><td className="mono">{t.e.from}</td><td className="mono">{t.e.to}</td>
                  <td className="right">{fmt(t.amount)} {t.currency}</td><td>{t.format}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
