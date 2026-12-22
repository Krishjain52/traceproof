import { OUTCOME, type Outcome } from "@/lib/words";

/** Shape as well as colour: a filled dot is right, a cross is wrong, a ring is left to a person. */
export function Shape({ o, x = 10, y = 10 }: { o: Outcome; x?: number; y?: number }) {
  if (o === "right") return <circle className="m-right" cx={x} cy={y} r="7.5" />;
  if (o === "person") return <circle className="m-person" cx={x} cy={y} r="6.5" />;
  return <path className="m-wrong" d={`M${x - 5.5} ${y - 5.5}l11 11M${x + 5.5} ${y - 5.5}l-11 11`} />;
}

export function Tag({ o, text }: { o: Outcome; text?: string }) {
  return (
    <span className="mark">
      <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><Shape o={o} /></svg>
      {text ?? OUTCOME[o]}
    </span>
  );
}

/** One mark per alert, so the difference can be seen before any number is read. */
export function Field({ list, label }: { list: Outcome[]; label: string }) {
  const order: Outcome[] = ["right", "person", "wrong"];
  const sorted = [...list].sort((a, b) => order.indexOf(a) - order.indexOf(b));
  const COLS = 12, STEP = 24;
  return (
    <svg className="field" role="img" aria-label={label} viewBox={`0 0 ${COLS * STEP} ${Math.ceil(sorted.length / COLS) * STEP}`}>
      {sorted.map((o, i) => <Shape key={i} o={o} x={(i % COLS) * STEP + 12} y={Math.floor(i / COLS) * STEP + 12} />)}
    </svg>
  );
}
