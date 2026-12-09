import WordExtractor from 'word-extractor';
import pdf from 'pdf-parse/lib/pdf-parse.js';

export async function attachmentText(file){
  const name=String(file.file_name||'附件');
  const result={name,text:'',reason:''};
  try {
    const url=new URL(file.file_url);
    if(url.protocol!=='https:' || !url.hostname.endsWith('.xuetangonline.com')) throw Error('未识别的文件地址');
    const ext=name.split('.').pop().toLowerCase();
    if(!['doc','pdf'].includes(ext)) throw Error('暂不支持该格式');
    let response=await fetch(url,{redirect:'manual',signal:AbortSignal.timeout(20000)});
    for(let redirects=0;redirects<3 && response.status>=300 && response.status<400;redirects++){
      const next=new URL(response.headers.get('location'),response.url);
      if(next.protocol!=='https:' || !next.hostname.endsWith('.xuetangonline.com')) throw Error('未识别的文件地址');
      response=await fetch(next,{redirect:'manual',signal:AbortSignal.timeout(20000)});
    }
    if(!response.ok) throw Error('文件下载失败');
    const chunks=[];
    let size=0;
    for await(const chunk of response.body){
      size+=chunk.length;
      if(size>20*1024*1024)throw Error('文件超过20MB');
      chunks.push(chunk);
    }
    const buffer=Buffer.concat(chunks);
    result.text=(ext==='doc'?(await new WordExtractor().extract(buffer)).getBody():(await pdf(buffer)).text).trim();
    if(!result.text)throw Error('未找到文本层');
  } catch(e){result.reason=['文件超过20MB','未找到文本层','暂不支持该格式','未识别的文件地址'].includes(e.message)?e.message:'下载或解析失败';}
  return result;
}
