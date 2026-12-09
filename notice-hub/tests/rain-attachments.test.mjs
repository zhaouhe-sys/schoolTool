import assert from 'node:assert/strict';
import test from 'node:test';
import { attachmentText } from '../tools/rain-attachments/attachment-reader.mjs';

const sample = { file_name: 'example.pdf', file_url: 'https://cdn.xuetangonline.com/example.pdf' };

function samplePdf() {
  const content = 'BT /F1 10 Tf 10 20 Td (Homework Friday) Tj ET';
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    '<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
    '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 100] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
    `<< /Length ${content.length} >>\nstream\n${content}\nendstream`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
  ];
  let body = '%PDF-1.4\n';
  let xref = '0000000000 65535 f \n';
  for (const [i, object] of objects.entries()) {
    xref += String(body.length).padStart(10, '0') + ' 00000 n \n';
    body += `${i + 1} 0 obj\n${object}\nendobj\n`;
  }
  return Buffer.from(body + 'xref\n0 6\n' + xref +
    `trailer\n<< /Root 1 0 R /Size 6 >>\nstartxref\n${body.length}\n%%EOF\n`);
}

test('reads text from a PDF after an allowed relative redirect', async t => {
  const urls = [];
  const signals = [];
  t.mock.method(globalThis, 'fetch', (url, options) => {
    urls.push(url.href);
    signals.push(options.signal);
    assert.equal(options.credentials, 'omit');
    return urls.length === 1 ? new Response(null, {status: 302, headers: {location: '/file'}}) :
      new Response(samplePdf());
  });
  assert.equal((await attachmentText(sample)).text, 'Homework Friday');
  assert.equal(urls.length, 2);
  assert.equal(signals[0], signals[1]);
});

test('declines an unknown attachment host after the first redirect', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', () => Response.redirect('https://example.org/file', 302));
  assert.equal((await attachmentText(sample)).reason, '未识别的文件地址');
  assert.equal(fetch.mock.callCount(), 1);
});

test('stops a declared oversized download before parsing', async t => {
  let cancelled = false;
  t.mock.method(globalThis, 'fetch', () => new Response(new ReadableStream({cancel() { cancelled = true; }}),
    { headers: { 'Content-Length': 21 * 1024 * 1024 } }));
  assert.equal((await attachmentText(sample)).reason, '文件超过20MB');
  assert.equal(cancelled, true);
});
