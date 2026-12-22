import Link from "next/link";
import { Field, Tag } from "@/components/Mark";
import { allCases, pct, results_ as r } from "@/lib/data";
import { agentOutcome, fmt, headline, modelOutcome, readable, sentence, type Outcome } from "@/lib/words";

const EXAMPLE = "T018"; // small enough to follow, and it shows the main finding

export default function Home() {
  const agent = allCases.map(agentOutcome).filter(Boolean) as Outcome[];
  const model = allCases.map(modelOutcome).filter(Boolean) as Outcome[];
  const right = (x: Outcome[]) => x.filter((o) => o === "right").length;
  const c = allCases.find((x) => x.id === EXAMPLE) ?? allCases[0];
  const paidIn = c.edges.find((e) => e.to === c.account), paidOut = c.edges.find((e) => e.from === c.account);
  const amount = (e: typeof paidIn) => e && `${fmt(Math.round(e.transactions[0].amount))} ${e.transactions[0].currency}`;
  const fraud = r.test_vesta.models[r.test_vesta.headline_model], b = fraud.budgets["0.05"];
  const u = r.test_agent.unsupported_claims, d = r.test_agent.D_versus_A;
  return (
    <>
      <section className="band hero">
        <div>
          <h1>Can an AI agent be trusted to investigate fraud?</h1>
          <p className="lead">I built one that follows the money through suspicious bank accounts, with separate code checking its facts. Then I gave it the same {allCases.length} alerts as an ordinary fraud model. <strong>The ordinary model won.</strong></p>
          <p className="actions"><a className="button" href="#example">Follow one case</a><Link href="/cases/">Browse all {allCases.length}</Link></p>
        </div>
        <figure>
          <div className="duel">
            <div><h2>Fraud model alone</h2><p><b>{right(model)}</b> of {model.length} right</p><Field list={model} label={`${right(model)} of ${model.length} right`} /></div>
            <div><h2>With the AI agent</h2><p><b>{right(agent)}</b> of {agent.length} right</p><Field list={agent} label={`${right(agent)} of ${agent.length} right`} /></div>
          </div>
          <figcaption><Tag o="right" /><Tag o="person" /><Tag o="wrong" /><span>Each mark is one alert, on synthetic bank data.</span></figcaption>
        </figure>
      </section>

      <section className="band" id="example">
        <h2 className="big">One alert, from start to finish</h2>
        <p className="lead">This is a saved run, not a mock-up. The agent’s checked facts were true, and its conclusion was still wrong.</p>
        <ol className="story">
          <li>
            <div><h3>The fraud model raises an alert</h3><p>It scores every account by how suspicious its activity looks. This one scores near the top.</p></div>
            <div className="gauge"><p><b>{c.score.toFixed(2)}</b> out of 1</p><i><u style={{ width: `${c.score * 100}%` }} /></i>{c.past_rate && <small>{c.past_rate.split(" of ")[0]} of past alerts with scores like this were laundering.</small>}</div>
          </li>
          <li>
            <div><h3>The agent follows the money</h3><p>It chooses from nine read-only tools to see who paid the account and where the money went next.</p></div>
            <div className="chain">
              <p>Another account<span className="id">{paidIn?.from}</span></p><b>{amount(paidIn)}</b>
              <p className="main">The account in question<span className="id">{c.account}</span></p><b>{amount(paidOut)}</b>
              <p>A third account<span className="id">{paidOut?.to}</span></p>
            </div>
          </li>
          <li>
            <div><h3>Separate code checks its facts</h3><p>Each claim is recalculated from the raw payments. Sentences with a number or account that can’t be backed up are deleted.</p></div>
            <ul className="audit">
              {c.claims.map((x) => <li key={x.id}><b className="ok">✓ Checked</b> {sentence(x)}</li>)}
              {c.removed_sentences.map((s) => <li key={s}><b className="no">✕ Deleted</b> <del>{readable(s)}</del></li>)}
            </ul>
          </li>
          <li>
            <div><h3>The agent gives its view</h3><p>A person would make the final decision. Here the agent talked itself out of a correct alert.</p></div>
            <div className="end"><blockquote>{readable(c.note.split(/(?<=\.)\s/).at(-1) ?? c.note)}</blockquote><p><Tag o={agentOutcome(c) ?? "person"} text={`${headline(c)}.`} /></p><Link href={`/case/${c.id}/`}>Open the full case</Link></div>
          </li>
        </ol>
      </section>

      <section className="band ink">
        <h2 className="big">What I found</h2>
        <div className="finds">
          <div><p className="figure">{pct(b.recall)}</p><h3>of fraud caught on real card payments</h3><p>This is a second fraud model, trained and tested on real data. It flagged only {pct(b.flag_rate)} of {fraud.rows.toLocaleString("en-US")} later card payments, and {pct(b.precision, 0)} of those flags were fraud.</p></div>
          <div><p className="figure">{pct(u.D_before_checker.rate, 0)} to {pct(u.D_after_checker.rate, 0)}</p><h3>fall in claims the data did not support</h3><p>The checker did its job. It covers numbers and accounts, not opinions.</p></div>
          <div><p className="figure">{d.hurt} broken, {d.helped} fixed</p><h3>when the agent changed the model’s decision</h3><p>True facts did not lead to better judgement, so the agent should not have the last word.</p></div>
        </div>
        <p><Link className="button" href="/results/">See every result</Link></p>
      </section>

      <section className="band">
        <h2 className="big">Why you can believe the numbers</h2>
        <div className="reasons">
          <div><h3>The past predicts the future</h3><p>Models learned from earlier payments and were tested on later ones, as in real life.</p></div>
          <div><h3>The answers were locked away</h3><p>Test labels sat outside the project until the rules, code and predictions were fixed.</p></div>
          <div><h3>Someone tried to break it</h3><p>A separate audit looked for leaks. It found two real ones in the agent test, and both were fixed first.</p></div>
          <div><h3>It was scored twice</h3><p>A second scorer, written without seeing the first, confirmed the results on real payments.</p></div>
        </div>
        <p><Link href="/how/">Read the method and its limits</Link></p>
      </section>
    </>
  );
}
