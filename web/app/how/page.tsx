import type { Metadata } from "next";

export const metadata: Metadata = { title: "Method" };

const STEPS: [string, string][] = [
  ["Detect", "A model scores each account’s activity and raises alerts."],
  ["Investigate", "An AI agent uses read-only tools to follow the money. It has at most ten tool calls and must consider an innocent explanation."],
  ["Claim", "It submits facts in a fixed format, such as “this account received 36,600 US dollars in this period”."],
  ["Check", "Separate code recalculates each fact from the raw payments. It uses no AI and shares no query code with the agent. The agent gets one chance to fix a rejected claim."],
  ["Write", "Sentences with a number or account that no checked claim supports are deleted."],
  ["Decide", "A person decides. The agent cannot change a score, close a case or block an account."],
];

export default function How() {
  return (
    <>
      <section className="band">
        <h1>How it works</h1>
        <ol className="flowlist">{STEPS.map(([a, b]) => <li key={a}><h2>{a}</h2><p>{b}</p></li>)}</ol>
      </section>
      <section className="band tint">
        <h2 className="big">The data</h2>
        <div className="reasons two">
          <div><h3>Real card payments</h3><p>590,540 anonymised payments from Vesta, released for the IEEE-CIS fraud competition. They were used only to test fraud detection. This site shows totals, never single payments.</p></div>
          <div><h3>Synthetic bank transfers</h3><p>IBM’s AMLworld dataset (HI-Small, CDLA-Sharing-1.0 licence), which has labelled laundering patterns. Every case on this site comes from it.</p></div>
        </div>
      </section>
      <section className="band">
        <h2 className="big">Limits</h2>
        <ul className="limits">
          <li>The agent decided worse than the fraud model alone, so its recommendation should not be relied on.</li>
          <li>The checker covers numbers and accounts. It does not check opinions or prove that a conclusion is right.</li>
          <li>The agent was tested on synthetic data only. The result may not carry over to a real bank.</li>
          <li>Money tracing is a limited search, so it can miss a path.</li>
          <li>No working analyst has used this, so it makes no claim about time saved.</li>
          <li>The real payments have no customer id. “Customer” is a guess built from card and address fields.</li>
        </ul>
      </section>
    </>
  );
}
