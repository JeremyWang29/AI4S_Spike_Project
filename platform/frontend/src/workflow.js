import {platforms} from './state.js'

export const PREVIEW_SCHEMA = 2

export function normalizeKeywords(values){
  const raw = Array.isArray(values) ? values : String(values||'').split(/[，,;；\n]/)
  const seen = new Set(), result=[]
  for(const value of raw){
    const term=String(value).trim(), key=term.toLocaleLowerCase()
    if(term && !seen.has(key)){seen.add(key);result.push(term)}
  }
  return result
}

export function validateProject(input){
  const errors={}
  if(!String(input.name||'').trim()) errors.name='请输入项目名称'
  if(!String(input.direction||'').trim()) errors.direction='请输入研究方向'
  if(normalizeKeywords(input.core_keywords).length===0) errors.core_keywords='请至少填写一个关键词'
  return {valid:Object.keys(errors).length===0,errors,keywords:normalizeKeywords(input.core_keywords)}
}

export function creationAttempt(previous,values,makeKey=()=>crypto.randomUUID()){
  const fingerprint=JSON.stringify(values)
  return previous?.fingerprint===fingerprint?previous:{fingerprint,key:makeKey()}
}

export function scopeReady(scope,suggestions){
  const fields=Object.entries(scope||{}).filter(([key])=>!['confirmed','conflictsResolved'].includes(key))
  return fields.length>0&&fields.every(([,value])=>String(value||'').trim())&&scope.conflictsResolved===true&&suggestions?.every(item=>item.decision!=='pending')===true
}

export function explorationReady(item){
  return Boolean(item&&String(item.executedQuery||'').trim()&&item.executedAt&&Number.isInteger(item.hits)&&item.hits>=0&&Number.isInteger(item.exported)&&item.exported>=0&&item.exported<=item.hits&&item.file)
}

export function snapshotReady(preview){return Boolean(preview?.stopDecision&&preview?.corpusChecks?.inclusion&&preview?.corpusChecks?.dedupe)}

export function generateQuery(platformId, keywords){
  const terms=normalizeKeywords(keywords)
  const primary=terms[0]||'研究主题', secondary=terms[1]||'应用场景'
  const query={
    cnki:`主题=(${safeTerm(primary)}) AND 主题=(${safeTerm(secondary)})`,
    wos:`TS=(${safeTerm(primary)} AND ${safeTerm(secondary)})`,
    pubmed:`(${safeTerm(primary)}[Title/Abstract]) AND (${safeTerm(secondary)}[Title/Abstract])`,
    patsnap:`TACD:(${safeTerm(primary)} AND ${safeTerm(secondary)})`,
  }[platformId]
  return query||`(${terms.map(safeTerm).join(' AND ')})`
}

function safeTerm(value){return `"${String(value).replaceAll('"','\\"')}"`}

export function evaluateGate(input){
  const blockers=[]
  const counts=['validGold','positiveGold','negativeGold','unknownCount']
  const rates=['tuningRecall','tuningPrecision','independentRecall','independentPrecision']
  const countValues=Object.fromEntries(counts.map(key=>[key,Number(input[key])]))
  const rateValues=Object.fromEntries(rates.map(key=>[key,Number(input[key])]))
  if(counts.some(key=>!Number.isInteger(countValues[key])||countValues[key]<0)) blockers.push('文献数量请填写零或正整数')
  if(rates.some(key=>!Number.isFinite(rateValues[key])||rateValues[key]<0||rateValues[key]>1)) blockers.push('查全率和查准率请填 0 到 1 之间的数字，例如 0.85 表示 85%')
  if(countValues.validGold!==countValues.positiveGold+countValues.negativeGold) blockers.push('相关和不相关的文献数量相加，应等于已判定的总数')
  if(countValues.validGold<50) blockers.push('请至少准备 50 篇已判定是否相关的文献')
  if(countValues.positiveGold<=0) blockers.push('请至少标出一篇相关文献，才能计算查全率')
  if(countValues.negativeGold<=0) blockers.push('请至少标出一篇不相关的文献，检查是否误检')
  if(countValues.unknownCount!==0) blockers.push('请先判断所有待确认的文献是否相关')
  for(const stage of ['tuning','independent']){
    if(rateValues[`${stage}Recall`]<.85) blockers.push(`${stage==='tuning'?'调整检索式时的':'独立验证时的'}查全率低于 85%`)
    if(rateValues[`${stage}Precision`]<.85) blockers.push(`${stage==='tuning'?'调整检索式时的':'独立验证时的'}查准率低于 85%`)
  }
  if(input.packageExposed) blockers.push('验证用的文献已提前查看，请另选一批文献重新验证')
  const checks=input.checks||{}
  const requiredChecks=['rules','syntax','semantic','execution','return','quality']
  if(!requiredChecks.every(key=>checks[key]===true)) blockers.push('请完成下面六项检查')
  return {validated:blockers.length===0,blockers}
}

export function invalidateAfter(preview, stepIndex){
  const copy=JSON.parse(JSON.stringify(preview))
  const ids=['project','scope','platforms','exploration','seeds','evaluation','corpus','analysis']
  for(const id of ids.slice(stepIndex+1)) copy.stepStates[id]='needs_revalidation'
  copy.stopDecision=null
  copy.corpusFrozen=false
  return copy
}

export function initialPreview(project){
  const queryIds=['cnki','wos','pubmed','patsnap']
  const stepStates=project.workflow?.step_states||{project:'complete',scope:'current',platforms:'locked',exploration:'locked',seeds:'locked',evaluation:'locked',corpus:'locked',analysis:'locked'}
  const scope=project.demo
    ? {object:'肿瘤细胞',mechanism:'铁死亡调控',method:'放疗联合干预',outcome:'放疗敏感性',context:'实体瘤模型',years:'2020—2026',languages:'中文、英文',types:'论文、专利',include:'机制或干预研究',exclude:'仅综述且无新证据',resources:'细胞与公开组学数据',conflictsResolved:true,confirmed:true}
    : {object:'',mechanism:'',method:'',outcome:'',context:'',years:'',languages:'',types:'',include:'',exclude:'',resources:'',conflictsResolved:false,confirmed:project.scope_status==='confirmed'}
  return {
    schema:PREVIEW_SCHEMA, projectId:project.id, stepStates:{...stepStates}, activeStep:project.demo?5:1,
    scope,
    suggestions:[{id:'kg-1',term:'脂质过氧化',source:'知识图谱建议（示例）',decision:'accepted'},{id:'ai-1',term:'SLC7A11',source:'AI 建议（示例）',decision:project.demo?'accepted':'pending'},{id:'kg-2',term:'GPX4',source:'知识图谱建议（示例）',decision:'accepted'}],
    selectedPlatforms:project.demo?queryIds:[], queries:Object.fromEntries(queryIds.map(id=>[id,generateQuery(id,project.core_keywords)])), queryDirty:false,
    execution:{status:project.demo?'partial':'not_started',executedQuery:'',executedAt:'',hits:project.demo?1264:0,exported:project.demo?800:0,sort:project.demo?'相关性':'',filters:project.demo?'2020—2026；Article/Patent':'',truncated:Boolean(project.demo),file:null},
    seeds:{highlyCited:10,latestQ1:10,deduped:18,shortfall:'有两篇文献同时符合两项条件，合并后只计一次。',concepts:project.demo?['ferroptosis','脂质过氧化','GPX4','SLC7A11']:project.core_keywords,relations:project.demo?6:0},
    evaluation:{validGold:50,positiveGold:34,negativeGold:16,unknownCount:0,tuningRecall:.91,tuningPrecision:.88,independentRecall:.86,independentPrecision:.8496,packageExposed:false,checks:{rules:true,syntax:true,semantic:true,execution:true,return:true,quality:false}},
    stopDecision:null,stopReason:'',corpusFrozen:false,corpusChecks:{inclusion:false,dedupe:false},history:[],
    corpus:{platformHits:1264,imported:800,deduped:742,included:618,analyzable:590},
    capabilities:[{name:'描述性统计',status:'enabled',connection:'尚未执行分析'},{name:'关键词共现',status:'exploratory_only',connection:'示例中只有部分文献提供了关键词'},{name:'引文网络',status:'blocked',connection:'缺少文献之间的引用记录'},{name:'PDF机制提取',status:'blocked',connection:'部分全文没有授权发送给外部服务'}]
  }
}

function key(projectId){return `ai4s-preview-v${PREVIEW_SCHEMA}:${projectId}`}
function validPreview(value,projectId){
  return value?.schema===PREVIEW_SCHEMA&&value.projectId===projectId&&
    value.scope&&value.stepStates&&value.execution&&value.seeds&&value.evaluation?.checks&&
    value.corpus&&value.corpusChecks&&Array.isArray(value.history)&&Array.isArray(value.selectedPlatforms)&&Array.isArray(value.suggestions)&&Array.isArray(value.capabilities)
}
export function loadPreview(project){
  if(!project.demo) return initialPreview(project)
  try{
    const value=JSON.parse(sessionStorage.getItem(key(project.id)))
    if(validPreview(value,project.id)) return value
  }catch{}
  return initialPreview(project)
}
export function savePreview(value){try{sessionStorage.setItem(key(value.projectId),JSON.stringify(value));return true}catch{return false}}
export function clearPreview(project){sessionStorage.removeItem(key(project.id));return initialPreview(project)}
export function platformById(id){return platforms.find(item=>item.id===id)}

export function latestRequest(){let generation=0;return {begin:projectId=>({generation:++generation,projectId}),current:(ticket,projectId)=>ticket.generation===generation&&ticket.projectId===projectId}}
