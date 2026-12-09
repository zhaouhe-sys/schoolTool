import { fileURLToPath } from 'node:url';
import WordExtractor from 'word-extractor';

const maxBytes = 20 * 1024 * 1024;
const textLimit = 6000;
const redirects = new Set([301, 302, 303, 307, 308]);

class AttachmentError extends Error {}

async function download(fileUrl) {
  let url = URL.parse(fileUrl);
  const signal = AbortSignal.timeout(20000);
  for (let hop = 0; hop <= 3; hop++) {
    if (!url || url.protocol !== 'https:' || url.port || url.username || url.password ||
        !url.hostname.endsWith('.xuetangonline.com')) {
      throw new AttachmentError('未识别的文件地址');
    }
    const response = await fetch(url, {redirect: 'manual', credentials: 'omit', signal});
    if (redirects.has(response.status)) {
      const location = response.headers.get('location');
      await response.body?.cancel();
      if (!location) throw new AttachmentError('文件重定向缺少地址');
      url = URL.parse(location, url);
      continue;
    }
    if (!response.ok || Number(response.headers.get('content-length')) > maxBytes) {
      await response.body?.cancel();
      throw new AttachmentError(response.ok ? '文件超过20MB' : '文件下载失败');
    }
    const chunks = [];
    let size = 0;
    for await (const chunk of response.body) {
      size += chunk.length;
      if (size > maxBytes) throw new AttachmentError('文件超过20MB');
      chunks.push(chunk);
    }
    return Buffer.concat(chunks, size);
  }
  throw new AttachmentError('文件重定向次数过多');
}

async function pdfText(bytes) {
  const { getDocument } = await import('pdfjs-dist/legacy/build/pdf.mjs');
  const packageUrl = import.meta.resolve('pdfjs-dist/package.json');
  const task = getDocument({
    data: Uint8Array.from(bytes),
    cMapUrl: fileURLToPath(new URL('cmaps', packageUrl)) + '/',
    cMapPacked: true,
    useWorkerFetch: false,
    verbosity: 0,
  });
  try {
    const doc = await task.promise;
    let text = '';
    for (let n = 1; n <= Math.min(doc.numPages, 40) && text.length < textLimit; n++) {
      const page = await doc.getPage(n);
      const { items } = await page.getTextContent();
      for (const item of items) {
        if (typeof item.str === 'string') text += item.str + (item.hasEOL ? '\n' : ' ');
        if (text.length >= textLimit) break;
      }
      text += '\n';
      page.cleanup();
    }
    if (!text.trim() && doc.numPages > 40) throw new AttachmentError('前40页未找到文本层');
    return text.trim().slice(0, textLimit);
  } finally {
    await task.destroy();
  }
}

export async function attachmentText(file) {
  const name = String(file?.file_name || '附件');
  const ext = name.split('.').pop().toLowerCase();
  try {
    if (!['doc', 'pdf'].includes(ext)) throw new AttachmentError('暂不支持该格式');
    const bytes = await download(file.file_url);
    const text = ext === 'pdf' ? await pdfText(bytes) :
      (await new WordExtractor().extract(bytes)).getBody().trim().slice(0, textLimit);
    if (!text) throw new AttachmentError('未找到文本层');
    return { name, text, reason: '' };
  } catch (error) {
    const reason = error instanceof AttachmentError ? error.message :
      error.name === 'TimeoutError' ? '文件下载超时' : '下载或解析失败';
    return { name, text: '', reason };
  }
}
