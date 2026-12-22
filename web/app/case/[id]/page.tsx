import type { Metadata } from "next";
import Link from "next/link";
import CaseView from "@/components/CaseView";
import { Tag } from "@/components/Mark";
import { allCases } from "@/lib/data";
import { SAID, agentOutcome, headline, modelOutcome, readable, toolName } from "@/lib/words";

type Props = { params: Promise<{ id: string }> };
export const dynamicParams = false;
export const generateStaticParams = () => allCases.map((c) => ({ id: c.id }));
export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: `Case ${(await params).id}` };
}

export default async function CasePage({ params }: Props) {
  const { id } = await params;
  const order = [...allCases].sort((a, b) => b.score - a.score);
  const i = order.findIndex((x) => x.id === id), c = order[i], next = order[(i + 1) % order.length];
  const agent = agentOutcome(c), model = modelOutcome(c);
  return (
    <section className="band case">
      <p className="crumbs"><Link href="/cases/">All cases</Link><Link href={`/case/${next.id}/`}>Next case</Link></p>
      <h1>{headline(c)}</h1>
      <p className="quiet">Case {c.id}, account <span className="id">{c.account}</span>, using payments up to {c.as_of.slice(0, 10)}. Synthetic data, saved run.</p>
      <dl className="verdicts">
        <div><dt>Fraud model said</dt><dd>{c.truth?.A_detector ? SAID[c.truth.A_detector] : "Pending"}</dd><dd>{model && <Tag o={model} />}</dd><dd className="quiet">Suspicion score {c.score.toFixed(2)} out of 1</dd></div>
        <div><dt>AI agent said</dt><dd>{SAID[c.recommendation]}</dd><dd>{agent && <Tag o={agent} />}</dd>{c.forced_abstention && <dd className="quiet">Because {c.forced_abstention}</dd>}</div>
        <div className="truth"><dt>The true answer</dt><dd>{c.truth ? (c.truth.label ? "Laundering" : "Innocent") : "Pending"}</dd><dd className="quiet">From the dataset’s own labels</dd></div>
      </dl>

      <div className="split">
        <section aria-labelledby="note-h">
          <h2 id="note-h">The agent’s note</h2>
          <blockquote>{c.note ? readable(c.note) : "Every sentence failed the check, so nothing is left."}</blockquote>
          <p className="quiet">Numbers and accounts here were checked. Opinions were not.</p>
          {(c.rejected_first.length > 0 || c.removed_sentences.length > 0) && (
            <details>
              <summary>What the checker threw out of the first draft</summary>
              <ul>
                {c.rejected_first.map((x, n) => <li key={n}>A claim was rejected: {x.reason}.</li>)}
                {c.removed_sentences.map((s, n) => <li key={`s${n}`}><del>{readable(s)}</del></li>)}
              </ul>
            </details>
          )}
          {c.innocent_explanation && <details><summary>The innocent explanation it considered</summary><p>{readable(c.innocent_explanation)}</p></details>}
        </section>
        <section aria-labelledby="steps-h">
          <h2 id="steps-h">What it looked at</h2>
          <ol className="steps">{c.tools.map((t, n) => <li key={n}>{toolName(t.tool)}{t.args.account && t.args.account !== c.account ? <> for <span className="id">{String(t.args.account)}</span></> : null}</li>)}</ol>
          <p className="quiet">Model: {c.model ?? "unknown"}</p>
        </section>
      </div>
      <CaseView c={c} />
    </section>
  );
}
