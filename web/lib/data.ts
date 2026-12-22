import cases from "@/data/cases.json";
import results from "@/data/results.json";

export type Claim = {
  id: string; type: string; supports: "suspicion" | "innocence"; account: string; target?: string;
  currency?: string; metric?: string; start?: string; end?: string; value?: number;
  txn_ids?: number[]; status: string; reason: string; edges: string[]; transaction_count: number;
};
export type Edge = {
  from: string; to: string; count: number;
  transactions: { id: number; time: string; amount: number; currency: string; format: string }[];
};
export type Case = {
  id: string; account: string; as_of: string; score: number; past_rate: string | null;
  features: { feature: string; value: number | null; pushes_score: string }[];
  recommendation: string; forced_abstention: string | null; repaired: boolean; note: string;
  removed_sentences: string[]; innocent_explanation: string | null; claims: Claim[];
  rejected_first: { type: string; reason: string }[];
  tools: { tool: string; args: Record<string, unknown>; ms: number; error: boolean }[];
  model: string | null; edges: Edge[]; hidden: { sources: number; destinations: number };
  truth: { label: number } | null;
};

export const split = cases.split;
export const allCases = cases.cases as unknown as Case[];
// Result files appear as the project produces them, so every lookup may be missing.
export const results_: Record<string, any> = results;

export const LABEL: Record<string, string> = {
  escalate: "Escalate", likely_legitimate: "Likely legitimate", needs_human: "Needs human",
};

export function outcome(c: Case): "right" | "wrong" | "abstained" | null {
  if (!c.truth) return null;
  if (c.recommendation === "needs_human") return "abstained";
  return (c.recommendation === "escalate") === (c.truth.label === 1) ? "right" : "wrong";
}

export const pct = (x: number | null | undefined, digits = 1) =>
  x == null ? "Pending" : `${(100 * x).toFixed(digits)}%`;
export const num = (x: number | null | undefined, digits = 3) =>
  x == null ? "Pending" : x.toFixed(digits);
export const range = (x: number[] | undefined, asPercent = true) =>
  !x ? "" : asPercent ? `${(100 * x[0]).toFixed(1)}–${(100 * x[1]).toFixed(1)}%` : `${x[0].toFixed(3)}–${x[1].toFixed(3)}`;
export const money = (x: number) =>
  x.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
