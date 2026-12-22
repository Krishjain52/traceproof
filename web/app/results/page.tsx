import type { Metadata } from "next";
import { num, pct, range, results_ as r } from "@/lib/data";

export const metadata: Metadata = { title: "Results" };

const MODELS: [string, string][] = [
  ["rules", "Simple rules"], ["logistic", "Logistic regression"], ["tabular", "XGBoost, table features"],
  ["graph", "XGBoost, plus graph features"], ["tabular_no_v", "XGBoost, table, without V columns"],
  ["graph_no_v", "XGBoost, graph, without V columns"],
];
const AGENTS: [string, string][] = [
  ["always_escalate", "Escalate everything"], ["A_detector", "Detector alone"], ["B_one_shot", "One-shot model"],
  ["D_before_checker", "Full system, before the checker"], ["D_full_system", "Full system"],
];

export default function Results() {
  const test = r.test_vesta?.models;
  const model = (k: string) => (test ? test[k] : r[`vesta_validation_${k}`]);
  const versions = Object.values<any>(r.agent_validation?.versions ?? {});
  const agent = r.test_agent ?? versions.at(-1);
  const checker = r.checker_error_rates;
  return (
    <>
      <h1>Results</h1>
      <section>
        <h2>Fraud detection on real transactions</h2>
        <p>Anonymised card payments from the Vesta / IEEE-CIS dataset, split by time. {test ? "Scored once on the final 25% of the period." : "These are validation numbers. The final test is pending."}</p>
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Model results, scrollable"><table>
          <thead><tr><th>Model</th><th className="right">Average precision</th><th className="right">95% interval</th><th className="right">Fraud caught</th><th className="right">Precision</th><th className="right">Flagged</th></tr></thead>
          <tbody>{MODELS.map(([k, name]) => { const m = model(k), b = m?.budgets?.["0.05"]; return (
            <tr key={k}><td>{name}</td><td className="right">{num(m?.average_precision)}</td><td className="right">{range(m?.interval_95?.average_precision, false)}</td>
              <td className="right">{pct(b?.recall)}</td><td className="right">{pct(b?.precision)}</td><td className="right">{pct(b?.flag_rate)}</td></tr>); })}</tbody>
        </table></div>
        <p className="muted small">The threshold flags 5% of validation transactions. Average precision runs from the fraud rate (a random guess) to 1.</p>
      </section>
      <section>
        <h2>Does the agent help?</h2>
        <p>The same alerts, decided in different ways. Synthetic data, {agent ? `${agent.cases} cases` : "pending"}, half laundering and half innocent. {r.test_agent ? "Final test." : "These are validation numbers. The final test is pending."}</p>
        <div className="table-wrap" tabIndex={0} role="region" aria-label="Agent results, scrollable"><table>
          <thead><tr><th>Method</th><th className="right">Correct</th><th className="right">Decided</th><th className="right">Correct when decided</th><th className="right">Laundering escalated</th><th className="right">Innocent cleared</th></tr></thead>
          <tbody>{AGENTS.map(([k, name]) => { const v = agent?.verdicts?.[k]; const f = (x: any) => (x ? `${x.hits} of ${x.n}` : "Pending"); return (
            <tr key={k}><td>{name}</td><td className="right">{f(v?.correct_overall)}</td><td className="right">{f(v?.coverage)}</td><td className="right">{f(v?.correct_when_covered)}</td>
              <td className="right">{f(v?.laundering_escalated)}</td><td className="right">{f(v?.innocent_cleared)}</td></tr>); })}</tbody>
        </table></div>
        {agent && <p>Compared with the detector alone, the full system fixed <strong>{agent.D_versus_A.helped}</strong> decisions and broke <strong>{agent.D_versus_A.hurt}</strong> (exact McNemar p = {num(agent.D_versus_A.mcnemar_exact_p, 2)}). A sample this small can only show large differences.</p>}
      </section>
      <section>
        <h2>Does the checker work?</h2>
        {checker ? <p>Correct claims were deliberately corrupted with a wrong amount, account, date or direction. The checker caught <strong>{checker.corrupted_claims_caught} of {checker.corrupted_claims}</strong> corrupted claims and wrongly rejected <strong>{checker.correct_claims_rejected} of {checker.correct_claims}</strong> correct ones (synthetic data).</p> : <p>Pending</p>}
        <p className="muted">This shows that stated facts match the data. It does not show that the conclusion drawn from them is right.</p>
      </section>
    </>
  );
}
