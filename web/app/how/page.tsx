import type { Metadata } from "next";

export const metadata: Metadata = { title: "How it works" };

export default function How() {
  return (
    <div className="prose">
      <h1>How it works</h1>
      <ol className="flow">
        <li><strong>Detect.</strong> A model scores each account’s activity and raises alerts.</li>
        <li><strong>Investigate.</strong> An AI agent follows the money with read-only tools. It has at most ten tool calls, and it must test an innocent explanation.</li>
        <li><strong>State claims.</strong> The agent submits typed facts, such as “this account received 36,600 US dollars in this window”.</li>
        <li><strong>Check.</strong> Separate code recalculates each claim from the raw transactions. It shares no query code with the agent’s tools and uses no AI. The agent gets one chance to fix a rejected claim.</li>
        <li><strong>Write the note.</strong> Sentences with a number or account that no checked claim supports are removed.</li>
        <li><strong>Decide.</strong> A person decides. The agent cannot change a score, close a case or block an account.</li>
      </ol>
      <h2>Data</h2>
      <p><strong>Vesta / IEEE-CIS:</strong> real, anonymised card payments with fraud labels. Used only to measure fraud detection. Only totals are shown here, never rows.</p>
      <p><strong>IBM AMLworld (HI-Small):</strong> synthetic bank transfers with labelled laundering patterns, under the CDLA-Sharing-1.0 licence. Every case on this site comes from it.</p>
      <h2>Limits</h2>
      <ul>
        <li>In the final test the agent decided worse than the detector alone, so its recommendation should not be relied on.</li>
        <li>The checker covers numbers and accounts. It does not check opinions, and it does not prove that the conclusion is right.</li>
        <li>Agent results come from synthetic data. They may not carry over to a real bank.</li>
        <li>The money tracing is a bounded search, so it can miss a path.</li>
        <li>No working analyst has tested this, so it makes no claim about time saved.</li>
        <li>The Vesta data has no true customer id. “Customer” there is a guess built from card and address fields.</li>
      </ul>
    </div>
  );
}
