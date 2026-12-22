"use client";
import { useState } from "react";
import type { Case } from "@/lib/data";
import { day, fmt, sentence } from "@/lib/words";
import Graph, { edgeKey } from "./Graph";

export default function CaseView({ c }: { c: Case }) {
  const [active, setActive] = useState<string | null>(null);
  const claim = c.claims.find((x) => x.id === active);
  const lit = claim?.edges ?? [];
  const listed = claim ? c.edges.filter((e) => lit.includes(edgeKey(e))) : c.edges;
  const rows = listed.flatMap((e) => e.transactions.map((t) => ({ ...t, e }))).sort((a, b) => a.time.localeCompare(b.time));
  const unseen = c.hidden.sources + c.hidden.destinations;
  return (
    <div className="workbench">
      <section aria-labelledby="claims-h">
        <h2 id="claims-h">What the agent claimed</h2>
        <p className="quiet">Code recalculated each claim from the raw payments. Pick one to see the payments behind it.</p>
        {c.claims.map((x) => (
          <button key={x.id} className="claim" aria-pressed={active === x.id} onClick={() => setActive(active === x.id ? null : x.id)}>
            <span>{sentence(x)}</span>
            <small>
              <b className={x.status === "supported" ? "ok" : "no"}>{x.status === "supported" ? "✓ Checked" : "✕ Rejected"}</b>
              {" "}{x.status === "supported" ? `The agent says this points to ${x.supports === "suspicion" ? "laundering" : "innocence"}.` : `${x.reason[0].toUpperCase()}${x.reason.slice(1)}.`}
            </small>
          </button>
        ))}
        {c.claims.length === 0 && <p>The agent made no claims.</p>}
      </section>
      <section aria-labelledby="flow-h">
        <h2 id="flow-h">Where the money went</h2>
        <p className="quiet">Money moves from left to right. The dark box is the account under investigation.{unseen > 0 && ` ${unseen} more accounts are not drawn.`}</p>
        <div className="scroll plate" tabIndex={0} role="region" aria-label="Money flow, scrollable"><Graph account={c.account} edges={c.edges} lit={lit} /></div>
        <details open={claim !== undefined || rows.length <= 8}>
          <summary>{claim ? "Payments between the accounts in this claim" : "Payments in this picture"} ({rows.length})</summary>
          <div className="scroll" tabIndex={0} role="region" aria-label="Payments, scrollable">
            <table>
              <thead><tr><th>Time</th><th>From</th><th>To</th><th className="r">Amount</th><th>Type</th></tr></thead>
              <tbody>{rows.slice(0, 60).map((t) => (
                <tr key={t.id}><td>{day(t.time)}</td><td className="id">{t.e.from}</td><td className="id">{t.e.to}</td><td className="r">{fmt(t.amount)} {t.currency}</td><td>{t.format}</td></tr>
              ))}</tbody>
            </table>
          </div>
        </details>
      </section>
    </div>
  );
}
