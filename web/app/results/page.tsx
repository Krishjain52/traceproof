import type { Metadata } from "next";
import { Tag } from "@/components/Mark";
import { num, pct, range, results_ as r } from "@/lib/data";

export const metadata: Metadata = { title: "Results" };

const MODELS: [string, string][] = [
  ["tabular", "XGBoost"], ["graph", "XGBoost with graph features"], ["tabular_no_v", "XGBoost, no V columns"],
  ["graph_no_v", "XGBoost with graph features, no V columns"], ["gnn", "Graph neural network"],
  ["logistic", "Logistic regression"], ["rules", "Simple rules"],
];
const WAYS: [string, string][] = [
  ["A_detector", "Fraud model alone"], ["D_before_checker", "AI agent, before the checker"],
  ["always_escalate", "Call everyone suspicious"], ["B_one_shot", "AI asked once, no tools"], ["D_full_system", "AI agent, full system"],
];

export default function Results() {
  const t = r.test_vesta, a = r.test_agent, k = r.checker_error_rates, j = r.judging, u = a.unsupported_claims;
  const head = t.models[t.headline_model], b = head.budgets["0.05"], g = t.comparisons.graph_features;
  const top = 0.6; // end of the chart's scale
  const total = (x: Record<string, number>) => Object.values(x).reduce((m, n) => m + n, 0);
  return (
    <>
      <section className="band">
        <h1>Results</h1>
        <p className="lead">There were two tests. One used real card payments to see how well fraud can be detected. The other used synthetic bank accounts to see whether the AI agent helps.</p>
      </section>

      <section className="band tint">
        <h2 className="big">The agent made decisions worse</h2>
        <p className="lead">All five methods judged the same {a.cases} alerts, half laundering and half innocent.</p>
        <div className="bars" role="table" aria-label="Decisions by method">
          {WAYS.map(([key, name]) => {
            const v = a.verdicts[key], right = v.correct_overall.hits, person = v.coverage.n - v.coverage.hits, wrong = v.coverage.hits - right;
            return (
              <div key={key} role="row" className={key === "D_full_system" || key === "A_detector" ? "strong" : ""}>
                <span role="rowheader">{name}</span>
                <span role="cell" className="stack" title={`${right} right, ${person} left to a person, ${wrong} wrong`}>
                  <i className="b-right" style={{ flexGrow: right }}>{right}</i>
                  {person > 0 && <i className="b-person" style={{ flexGrow: person }}>{person}</i>}
                  <i className="b-wrong" style={{ flexGrow: wrong }}>{wrong}</i>
                </span>
              </div>
            );
          })}
        </div>
        <p className="legend"><Tag o="right" /><Tag o="person" /><Tag o="wrong" /></p>
        <p>When the agent and the fraud model both decided, the agent fixed <b>{a.D_versus_A.helped}</b> of the model’s mistakes and broke <b>{a.D_versus_A.hurt}</b> of its correct decisions. A gap this lopsided is very unlikely to be chance (exact McNemar p = {Number(a.D_versus_A.mcnemar_exact_p.toPrecision(2))}).</p>
        <details>
          <summary>All the numbers</summary>
          <div className="scroll"><table>
            <thead><tr><th>Method</th><th className="r">Right</th><th className="r">Decided</th><th className="r">Laundering caught</th><th className="r">Innocent cleared</th></tr></thead>
            <tbody>{WAYS.map(([key, name]) => { const v = a.verdicts[key], f = (x: any) => `${x.hits} of ${x.n}`; return <tr key={key}><td>{name}</td><td className="r">{f(v.correct_overall)}</td><td className="r">{f(v.coverage)}</td><td className="r">{f(v.laundering_escalated)}</td><td className="r">{f(v.innocent_cleared)}</td></tr>; })}</tbody>
          </table></div>
        </details>
      </section>

      <section className="band">
        <h2 className="big">On real payments, a fraud model caught {pct(b.recall, 0)} of fraud</h2>
        <p className="lead">This is a separate model from the one above, because it learned from real, anonymised card payments. It was tested on {head.rows.toLocaleString("en-US")} payments from a later period, flagged {pct(b.flag_rate)} of them, and was right about {pct(b.precision)} of those.</p>
        <h3>Average precision of each model, higher is better</h3>
        <div className="bars" role="table" aria-label="Average precision by model">
          {MODELS.map(([key, name]) => {
            const m = t.models[key], [lo, hi] = m.interval_95.average_precision;
            return (
              <div key={key} role="row" className={key === t.headline_model ? "strong" : ""}>
                <span role="rowheader">{name}{key === t.headline_model && " (chosen before the test)"}</span>
                <span role="cell" className="solo" title={`${num(m.average_precision)}, 95% interval ${range([lo, hi], false)}`}>
                  <i style={{ width: `${(m.average_precision / top) * 100}%` }} /><s style={{ left: `${(lo / top) * 100}%`, width: `${((hi - lo) / top) * 100}%` }} />
                  <b style={{ left: `${(hi / top) * 100}%` }}>{num(m.average_precision)}</b>
                </span>
              </div>
            );
          })}
        </div>
        <p className="quiet">The thin line is the 95% interval. A random guess would score {num(head.fraud_rate)}, the share of payments that are fraud.</p>
        <p>Graph features added nothing measurable here: a change of {num(g.difference)}, with an interval from {num(g.interval_95[0])} to {num(g.interval_95[1])}. The graph neural network lost to XGBoost, which learns from the table directly.</p>
        <details>
          <summary>All the numbers</summary>
          <div className="scroll"><table>
            <thead><tr><th>Model</th><th className="r">Average precision</th><th className="r">95% interval</th><th className="r">Fraud caught</th><th className="r">Precision</th><th className="r">Flagged</th></tr></thead>
            <tbody>{MODELS.map(([key, name]) => { const m = t.models[key], x = m.budgets["0.05"]; return <tr key={key}><td>{name}</td><td className="r">{num(m.average_precision)}</td><td className="r">{range(m.interval_95.average_precision, false)}</td><td className="r">{pct(x.recall)}</td><td className="r">{pct(x.precision)}</td><td className="r">{pct(x.flag_rate)}</td></tr>; })}</tbody>
          </table></div>
        </details>
      </section>

      <section className="band">
        <div className="reasons two">
          <div><h2>The fact checker works</h2>
            <p>I corrupted {k.corrupted_claims.toLocaleString("en-US")} true claims with a wrong amount, account, date or direction. It caught <b>{k.corrupted_claims_caught === k.corrupted_claims ? "all of them" : k.corrupted_claims_caught.toLocaleString("en-US")}</b> and wrongly rejected {k.correct_claims_rejected} of {k.correct_claims} true ones.</p>
            <p>In the agent test, claims the data did not support fell from {u.D_before_checker.hits} of {u.D_before_checker.n} to {u.D_after_checker.hits} of {u.D_after_checker.n}.</p></div>
          <div><h2>But good facts did not make good notes</h2>
            <p>Claude models judged {j.packets.B + j.packets.D} notes without knowing the project or who wrote them. They found {j.statements.full_system.supported} of {total(j.statements.full_system)} statements supported for the full system, and {j.statements.one_shot.supported} of {total(j.statements.one_shot)} for the AI asked once.</p>
            <p>Opinions such as “this looks like bill payments” pass through the checker, and the judges found some of them contradicted.</p></div>
        </div>
      </section>
    </>
  );
}
