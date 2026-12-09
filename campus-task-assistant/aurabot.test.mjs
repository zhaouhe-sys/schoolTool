import test from 'node:test';
import assert from 'node:assert/strict';
import extension,{parseExtraction} from './aurabot/campus-tasks/index.mjs';
test('structured extraction rejects invalid time and unknown shape',()=>{
  assert.throws(()=>parseExtraction('{"actionable":"yes"}'));
  assert.throws(()=>parseExtraction(JSON.stringify({actionable:true,title:'作业',requirements:'提交',due_raw:'周五',due:'2026-11-06',applicable:'yes'})));
  assert.equal(parseExtraction('{"actionable":false}').actionable,false);
});
test('tools are absent from groups and nonowner private sessions',()=>{
  let builder;const hooks={};
  extension.setup({on:(event,fn)=>hooks[event]=fn,tool:fn=>builder=fn,settings:()=>({owner:'123',groups:'456',enabled:true}),defineTool:x=>x});
  assert.deepEqual(builder({chat:{kind:'group'},level:'social'}),[]);
  assert.deepEqual(builder({chat:{kind:'private',userId:'789'},level:'full'}),[]);
  assert.equal(builder({chat:{kind:'private',userId:'123'},level:'full'}).length,2);
  assert.equal(hooks.send([],{chatId:'group:456'}),null);
  assert.equal(hooks.send([],{chatId:'private:123'}),undefined);
});
