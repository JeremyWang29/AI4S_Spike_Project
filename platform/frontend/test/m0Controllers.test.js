import test from 'node:test'
import assert from 'node:assert/strict'
import {scopeController,feedbackController,actionController} from '../src/m0Controllers.js'
const result=revision=>({project_id:'a',project_revision:revision,scope:{status:'draft',details:{answers:{object:'server'},candidates:[],conflicts:[]}}})
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});return {promise,resolve,reject}}
test('failed production scope save retains edit and reuses receipt key',async()=>{
 const keys=[],events=[];let fail=true
 const c=scopeController({api:{scope:async()=>result(1),scopeCommand:async(id,body,key)=>{keys.push(key);if(fail)throw Error('network');return {...result(2),scope:{details:body.details}}}},project:()=>({id:'a'}),emit:(...args)=>events.push(args)})
 await c.load();c.details.value.answers.object='local';c.changed();await c.command('save')
 assert.equal(c.busy.value,false);assert.equal(c.saved.value,false);assert.equal(c.details.value.answers.object,'local');assert.equal(events.length,1)
 fail=false;await c.command('save');assert.equal(keys[0],keys[1]);assert.equal(c.saved.value,true)
})
test('preparing a plan saves edited answers before confirming the new scope',async()=>{
 const actions=[]
 const confirmation={core_object:'食管鳞癌',main_question:'铁死亡与放疗抵抗'}
 const api={
   scope:async()=>result(1),
   scopeCommand:async(id,body)=>{
     actions.push([body.action,body.expected_revision])
     const next=result(body.expected_revision+1)
     if(body.action==='save')next.scope.details=body.details
     else next.draft_confirmation={...confirmation,applicability:'current'}
     return next
   }
 }
 const c=scopeController({api,project:()=>({id:'a'}),emit:()=>{}})
 await c.load()
 c.details.value.answers.object=confirmation.core_object
 c.changed()
 assert.equal(await c.preparePlan(confirmation),true)
 assert.deepEqual(actions,[['save',1],['confirm_draft',2]])
 assert.equal(await c.preparePlan(confirmation),true)
 assert.equal(actions.length,2)
})
test('a failed save or confirmation prevents plan generation',async()=>{
 for(const failure of ['save','confirm_draft']){
   const actions=[]
   const api={
     scope:async()=>result(1),
     scopeCommand:async(id,body)=>{
       actions.push(body.action)
       if(body.action===failure)throw Error('network')
       return result(2)
     }
   }
   const c=scopeController({api,project:()=>({id:'a'}),emit:()=>{}})
   await c.load()
   c.changed()
   assert.equal(await c.preparePlan({core_object:'食管鳞癌',main_question:'铁死亡与放疗抵抗'}),false)
   assert.deepEqual(actions,failure==='save'?['save']:['save','confirm_draft'])
   assert.equal(c.error.value.message,'network')
 }
})
test('scope draft survives disposal and detects server revision changes',async()=>{
 const drafts={},api={scope:async()=>result(1)},project=()=>({id:'a'})
 const c=scopeController({api,project,drafts,emit:()=>{}});await c.load();c.details.value.answers.object='unsaved';c.changed();c.dispose()
 const d=scopeController({api:{scope:async()=>result(2)},project,drafts,emit:()=>{}});await d.load(true)
 assert.equal(d.details.value.answers.object,'unsaved');assert.equal(d.error.value.code,'REVISION_CONFLICT');assert.equal(d.saved.value,false)
})
test('late scope completion after leaving cannot emit or discard draft',async()=>{
 const pending=deferred(),events=[],drafts={}
 const c=scopeController({api:{scope:async()=>result(1),scopeCommand:()=>pending.promise},project:()=>({id:'a'}),drafts,emit:(...args)=>events.push(args)})
 await c.load();c.details.value.answers.object='edit';c.changed();const work=c.command('save');c.dispose();pending.resolve(result(2));await work
 assert.equal(events.length,1);assert.equal(drafts.a.details.answers.object,'edit')
})
test('known same-project revision updates next scope command',async()=>{
 let body
 const c=scopeController({api:{scope:async()=>result(1),scopeCommand:async(id,input)=>{body=input;return result(3)}},project:()=>({id:'a'}),emit:()=>{}})
 await c.load();c.syncRevision(2);await c.command('save');assert.equal(body.expected_revision,2)
})
test('suggestions require a saved scope and permission changes do not generate automatically',async()=>{
 let calls=0
 const api={scope:async()=>result(1),suggestions:async()=>{calls++;return {status:'ready',result:{terms:[]},id:'receipt'}},
  externalProcessing:async()=>({...result(2),external_processing_allowed:true,providers:{ai:'AVAILABLE',knowledge_graph:'NO_COVERAGE'}})}
 const c=scopeController({api,project:()=>({id:'a'}),emit:()=>{}})
 await c.load();assert.equal(calls,0)
 c.details.value.answers.object='edited';c.changed();await c.recommend()
 assert.equal(calls,0);assert.equal(c.error.value.code,'UNSAVED_SCOPE')
 await c.setExternal(true);assert.equal(calls,0)
})
test('a suggested answer can be selected and removed without deleting typed text',async()=>{
 const initial=result(1)
 initial.scope.details.research_fields={object:{status:'answered',text:'食管鳞癌',selected:[]}}
 const c=scopeController({api:{scope:async()=>initial},project:()=>({id:'a'}),emit:()=>{}})
 await c.load()
 const option={id:'a1',text:'患者'}
 c.selectOption('object',option,true)
 const field=c.details.value.research_fields.object
 assert.equal(field.text,'食管鳞癌；患者')
 c.selectOption('object',option,false)
 assert.equal(field.text,'食管鳞癌')
 field.text=''
 c.selectOption('object',option,true)
 c.selectOption('object',option,false)
 assert.equal(field.status,'unanswered')
 assert.deepEqual(field.selected,[])
})
test('ready suggestions enter the saved scope draft for individual review',async()=>{
 const term={id:'graph-term-1',term:'ferroptosis',source:'graph',parent_keyword:'铁死亡',decision:'pending'}
 const api={scope:async()=>result(1),suggestions:async()=>({id:'receipt-1',status:'ready',result:{terms:[term]}})}
 const c=scopeController({api,project:()=>({id:'a'}),emit:()=>{}})
 await c.load();await c.recommend()
 assert.equal(c.details.value.suggestion_receipt,'receipt-1')
 assert.deepEqual(c.details.value.candidates,[term])
 assert.equal(c.dirty.value,true)
})
test('new relation disagreement flags a previously saved candidate too',async()=>{
 const old={id:'old',term:'ferroptosis',parent_keyword:'铁死亡',relation:'related',source:'model',decision:'accepted'}
 const newer={id:'new',term:'ferroptosis',parent_keyword:'铁死亡',relation:'synonym',source:'model',decision:'pending'}
 const api={scope:async()=>({...result(1),scope:{status:'draft',details:{answers:{},candidates:[old],conflicts:[]}}}),
  suggestions:async()=>({id:'receipt-2',status:'ready',result:{terms:[newer]}})}
 const c=scopeController({api,project:()=>({id:'a'}),emit:()=>{}})
 await c.load();await c.recommend()
 assert.equal(c.details.value.candidates[0].conflict,true)
 assert.equal(c.details.value.candidates[1].conflict,true)
})
test('feedback mutation refreshes the authoritative scope before notifying parent',async()=>{
 const events=[],calls=[],api={
  feedback:async()=>({project_id:'a',project_revision:calls.includes('write')?2:1,items:[]}),
  feedbackCommand:async()=>{calls.push('write');return {project_id:'a',project_revision:2,added:1}},
  scope:async()=>{calls.push('scope');return result(2)},
 }
 const c=feedbackController({api,project:()=>({id:'a'}),emit:(...args)=>events.push(args)})
 await c.load();await c.command({action:'import'})
 assert.deepEqual(calls,['write','scope'])
 assert.equal(events[0][0],'saved')
 assert.equal(events[0][1].scope.status,'draft')
 assert.equal(c.data.value.project_revision,2)
})
test('account disposal fences late membership and revision callbacks',async()=>{
 const pending=deferred(),events=[];let applied=false
 const c=actionController({projectId:()=> 'a',emit:(...args)=>events.push(args)})
 const work=c.run('member',{},()=>pending.promise,()=>{applied=true});c.dispose();pending.resolve({project_revision:2});await work
 assert.deepEqual(events,[]);assert.equal(applied,false)
})
test('account uncertain retry retains key even after an unrelated read',async()=>{
 const keys=[],events=[],c=actionController({projectId:()=> 'a',emit:(...args)=>events.push(args)})
 await c.run('member',{revision:1},async key=>{keys.push(key);throw Error('lost response')})
 await c.run('inspect',{},async()=>({}))
 await c.run('member',{revision:1},async key=>{keys.push(key);return {project_revision:2}})
 assert.equal(keys[0],keys[1]);assert.deepEqual(events,[['updated',{project_id:'a',project_revision:2}]])
})
