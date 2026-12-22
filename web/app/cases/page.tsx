import type { Metadata } from "next";
import CaseList from "@/components/CaseList";
import { allCases, results_ as r } from "@/lib/data";
import { agentOutcome, headline, modelOutcome } from "@/lib/words";

export const metadata: Metadata = { title: "Cases" };

export default function Cases() {
  const rows = [...allCases].sort((a, b) => b.score - a.score).map((c) => ({
    id: c.id, title: headline(c), account: c.account, score: c.score, agent: agentOutcome(c), model: modelOutcome(c),
  }));
  return (
    <section className="band">
      <h1>All {rows.length} test cases</h1>
      <p className="lead">Each one is an account that the fraud model thought worth a look. Half were laundering and half were innocent, a balance chosen for the test. Open a case to see the money, the claims and the agent’s note.</p>
      <p className="quiet">An alert alone is not a verdict. In this test, the model calls an account suspicious when its score is {r.frozen.detector_cutoff_for_condition_a.toFixed(2)} or higher, a limit set before the test.</p>
      <CaseList rows={rows} />
    </section>
  );
}
