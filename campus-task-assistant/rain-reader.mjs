import {attachmentText} from './attachment-reader.mjs';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
const [root, region, classroomId, courseId] = process.argv.slice(2);
const load = file => import(pathToFileURL(resolve(root, 'src', file)).href);
console.log=(...args)=>console.error(...args);
try {
  const {YktClient,isRegion} = await load('client.ts');
  const {loadSession} = await load('session.ts');
  const {listCourses,listActivities,getCourseProgress} = await load('api.ts');
  if (!isRegion(region)) throw Error('region');
  const session = loadSession(region);
  if (!session) { console.error('LOGIN_REQUIRED'); process.exit(2); }
  const client = new YktClient(region, session.sessionid);
  const courses = await listCourses(client);
  if (!classroomId) { process.stdout.write(JSON.stringify(courses.map(({name,classroomId,courseId,term})=>({name,classroomId,courseId,term})))); }
  else {
    const course = courses.find(c=>c.classroomId===classroomId && c.courseId===courseId);
    if (!course) throw Error('course');
    const activities=[];
    for(let page=0;;page++){
      if(page>=100)throw Error('pagination limit');
      const batch=await listActivities(client,classroomId,{page,size:100});
      activities.push(...batch.activities);
      if(batch.complete)break;
    }
    const {leaves}=await getCourseProgress(client,classroomId,courseId);
    const announcements=[];
    for(let offset=0;;offset+=50){
      if(offset>=5000)throw Error('announcement pagination limit');
      const page=await client.data('/v/discussion/v2/announcements/',{query:{cid:classroomId,type:9,limit:50,offset}});
      const batch=page.results??page.data;
      if(!Array.isArray(batch))throw Error('unknown announcement format');
      for(const a of batch){const files=[];for(const f of a.content?.accessory_list||[])files.push(await attachmentText(f));announcements.push({files,id:String(a.id),title:a.topic_name,text:a.content?.text||a.content?.app_text||"",published:a.publish_time||a.create_time,attachment:!!(a.is_contain_file||a.content?.accessory_list?.length||a.content?.upload_images?.length),images:!!a.content?.upload_images?.length});}
      if(batch.length<50)break;
    }
    process.stdout.write(JSON.stringify({course,activities,leaves,announcements}));
  }
} catch {console.error('READ_FAILED');process.exitCode=1;}
