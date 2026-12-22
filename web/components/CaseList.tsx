"use client";
import Link from "next/link";
import { useState } from "react";
import type { Outcome } from "@/lib/words";
import { Tag } from "./Mark";

export type Row = { id: string; title: string; account: string; score: number; agent: Outcome | null; model: Outcome | null };
const FILTERS: [string, string, (r: Row) => boolean][] = [
  ["all", "All", () => true],
  ["broke", "Agent broke a good decision", (r) => r.model === "right" && r.agent === "wrong"],
  ["fixed", "Agent fixed a bad one", (r) => r.model === "wrong" && r.agent === "right"],
  ["both", "Both right", (r) => r.model === "right" && r.agent === "right"],
  ["person", "Left to a person", (r) => r.agent === "person"],
];

export default function CaseList({ rows }: { rows: Row[] }) {
  const [pick, setPick] = useState("all");
  const shown = rows.filter(FILTERS.find(([k]) => k === pick)![2]);
  return (
    <>
      <div className="filters" role="group" aria-label="Filter cases">
        {FILTERS.map(([k, name, test]) => (
          <button key={k} aria-pressed={pick === k} onClick={() => setPick(k)}>{name} <span>{rows.filter(test).length}</span></button>
        ))}
      </div>
      <ul className="cases" aria-live="polite">
        {shown.map((r) => (
          <li key={r.id}>
            <Link href={`/case/${r.id}/`}>
              <span className="what"><b>{r.title}</b><small>Case {r.id}, account {r.account}</small></span>
              <span className="score"><small>Suspicion score {r.score.toFixed(2)}</small><i><u style={{ width: `${r.score * 100}%` }} /></i></span>
              <span><small>Fraud model</small>{r.model ? <Tag o={r.model} /> : "Pending"}</span>
              <span><small>AI agent</small>{r.agent ? <Tag o={r.agent} /> : "Pending"}</span>
            </Link>
          </li>
        ))}
      </ul>
    </>
  );
}
