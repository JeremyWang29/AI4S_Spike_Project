function cookie(name){
  return document.cookie.split(';').map(value=>value.trim()).find(value=>value.startsWith(`${name}=`))?.split('=').slice(1).join('=')||''
}

const errorMessages={
  LOGIN_FAILED:'账号或密码不正确，请重新输入。',
  CREDENTIAL_DENIED:'邀请码或重置码无效或已过期，请联系管理员重新获取。',
  CSRF_FAILED:'页面已过期，请刷新后再试。',
  NOT_AUTHENTICATED:'请先登录，再继续操作。',
  IDEMPOTENCY_KEY_REQUIRED:'这次提交未成功，请重新提交。',
  IDEMPOTENCY_CONFLICT:'这次提交与上次的内容不同，请核对后重新提交。',
  EXPECTED_REVISION_REQUIRED:'请刷新页面，核对最新内容后再试。',
  EXPECTED_REVISION_INVALID:'请刷新页面后重新创建项目。',
  INTERNAL_ERROR:'平台暂时无法处理这次操作。请稍后重试，若仍失败请联系管理员。',
  CONCEPT_VERSION_BLOCKED:'请先在详细设置中选择检索词并确认研究范围。',
  SCOPE_VERSION_BLOCKED:'请在详细设置中确认研究范围，或先确认研究对象和问题来生成草稿。',
  DRAFT_SCOPE_REQUIRED:'请先确认研究对象和这次想回答的问题。',
  FACET_INPUT_CHANGED:'检索角度已变化，请重新读取建议并确认。',
  FACET_SCOPE_REVIEW_REQUIRED:'请先检查检索角度，再确认研究范围。',
  INPUT_VERSION_CHANGED:'研究范围或检索词已变化，请核对最新内容后重新生成草稿。',
  STALE_CRITERIA_IMPACT:'筛选条件、判断或记录已变化，请重新检查可能误删的记录。',
  REQUEST_TOO_LARGE:'提交内容过多，请减少内容或分批导入。',
  TASK_QUESTION_CHANGED:'问题已变化，请重新读取草稿后再回答。'
}

function readableError(error){
  const message=errorMessages[error.code]
  if(message)return {...error,message,recovery:''}
  return {...error,
    message:(error.message||'操作未成功，请稍后重试。').replaceAll('分面','检索角度').replaceAll('纳排','筛选').replaceAll('回传','导入').replaceAll('候选词','检索词'),
    recovery:error.recovery==='补全依赖后重试'?'':error.recovery
  }
}

async function request(path,{method='GET',body,form,idempotencyKey}={}){
  const headers={'Accept':'application/json'}
  if(method!=='GET') headers['X-CSRFToken']=decodeURIComponent(cookie('csrftoken'))
  if(idempotencyKey) headers['Idempotency-Key']=idempotencyKey
  let payload
  if(form){headers['Content-Type']='application/x-www-form-urlencoded';payload=new URLSearchParams(form)}
  else if(body!==undefined){headers['Content-Type']='application/json';payload=JSON.stringify(body)}
  let response
  try{response=await fetch(path,{method,headers,body:payload,credentials:'same-origin'})}
  catch{throw {code:'NETWORK_ERROR',message:'无法连接平台服务',recovery:'请检查网络连接，稍后重试。'}}
  const data=await response.json().catch(()=>({}))
  if(!response.ok) throw readableError(data.error||{code:'REQUEST_FAILED',message:'请求失败',recovery:'稍后重试'})
  return data
}

export const api={
  session:()=>request('/api/v1/session/login'),
  login:(username,password)=>request('/api/v1/session/login',{method:'POST',form:{username,password}}),
  logout:()=>request('/api/v1/session/logout',{method:'POST'}),
  projects:()=>request('/api/v1/projects'),
  createProject:(input,key)=>request('/api/v1/projects',{method:'POST',body:{...input,expected_revision:0},idempotencyKey:key}),
  scope:id=>request(`/api/v1/projects/${id}/scope`),
  facetProposal:id=>request(`/api/v1/projects/${id}/search-facet-proposals/latest`),
  facetDecision:id=>request(`/api/v1/projects/${id}/search-facet-decisions`),
  confirmFacets:(id,body,key)=>request(`/api/v1/projects/${id}/search-facet-decisions`,{method:'POST',body,idempotencyKey:key}),
  suggestions:(id,input)=>request(`/api/v1/projects/${id}/scope/suggestions`,{method:'POST',body:input}),
  graph:(id,version='',shared=false)=>request(`/api/v1/projects/${id}/graph-terms?`+new URLSearchParams({version,scope:shared?'shared':'project'})),
  proposals:id=>request(`/api/v1/projects/${id}/graph-proposals`),
  propose:(id,body)=>request(`/api/v1/projects/${id}/graph-proposals`,{method:'POST',body}),
  reviewQueue:()=>request('/api/v1/graph-reviews'),
  reviewAction:(id,body)=>request(`/api/v1/graph-reviews/${id}`,{method:'POST',body}),
  externalProcessing:(id,input,key)=>request(`/api/v1/projects/${id}/scope/external-processing`,{method:'POST',body:input,idempotencyKey:key}),
  feedback:id=>request(`/api/v1/projects/${id}/feedback`),
  feedbackCommand:(id,input,key)=>request(`/api/v1/projects/${id}/feedback`,{method:'POST',body:input,idempotencyKey:key}),
  async searchPlans(id){
    const result=await request(`/api/v1/projects/${id}/search-plans`)
    if(result.blocker)result.blocker=readableError(result.blocker)
    return result
  },
  searchPlan:id=>request(`/api/v1/search-plans/${id}`),
  reviseSearchPlan:(id,body,key)=>request(`/api/v1/search-plans/${id}/revisions`,{method:'POST',body,idempotencyKey:key}),
  answerTask:(id,body,key)=>request(`/api/v1/search-plans/${id}/task-answers`,{method:'POST',body,idempotencyKey:key}),
  createSearchPlan:(id,input,key)=>request(`/api/v1/projects/${id}/search-plans`,{method:'POST',body:{...input,expected_revision:0},idempotencyKey:key}),
  scopeCommand:(id,input,key)=>request(`/api/v1/projects/${id}/scope`,{method:'POST',body:input,idempotencyKey:key}),
  members:id=>request(`/api/v1/projects/${id}/members`),
  memberCommand:(id,input,key)=>request(`/api/v1/projects/${id}/members`,{method:'POST',body:input,idempotencyKey:key}),
  issue:input=>request('/api/v1/accounts/issue',{method:'POST',body:input}),
  redeem:input=>request('/api/v1/accounts/redeem',{method:'POST',body:input}),
  revoke:()=>request('/api/v1/session/revoke',{method:'POST',body:{}}),
  rebuild:(id,revision,key)=>request(`/api/v1/projects/${id}/projection/rebuild`,{method:'POST',body:{expected_revision:revision},idempotencyKey:key}),
  task:(id,task)=>request(`/api/v1/projects/${id}/tasks/${task}`),
  retry:(id,task,revision,key)=>request(`/api/v1/projects/${id}/tasks/${task}/retry`,{method:'POST',body:{expected_revision:revision},idempotencyKey:key}),
}
