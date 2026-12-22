import type { Case, Claim } from "./data";

export const fmt = (x: number) => x.toLocaleString("en-US", { maximumFractionDigits: 2 });
export const day = (t: string) => t.replace("T", " ").slice(0, 16);
/** Add thousands separators to long amounts in a note. Account ids contain "_" and are left alone. */
export const readable = (s: string) =>
  s.replace(/(?<![\w.,])\d{4,}\.\d+(?![\w])/g, (n) => fmt(Number(n)));

export type Outcome = "right" | "wrong" | "person";
export function outcomeOf(decision: string, label: number): Outcome {
  if (decision === "needs_human") return "person";
  return (decision === "escalate") === (label === 1) ? "right" : "wrong";
}
export const agentOutcome = (c: Case): Outcome | null => (c.truth ? outcomeOf(c.recommendation, c.truth.label) : null);
export const modelOutcome = (c: Case): Outcome | null =>
  c.truth?.A_detector ? outcomeOf(c.truth.A_detector, c.truth.label) : null;

export const OUTCOME: Record<Outcome, string> = { right: "Right", wrong: "Wrong", person: "Left to a person" };
export const SAID: Record<string, string> = {
  escalate: "Suspicious", likely_legitimate: "Innocent", needs_human: "Not sure, ask a person",
};

export function headline(c: Case): string {
  const o = agentOutcome(c), flagged = c.recommendation === "escalate";
  if (o === "person") return "The agent left this one to a person";
  if (o === "wrong") return flagged ? "The agent accused an innocent account" : "The agent cleared an account that was laundering";
  if (o === "right") return flagged ? "The agent spotted a laundering account" : "The agent cleared an innocent account";
  return flagged ? "The agent flagged this account" : "The agent cleared this account";
}

export function sentence(c: Claim): string {
  const when = c.start && !c.start.startsWith("1970") ? ` between ${day(c.start)} and ${day(c.end!)}` : "";
  const v = c.value == null ? "" : fmt(c.value);
  switch (c.type) {
    case "SUM_IN": return `${c.account} received ${v} ${c.currency}${when}.`;
    case "SUM_OUT": return `${c.account} sent ${v} ${c.currency}${when}.`;
    case "COUNT_SOURCES": return `${v} other account${c.value === 1 ? "" : "s"} paid ${c.account}${when}.`;
    case "COUNT_DESTINATIONS": return `${c.account} paid ${v} other account${c.value === 1 ? "" : "s"}${when}.`;
    case "PASS_THROUGH_RATIO": return `${c.account} sent ${v} times what it received, in ${c.currency}${when}.`;
    case "TIME_GAP": return `${v} minutes passed between two payments of ${c.account}.`;
    case "PATH_EXISTS": return `Money can be followed from ${c.account} to ${c.target} in ${c.txn_ids!.length} step${c.txn_ids!.length > 1 ? "s" : ""}.`;
    case "CYCLE_EXISTS": return `Money left ${c.account} and came back in ${c.txn_ids!.length} steps.`;
    case "PEER_PERCENTILE": return `${c.account} ${c.metric === "SUM_IN" ? "received" : "sent"} more ${c.currency} than ${v}% of active accounts, or the same${when}.`;
    default: return c.type;
  }
}

const TOOL: Record<string, string> = {
  account_summary: "Added up the money in and out", score_explanation: "Read why the fraud model raised the alert",
  list_transactions: "Listed payments", counterparties: "Listed who paid it, or whom it paid",
  trace_forward: "Followed the money onwards", trace_backward: "Followed the money back to its source",
  find_cycles: "Looked for money coming back", peer_comparison: "Compared it with other accounts",
  pattern_guide: "Looked up laundering patterns",
};
export const toolName = (t: string) => TOOL[t] ?? t;
