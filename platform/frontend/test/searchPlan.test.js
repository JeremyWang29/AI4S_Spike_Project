import test from 'node:test'
import assert from 'node:assert/strict'
import {searchPlanController,taskScopeLabel} from '../src/searchPlanController.js'
test('supplementary search mentions disease only when a disease block exists',()=>{
 const task={output_partition:'cross_disease_supplement'}
 const ceramic=[{label:'陶瓷刀片',facet_type:'unresolved'},{label:'切削加工',facet_type:'unresolved'}]
 assert.equal(taskScopeLabel(task,ceramic),'补充检索')
 const oncology=[{label:'食管鳞癌',facet_type:'disease'},{label:'铁死亡',facet_type:'mechanism'}]
 assert.equal(taskScopeLabel(task,oncology),'补充检索（不限于目标疾病）')
})
const deferred=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve}}
const response=items=>({items,inputs:{scope_ref:{id:'scope'},concept_ref:{id:'concept'}},blocker:null})
test('a superseded version cannot displace the most recent applicable draft',async()=>{
 const items=[{id:'new',plan_id:'a',applicability:'needs_revalidation'},
   {id:'other',plan_id:'b',applicability:'current'},{id:'old',plan_id:'a',applicability:'current'}]
 const c=searchPlanController({project:()=>({id:'p'}),api:{searchPlans:async()=>response(items)}})
 await c.load()
 assert.equal(c.currentPlan.value.id,'other')
 assert.deepEqual(c.history.value.map(plan=>plan.id),['new','old'])
})
test('plan retry reuses key and reads current applicability after receipt replay',async()=>{
 const keys=[];let fail=true
 const c=searchPlanController({project:()=>({id:'a'}),api:{searchPlans:async()=>response([{id:'saved',applicability:'needs_revalidation'}]),createSearchPlan:async(id,body,key)=>{keys.push(key);if(fail)throw Error('lost response');return {id:'saved',applicability:'current'}}}})
 await c.load();await c.create();fail=false;await c.create()
 assert.equal(keys[0],keys[1]);assert.equal(c.plans.value[0].applicability,'needs_revalidation')
})
test('project switch clears title and late responses cannot replace current project',async()=>{
 const pending=deferred();let project={id:'a'}
 const c=searchPlanController({project:()=>project,api:{searchPlans:id=>id==='a'?pending.promise:Promise.resolve(response([{id:'b-plan'}]))}})
 const first=c.load();c.title.value='previous topic';project={id:'b'};await c.reset();pending.resolve(response([{id:'a-plan'}]));await first
 assert.equal(c.title.value,'');assert.equal(c.plans.value[0].id,'b-plan')
})
test('unmount fences a late read',async()=>{
 const pending=deferred();const c=searchPlanController({project:()=>({id:'a'}),api:{searchPlans:()=>pending.promise}})
 const work=c.load();c.dispose();pending.resolve(response([{id:'late'}]));await work;assert.deepEqual(c.plans.value,[])
})
