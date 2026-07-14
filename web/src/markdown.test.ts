import { expect, test } from 'vitest';
import { renderMarkdown } from './markdown.ts';

test('renders markdown headings to html', () => {
  expect(renderMarkdown('# Title')).toContain('<h1>Title</h1>');
});

test('escapes raw HTML script tags to inert text', () => {
  const html = renderMarkdown('<script>alert(1)</script>');

  expect(html).not.toContain('<script>');
  expect(html).toContain('&lt;script&gt;');
});

test('does not emit a javascript: href', () => {
  const html = renderMarkdown('[click](javascript:alert(1))');

  expect(html).not.toContain('href="javascript:');
});
