import MarkdownIt from 'markdown-it';

// `html: false` is markdown-it's default: raw HTML/`<script>` in the source is escaped to inert
// text, and the default validateLink rejects `javascript:`/`data:` hrefs. The output is therefore
// safe to inject with dangerouslySetInnerHTML — the server only ever returns raw file content.
const md = new MarkdownIt();

export function renderMarkdown(source: string): string {
  return md.render(source);
}
