// A small markdown renderer for the decision register's entries: front matter, headings,
// paragraphs, nested lists, tables, fenced code, block quotes, and inline code, links, bold and
// italics. Everything is escaped first: raw HTML in an entry shows as text, and only http(s),
// mailto and in-page links survive.

export interface Rendered {
  /** The YAML front matter between the leading `---` lines, as text ("" when there is none). */
  frontMatter: string;
  html: string;
}

/** Where a link in the document goes; return null to drop the link and keep its text. */
export type LinkRewriter = (href: string) => string | null;

const ESCAPES: Record<string, string> = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };

export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (c) => ESCAPES[c]);
}

/** Grey lines where text is on its way. */
export const skeleton = (lines: number): string => `<div class="skeleton" aria-hidden="true">${"<span></span>".repeat(lines)}</div>`;

function unescapeHtml(text: string): string {
  return text.replace(/&(amp|lt|gt|quot|#39);/g, (_, name: string) =>
    ({ amp: "&", lt: "<", gt: ">", quot: '"', "#39": "'" })[name]!,
  );
}

function safeHref(href: string): boolean {
  return /^(https?:|mailto:|#)/i.test(href);
}

function inline(text: string, link: LinkRewriter): string {
  // code spans first, so nothing inside them is formatted
  return text
    .split(/(`+[^`]+?`+)/)
    .map((part, i) => {
      if (i % 2 === 1) return `<code>${escapeHtml(part.replace(/^`+|`+$/g, ""))}</code>`;
      let out = escapeHtml(part);
      // finished anchors wait behind placeholders, so emphasis never reaches into an href
      const anchors: string[] = [];
      const anchor = (label: string, raw: string) => {
        const href = link(unescapeHtml(raw));
        if (href === null || !safeHref(href)) return label;
        const external = /^https?:/i.test(href) ? ' target="_blank" rel="noopener noreferrer"' : "";
        anchors.push(`<a href="${escapeHtml(href)}"${external}>`);
        return `\u0000${anchors.length - 1}\u0000${label}</a>`;
      };
      out = out.replace(/\[([^\]]+)\]\(([^)\s]+)(?:\s+&quot;[^&]*&quot;)?\)/g, (_, label, href) => anchor(label, href));
      out = out.replace(/&lt;((?:https?:\/\/|mailto:)[^\s&]+)&gt;/g, (_, href) => anchor(href, href));
      out = out.replace(/\*\*([^*]+?)\*\*/g, "<strong>$1</strong>");
      out = out.replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?![\w*])/g, "$1<em>$2</em>");
      out = out.replace(/(^|[^\w])_([^_\s][^_]*?)_(?!\w)/g, "$1<em>$2</em>");
      return out.replace(/\u0000(\d+)\u0000/g, (_, n: string) => anchors[Number(n)]);
    })
    .join("");
}

function cells(row: string): string[] {
  return row
    .trim()
    .replace(/^\|/, "")
    .replace(/\|$/, "")
    .split(/(?<!\\)\|/)
    .map((cell) => cell.trim().replace(/\\\|/g, "|"));
}

const LIST_ITEM = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;
const TABLE_RULE = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;

function list(lines: string[], link: LinkRewriter): string {
  // items by indent: a deeper item opens a nested list under the item before it
  type Item = { indent: number; ordered: boolean; text: string };
  const items: Item[] = [];
  for (const line of lines) {
    const m = LIST_ITEM.exec(line);
    if (m) items.push({ indent: m[1].length, ordered: /\d/.test(m[2]), text: m[3] });
    else if (items.length) items[items.length - 1].text += ` ${line.trim()}`; // a wrapped line
  }
  let html = "";
  const open: Item[] = [];
  for (const item of items) {
    while (open.length && item.indent < open[open.length - 1].indent) {
      html += `</li></${open.pop()!.ordered ? "ol" : "ul"}>`;
    }
    const top = open[open.length - 1];
    if (!top || item.indent > top.indent) {
      html += item.ordered ? "<ol>" : "<ul>";
      open.push(item);
    } else {
      html += "</li>";
    }
    html += `<li>${inline(item.text, link)}`;
  }
  while (open.length) html += `</li></${open.pop()!.ordered ? "ol" : "ul"}>`;
  return html;
}

function blocks(lines: string[], link: LinkRewriter): string {
  const out: string[] = [];
  let paragraph: string[] = [];
  const flush = () => {
    if (paragraph.length) out.push(`<p>${inline(paragraph.join(" "), link)}</p>`);
    paragraph = [];
  };
  for (let i = 0; i < lines.length; ) {
    const line = lines[i];
    if (!line.trim()) {
      flush();
      i++;
    } else if (/^\s*```/.test(line)) {
      flush();
      const body: string[] = [];
      for (i++; i < lines.length && !/^\s*```/.test(lines[i]); i++) body.push(lines[i]);
      i++;
      out.push(`<pre><code>${escapeHtml(body.join("\n"))}</code></pre>`);
    } else if (/^#{1,6}\s/.test(line)) {
      flush();
      const level = line.indexOf(" ");
      out.push(`<h${level}>${inline(line.slice(level).trim(), link)}</h${level}>`);
      i++;
    } else if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) {
      flush();
      out.push("<hr>");
      i++;
    } else if (line.trim().startsWith("|") && i + 1 < lines.length && TABLE_RULE.test(lines[i + 1])) {
      flush();
      const head = cells(line);
      const rows: string[][] = [];
      for (i += 2; i < lines.length && lines[i].trim().startsWith("|"); i++) rows.push(cells(lines[i]));
      const th = head.map((c) => `<th>${inline(c, link)}</th>`).join("");
      const tr = rows.map((r) => `<tr>${r.map((c) => `<td>${inline(c, link)}</td>`).join("")}</tr>`);
      out.push(`<table><thead><tr>${th}</tr></thead><tbody>${tr.join("")}</tbody></table>`);
    } else if (LIST_ITEM.test(line)) {
      flush();
      const body: string[] = [];
      for (; i < lines.length && (LIST_ITEM.test(lines[i]) || /^\s{2,}\S/.test(lines[i])); i++) body.push(lines[i]);
      out.push(list(body, link));
    } else if (/^\s*>/.test(line)) {
      flush();
      const body: string[] = [];
      for (; i < lines.length && /^\s*>/.test(lines[i]); i++) body.push(lines[i].replace(/^\s*>\s?/, ""));
      out.push(`<blockquote>${blocks(body, link)}</blockquote>`);
    } else {
      paragraph.push(line.trim());
      i++;
    }
  }
  flush();
  return out.join("\n");
}

export function renderMarkdown(source: string, link: LinkRewriter = (href) => href): Rendered {
  const text = source.replace(/\r\n?/g, "\n");
  const front = /^---\n([\s\S]*?)\n---\n/.exec(text);
  const body = front ? text.slice(front[0].length) : text;
  return { frontMatter: front ? front[1] : "", html: blocks(body.split("\n"), link) };
}
