// Owner: A. Lightweight rendering of the ASCII math the model and course text use
// (sqrt(d_k), QK^T, d_k). Display only: the text itself is never changed, no dependency.
import { Fragment, type ReactNode } from "react";

// sqrt(...) | X^T / x^2 | single-letter base with a short subscript (d_k, q_i). Snake_case identifiers
// such as scaling_for_efficiency are left alone: the subscript rule needs a one-letter base word.
const TOKEN = /sqrt\(([^()]{1,24})\)|\b([A-Za-z]{1,3})\^(\{[^}]{1,8}\}|[A-Za-z0-9]{1,3})\b|\b([A-Za-z])_(\{[^}]{1,8}\}|[A-Za-z0-9]{1,3})\b/g;

const strip = (s: string) => s.replace(/^\{|\}$/g, "");

function renderInline(text: string, keyBase: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let i = 0;
  for (const m of text.matchAll(TOKEN)) {
    const at = m.index ?? 0;
    if (at > last) out.push(text.slice(last, at));
    const k = `${keyBase}-${i++}`;
    if (m[1] !== undefined) {
      out.push(<span key={k} className="whitespace-nowrap">√<span className="border-t border-current pt-px">{renderInline(m[1], k)}</span></span>);
    } else if (m[2] !== undefined) {
      out.push(<Fragment key={k}>{m[2]}<sup>{strip(m[3])}</sup></Fragment>);
    } else {
      out.push(<Fragment key={k}>{m[4]}<sub>{strip(m[5])}</sub></Fragment>);
    }
    last = at + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function MathText({ text }: { text: string }) {
  return <>{renderInline(text, "m")}</>;
}

/** Split a long explanation into paragraphs at labelled sentences ("Correct view: ...") and blank lines. */
export function paragraphs(text: string): { label: string | null; body: string }[] {
  const parts = text
    .split(/\n\s*\n|(?<=[.!?])\s+(?=[A-Z][A-Za-z' -]{2,40}:\s)/)
    .map((p) => p.trim())
    .filter(Boolean);
  return parts.map((p) => {
    const m = /^([A-Z][A-Za-z' -]{2,40}):\s+([\s\S]*)$/.exec(p);
    return m ? { label: m[1], body: m[2] } : { label: null, body: p };
  });
}
