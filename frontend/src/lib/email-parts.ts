/** An email as the tool it is pasted into wants it: three fields, not one. */
export interface EmailParts {
  subject: string;
  preview: string;
  body: string;
}

const SUBJECT = "Subject: ";
const PREVIEW = "Preview text: ";

/**
 * Split a plain-text email into subject, preview line and body.
 *
 * The backend labels the first two lines (`render_plain` in
 * app/marketing/email_copy.py) because every sending tool has a field for
 * each - so copying the whole block meant pasting it, then cutting two lines
 * back out of the body and into their own boxes. Returns null for anything
 * not in that shape, which the caller shows whole, as before.
 */
export function splitEmail(content: string): EmailParts | null {
  const lines = content.replace(/\r\n/g, "\n").split("\n");
  if (!lines[0]?.startsWith(SUBJECT) || !lines[1]?.startsWith(PREVIEW)) return null;
  const body = lines.slice(2).join("\n").replace(/^\n+/, "").trimEnd();
  if (!body) return null;
  return {
    subject: lines[0].slice(SUBJECT.length).trim(),
    preview: lines[1].slice(PREVIEW.length).trim(),
    body,
  };
}

export function emailDestination(body: string, expected?: string) {
  const links = body.split("\n").flatMap((line) => {
    const match = /^(.+?) → (https?:\/\/\S+)$/i.exec(line.trim());
    if (!match) return [];
    try {
      const url = new URL(match[2]);
      return url.username || url.password ? [] : [{ label: match[1], url: match[2] }];
    } catch {
      return [];
    }
  });
  return links.find(({ url }) => url === expected) ?? (links.length === 1 ? links[0] : undefined);
}

export function reviewPassages(body: string, quotes: string[]) {
  const passages: { text: string; claimIndex: number | null }[] = [];
  const matches = quotes.flatMap((quote, claimIndex) => {
    if (!quote || quote.includes("\n")) return [];
    const start = body.indexOf(quote);
    return start < 0 ? [] : [{ start, quote, claimIndex }];
  }).sort((a, b) => a.start - b.start || b.quote.length - a.quote.length);
  let end = 0;
  for (const { start, quote, claimIndex } of matches) {
    if (start < end) continue;
    if (start > end) passages.push({ text: body.slice(end, start), claimIndex: null });
    passages.push({ text: quote, claimIndex });
    end = start + quote.length;
  }
  if (end < body.length) passages.push({ text: body.slice(end), claimIndex: null });
  return passages;
}
