import {createRequire} from 'node:module';
import {resolve,join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {createHash} from 'node:crypto';
const [root,...selected]=process.argv.slice(2);
const req=createRequire(join(resolve(root),'package.json'));
const {Client}=req('@modelcontextprotocol/sdk/client/index.js');
const {StdioClientTransport}=req('@modelcontextprotocol/sdk/client/stdio.js');
const mcp=new Client({name:'notice-hub',version:'1'});
const region='changjiang';
// Stdout is reserved for protocol JSON; PDF.js may log diagnostic lines otherwise.
const emit = value => process.stdout.write(JSON.stringify(value) + '\n');
console.log = () => {};
console.warn = () => {};
async function readNoticeFiles(content) {
  const files = Array.isArray(content?.accessory_list) ? content.accessory_list : [];
  const parser = files.length ? await import('./rain-attachments/attachment-reader.mjs').catch(() => null) : null;
  const results = [];
  for (const [index, file] of files.entries()) {
    const name = String(file?.file_name || '附件');
    if (!parser || index >= 6) {
      results.push({name, reason:parser ? '超出每条公告的解析数量上限' : '附件读取组件未安装'});
      continue;
    }
    const result = await parser.attachmentText(file);
    results.push({name, text:result.text.slice(0, 6000), reason:result.reason});
  }
  if (content?.upload_images?.length) results.push({name:'公告图片',reason:'未启用图片文字识别'});
  return results;
}
async function call(name,args={}){
  const r=await mcp.callTool({name,arguments:{region,...args}});
  if(r.isError){
    const hint=r.content[0]?.text||'';
    if(/^建议: (?:login$|先调用 ykt_login)/m.test(hint))throw Error('AUTH_EXPIRED');
    throw Error('读取失败 '+name);
  }
  return JSON.parse(r.content[0].text);
}
const load=name=>import(pathToFileURL(join(resolve(root),'src',name+'.ts')).href);
try{
  if(selected[0]==='--login'){
    const {requestQr,waitForLogin}=await load('login');
    const {saveSession}=await load('session');
    const ticket=await requestQr(region);
    emit({qr:await req('qrcode').toDataURL(ticket.qrContent)});
    const result=await waitForLogin(ticket);
    if(!result)throw Error('扫码超时，请重新登录');
    saveSession(region,result.sessionid);
    emit({loggedIn:true});
    process.exit(0);
  }
  const {YktClient}=await load('client'),{loadSession}=await load('session');
  const session=loadSession(region);
  if(!session) throw Error('AUTH_EXPIRED');
  const api=new YktClient(region,session.sessionid);
  const profile=await api.verify();
  if(selected[0]==='--status'){emit({loggedIn:true});process.exit(0)}
  await mcp.connect(new StdioClientTransport({command:process.execPath,args:[join(resolve(root),'dist/index.js')],stderr:'ignore',env:process.env}));
  const courses=(await call('ykt_courses')).terms.flatMap(t=>t.courses);
  const uid=profile.user_id??profile.id??profile.userId;
  if(!uid)throw Error('账号标识不可用');
  const account=createHash('sha256').update('noticehub/changjiang/'+uid).digest('hex').slice(0,20);
  if(!selected.length)emit({account,courses:courses.map(({name,classroomId,courseId,term})=>({name,classroomId,courseId,term}))});
  else{
    const coursesWanted=selected.map(id=>{const c=courses.find(c=>String(c.classroomId)===String(id));if(!c)throw Error('课程范围不可用');return c});
    for(const c of coursesWanted){
      const classroomId=c.classroomId, records=[];
      const noticeIds = new Map();
      const base = 'https://changjiang.yuketang.cn';
      const courseLink = `${base}/v2/web/studentLog/${classroomId}?university_id=${c.universityId||0}&platform_id=3&classroom_id=${classroomId}`;
      for(let page=0;page<100;page++){
        const batch=await call('ykt_activities',{classroomId,page,size:100});
        for(const a of batch.activities.filter(a=>[5,19].includes(a.type)))records.push({kind:'activity',id:a.id,title:a.title,ts:a.createTime,state:a.finished?'平台已完成':'平台未完成'});
        for (const activity of batch.activities.filter(a => a.type === 9 && a.coursewareId)) {
          noticeIds.set(String(activity.coursewareId), activity);
        }
        if(batch.complete)break;if(page===99)throw Error('活动未读完');
      }
      const progress=await call('ykt_course_progress',{classroomId,courseId:c.courseId});
      for (const leaf of progress.leaves.filter(item => [5,6,19].includes(item.leafType))) {
        const record = {kind:'leaf',id:leaf.leafId,title:leaf.name,due:leaf.scoreDeadline,state:leaf.status,url:courseLink};
        // RainClassSDK and UniversityTodos identify this read-only endpoint by the chapter leaf ID.
        if (!record.due && /^\d+$/.test(leaf.leafId) && /^\d+$/.test(classroomId)) {
          const response = await fetch(`${base}/mooc-api/v1/lms/learn/leaf_info/${classroomId}/${leaf.leafId}/`, {
            headers:{Cookie:'sessionid='+session.sessionid,xtbz:'ykt','classroom-id':classroomId},
            redirect:'error',signal:AbortSignal.timeout(8000)
          }).catch(() => null);
          if (response?.status === 401) throw Error('AUTH_EXPIRED');
          if (response?.ok) {
            const payload = await response.json().catch(() => null);
            const detail = payload?.data;
            if (detail && typeof detail === 'object') {
              record.due = detail.score_deadline || record.due;
              record.ts = detail.publish_time ?? null;
              record.updated = detail.update_time ?? null;
            }
          }
        }
        records.push(record);
      }
      for(let offset=0;offset<5000;offset+=50){
        const data=await api.data('/v/discussion/v2/announcements/',{query:{cid:classroomId,type:9,limit:50,offset}});
        const entries=data.results??data.data;if(!Array.isArray(entries))throw Error('公告格式变化');
        for (const a of entries) {
          const url = noticeIds.has(String(a.id))
            ? `${base}/v2/web/noticeView/${classroomId}/${a.id}?identity=0&type=9`
            : courseLink;
          records.push({kind:'notice',id:a.id,title:a.topic_name,body:a.content?.text||a.content?.app_text||'',ts:a.publish_time||a.create_time,updated:a.update_time||a.updated_at||null,url,files:(a.content?.accessory_list||[]).map(f=>f.file_name),attachments:await readNoticeFiles(a.content)});
        }
        if(!data.next)break;if(offset===4950)throw Error('公告未读完');
      }
      emit({account,classroomId,name:c.name,courseId:c.courseId,records});
    }
  }
} catch (error) {
  const auth = error.message === 'AUTH_EXPIRED' || error.status === 401 || [50000,401002,10005].includes(Number(error.code));
  const message = auth ? '登录已失效，请在设置页重新扫码' : '雨课堂读取失败，请检查网络后重试';
  console.error(JSON.stringify({error:message,category:auth?'auth':'read'}));
  process.exitCode = 1;
} finally { await mcp.close(); }
