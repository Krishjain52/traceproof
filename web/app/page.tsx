import Link from "next/link";
import { LABEL, allCases, outcome, results_ as r, split } from "@/lib/data";

export default function Alerts() {
  const sorted = [...allCases].sort((a, b) => b.score - a.score);
  const v = r.test_agent?.verdicts;
  return (
    <>
      <h1>Alerts</h1>
      <p className="lead">
        A detector flags accounts. An AI agent then follows the money and drafts a case note, and separate
        code recalculates every claim in it. A person makes the decision.
      </p>
      {v && (
        <p className="notice">
          <strong>What the test found:</strong> on {r.test_agent.cases} test alerts, the detector alone was right on{" "}
          {v.A_detector.correct_overall.hits} and the full system on {v.D_full_system.correct_overall.hits}. Checked facts did not lead
          to better decisions. <Link href="/results/">See the results</Link>
        </p>
      )}
      <p className="muted small">Saved runs on synthetic {split} data. The sample is balanced on purpose, so it does not show real-world rates.</p>
      <div className="table-wrap" tabIndex={0} role="region" aria-label="Alerts, scrollable">
        <table>
          <thead><tr><th>Case</th><th>Account</th><th className="right">Detector score</th><th>Agent recommends</th><th className="right">Claims that check out</th><th>Against the dataset label</th></tr></thead>
          <tbody>
            {sorted.map((c) => {
              const o = outcome(c);
              return (
                <tr key={c.id}>
                  <td><Link href={`/case/${c.id}/`}>{c.id}</Link></td>
                  <td className="mono">{c.account}</td>
                  <td className="right">{c.score.toFixed(2)}</td>
                  <td><span className={`tag ${c.recommendation}`}>{LABEL[c.recommendation]}</span></td>
                  <td className="right">{c.claims.filter((x) => x.status === "supported").length} of {c.claims.length}</td>
                  <td>{o === "right" ? "Correct" : o === "wrong" ? <strong className="wrong">Wrong</strong> : o === "abstained" ? "Left to a person" : "Pending"}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </>
  );
}
