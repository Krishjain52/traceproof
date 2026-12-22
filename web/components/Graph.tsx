import type { Edge } from "@/lib/data";
import { fmt } from "@/lib/words";

const NODE_W = 176, NODE_H = 34, ROW = 58;
export const edgeKey = (e: Edge) => `${e.from}>${e.to}`;

/** Columns by distance from the alerted account: payers to the left, payees to the right. */
function layout(account: string, edges: Edge[], gap: number) {
  const level = new Map<string, number>([[account, 0]]);
  for (let pass = 0; pass < 5; pass++)
    for (const e of edges) {
      const a = level.get(e.from), b = level.get(e.to);
      if (a !== undefined && b === undefined) level.set(e.to, a + 1);
      if (b !== undefined && a === undefined) level.set(e.from, b - 1);
    }
  for (const e of edges) for (const n of [e.from, e.to]) if (!level.has(n)) level.set(n, 1);
  const columns = [...new Set(level.values())].sort((a, b) => a - b);
  const members = columns.map((c) => [...level].filter(([, l]) => l === c).map(([n]) => n).sort());
  const width = columns.length * NODE_W + (columns.length - 1) * gap + 8;
  const height = Math.max(2, ...members.map((m) => m.length)) * ROW + 16;
  const at = new Map<string, { x: number; y: number }>();
  members.forEach((names, i) => names.forEach((n, j) =>
    at.set(n, { x: 4 + NODE_W / 2 + i * (NODE_W + gap), y: height / 2 + (j - (names.length - 1) / 2) * ROW })));
  return { at, width, height };
}

const label = (e: Edge) =>
  e.count === 1 ? `${fmt(Math.round(e.transactions[0].amount))} ${e.transactions[0].currency}` : `${e.count} payments`;

export default function Graph({ account, edges, lit = [], gap = 190 }: { account: string; edges: Edge[]; lit?: string[]; gap?: number }) {
  const { at, width, height } = layout(account, edges, gap);
  const on = new Set(lit), nodes = new Set(lit.flatMap((k) => k.split(">")));
  const crowded = edges.length > 8, few = lit.length <= 3; // labels overlap when many lines meet
  return (
    <svg className="flow" viewBox={`0 0 ${width} ${height}`} style={{ minWidth: Math.min(width, 620), maxWidth: width * 1.25 }} role="img"
      aria-label={`Money flow: accounts that paid ${account} on the left, accounts it paid on the right.`}>
      <defs>
        {["idle", "on"].map((n) => (
          <marker key={n} id={`a-${n}`} viewBox="0 0 8 8" refX="7" refY="4" markerWidth="9" markerHeight="9" markerUnits="userSpaceOnUse" orient="auto">
            <path d="M0 0 8 4 0 8z" className={`tip ${n}`} />
          </marker>
        ))}
      </defs>
      {edges.map((e) => {
        const a = at.get(e.from)!, b = at.get(e.to)!, dir = b.x >= a.x ? 1 : -1, k = edgeKey(e), hot = on.has(k);
        const x1 = a.x + (dir * NODE_W) / 2, x2 = b.x - (dir * NODE_W) / 2, y1 = a.y + (dir < 0 ? 8 : 0), y2 = b.y + (dir < 0 ? 8 : 0);
        const mid = (x1 + x2) / 2, faded = on.size > 0 && !hot;
        return (
          <g key={k} className={`edge ${hot ? "on" : ""} ${faded ? "off" : ""}`}>
            <path markerEnd={`url(#a-${hot ? "on" : "idle"})`} d={`M${x1} ${y1} C${mid} ${y1} ${mid} ${y2} ${x2} ${y2}`} />
            {(!crowded || (hot && few)) && dir > 0 && <text x={mid} y={(y1 + y2) / 2 - 7} textAnchor="middle">{label(e)}</text>}
          </g>
        );
      })}
      {[...at].map(([n, p]) => (
        <g key={n} className={`node ${n === account ? "main" : ""} ${on.size > 0 && !nodes.has(n) && n !== account ? "off" : ""}`}>
          <rect x={p.x - NODE_W / 2} y={p.y - NODE_H / 2} width={NODE_W} height={NODE_H} rx="6" />
          <text x={p.x} y={p.y + 4.5} textAnchor="middle">{n}</text>
        </g>
      ))}
    </svg>
  );
}
