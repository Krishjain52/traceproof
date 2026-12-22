import type { Metadata } from "next";
import Link from "next/link";
import CaseView from "@/components/CaseView";
import { LABEL, allCases, outcome } from "@/lib/data";

type Props = { params: Promise<{ id: string }> };
export const dynamicParams = false;
export const generateStaticParams = () => allCases.map((c) => ({ id: c.id }));
export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: `Case ${(await params).id}` };
}

export default async function CasePage({ params }: Props) {
  const { id } = await params;
  const c = allCases.find((x) => x.id === id)!;
  const o = outcome(c);
  return (
    <>
      <p className="small"><Link href="/">All alerts</Link></p>
      <h1>Case {c.id}</h1>
      <dl className="facts">
        <div><dt>Account</dt><dd className="mono">{c.account}</dd></div>
        <div><dt>Data up to</dt><dd>{c.as_of.replace("T", " ").slice(0, 16)}</dd></div>
        <div><dt>Detector score</dt><dd>{c.score.toFixed(2)}</dd></div>
        <div><dt>Agent recommends</dt><dd><span className={`tag ${c.recommendation}`}>{LABEL[c.recommendation]}</span></dd></div>
      </dl>
      {o === "wrong" && (
        <p className="notice"><strong>The agent got this one wrong.</strong> The dataset labels this account {c.truth!.label ? "as laundering" : "as innocent"}. Every claim can be true and the conclusion still wrong, which is why a person decides.</p>
      )}
      {c.forced_abstention && <p className="notice">Sent to a person because {c.forced_abstention}.</p>}

      <section aria-labelledby="note-h">
        <h2 id="note-h">Case note</h2>
        <p className="note">{c.note || "No sentence passed the check, so there is no note."}</p>
        {c.innocent_explanation && <details><summary>Innocent explanation the agent tested (not checked)</summary><p>{c.innocent_explanation}</p></details>}
        {(c.rejected_first.length > 0 || c.removed_sentences.length > 0) && (
          <details>
            <summary>What the checker rejected in the first draft</summary>
            <ul>
              {c.rejected_first.map((r, i) => <li key={i}>{r.type}: {r.reason}</li>)}
              {c.removed_sentences.map((s, i) => <li key={`s${i}`}>Sentence removed: “{s}”</li>)}
            </ul>
          </details>
        )}
      </section>

      <CaseView c={c} />

      <section aria-labelledby="steps-h">
        <h2 id="steps-h">What the agent did</h2>
        <ol className="steps">
          {c.tools.map((t, i) => (
            <li key={i}><span className="mono">{t.tool}</span> <span className="muted small mono">{Object.entries(t.args).map(([k, v]) => `${k}=${v}`).join(", ")}</span></li>
          ))}
        </ol>
        <p className="muted small">Saved run. Model: {c.model ?? "unknown"}.</p>
      </section>
    </>
  );
}
