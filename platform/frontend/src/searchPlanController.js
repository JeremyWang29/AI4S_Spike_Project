import {computed,ref} from 'vue'

export function taskScopeLabel(task, blocks){
  const hasDisease = blocks.some(block=>block.facet_type==='disease')
  if(task.output_partition==='target_disease_main')return hasDisease?'以目标疾病为主':'主要检索'
  return hasDisease?'补充检索（不限于目标疾病）':'补充检索'
}

export function searchPlanController({api,project}){
const plans=ref([]),inputs=ref(null),error=ref(null),busy=ref(false),title=ref('')
let generation=0,attempt=null
const currentPlan=computed(()=>{
  const heads=new Map()
  for(const plan of plans.value){
    const key=plan.plan_id||plan.id
    if(!heads.has(key))heads.set(key,plan)
  }
  return [...heads.values()].find(p=>p.applicability==='current')||plans.value[0]
})
const history=computed(()=>plans.value.filter(p=>p.id!==currentPlan.value?.id))
async function load(){
  const current=++generation
  busy.value=true;error.value=null;inputs.value=null
  try{const result=await api.searchPlans(project().id);if(current!==generation)return;plans.value=result.items;inputs.value=result.inputs;error.value=result.blocker}
  catch(err){if(current===generation)error.value=err}
  finally{if(current===generation)busy.value=false}
}
async function create(){
  if(busy.value||!inputs.value)return

  const body={...inputs.value,mode:'editable',...(currentPlan.value?{base_id:currentPlan.value.id}:{}),...(!inputs.value.confirmation_id&&title.value.trim()?{research_title:title.value}:{})}
  return submit(project().id,body,api.createSearchPlan)
}
async function revise(body){
  if(!currentPlan.value||busy.value)return
  return submit(currentPlan.value.id,body,api.reviseSearchPlan)
}
async function submit(id,body,send){
  const current=generation
  const signature=JSON.stringify([id,body])
  if(!attempt||attempt.signature!==signature)attempt={signature,key:crypto.randomUUID()}
  busy.value=true;error.value=null
  try{
    const plan=await send(id,body,attempt.key)
    if(current!==generation)return
    attempt=null
    await load()
    if(currentPlan.value?.id===plan.id&&currentPlan.value.applicability==='current')return currentPlan.value
  }
  catch(err){if(current===generation)error.value=err}
  finally{if(current===generation)busy.value=false}
}

return {plans,currentPlan,history,revise,inputs,error,busy,title,load,create,reset(){plans.value=[];title.value='';attempt=null;return load()},dispose(){generation++}}
}
