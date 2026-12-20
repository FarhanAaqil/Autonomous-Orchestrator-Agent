import {expect, test} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {Reply} from './Reply';
import {spreadsheetCell} from './spreadsheet';

test('structured replies preserve table cells and highlight code safely', () => {
  const text = '## Options\n\n|Name|Value|\n|---|---|\n|A\\|B|42|\n\n1. First\n\n```python\nprint("<script>")\n```';
  const html = renderToStaticMarkup(<Reply text={text}/>);
  for (const fragment of ['<h2>', '<th>Name</th>', '<td>A|B</td>', '<ol>', 'Copy table','Copy code','hljs-string','&lt;script&gt;']) expect(html).toContain(fragment);
});
test('untrusted links, images and incomplete Markdown stay inert', () => {
  const html = renderToStaticMarkup(<Reply text={'[X](javascript:alert) ![a](https://example.org) <script>bad</script>\n\n```js\n1'}/>);
  expect(html).not.toMatch(/<script|href=|<img/);
  expect(spreadsheetCell(' =SUM(1)')).toBe("' =SUM(1)");
  expect(spreadsheetCell('-32')).toBe('-32');
});
