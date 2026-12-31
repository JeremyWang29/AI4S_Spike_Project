<script setup>
import {computed,onMounted,ref,watch} from 'vue'
import {api} from './api.js'
import {demoProject,evidenceStates,platforms,stages,statusLabel,workflowSteps} from './state.js'
import {clearPreview,creationAttempt,evaluateGate,explorationReady,generateQuery,initialPreview,invalidateAfter,loadPreview,platformById,savePreview,scopeReady,snapshotReady} from './workflow.js'
import LoginPanel from './components/LoginPanel.vue'
import PreviewBadge from './components/PreviewBadge.vue'
import ProjectForm from './components/ProjectForm.vue'
import WorkflowStepper from './components/WorkflowStepper.vue'
import ScopePanel from './components/ScopePanel.vue'
import GraphRequest from './components/GraphRequest.vue'
import GraphEditor from './components/GraphEditor.vue'
import FacetDecisionPanel from './components/FacetDecisionPanel.vue'
import SearchPlanDraft from './components/SearchPlanDraft.vue'
import AccountPanel from './components/AccountPanel.vue'

const session=ref({authenticated:false,username:null}),projects=ref([]),selected=ref(null),preview=ref(null),pendingCreate=ref(null)
const booting=ref(true),busy=ref(false),error=ref(null),showCreate=ref(false),demoMode=ref(false)
const showAccount=ref(false),scopeDrafts=ref({})
const graphOpen=ref(false)
const graphEditor=ref(null)
function leavingGraph(next){
  if(graphEditor.value)graphEditor.value.safeLeave(next)
  else next()
}
const graphFocus=ref(null), reviewOpen=ref(false), queue=ref({items:[]}), queueError=ref('')
async function openReviews(){
  reviewOpen.value=true
  queueError.value=''
  try{queue.value=await api.reviewQueue()}catch(e){queueError.value=e.message}
}
function openGraph(row=null){
  reviewOpen.value=false
  graphFocus.value=row?.term?row:null
  graphOpen.value=true
  showAccount.value=false
}
function closeGraph(){
  graphOpen.value=false
  chooseStep(1)
}
const facetRefresh=ref(0)
const scopeGroups=[
  {title:'对象与机制',fields:[['object','研究对象'],['mechanism','核心机制']]},
  {title:'方法与结局',fields:[['method','方法／干预'],['outcome','主要结局']]},
  {title:'场景与文献边界',fields:[['context','场景／人群'],['years','年份'],['languages','语言'],['types','文献类型']]},
  {title:'纳入、排除和资源条件',fields:[['include','纳入标准'],['exclude','排除标准'],['resources','资源条件']]},
]
const groupedPlatforms=computed(()=>platforms.reduce((groups,item)=>{(groups[item.group]??=[]).push(item);return groups},{}))
const gate=computed(()=>preview.value?evaluateGate(preview.value.evaluation):{validated:false,blockers:[]})
const scopeComplete=computed(()=>preview.value&&scopeReady(preview.value.scope,preview.value.suggestions))
const activeStep=computed(()=>preview.value?.activeStep||0)
const currentStep=computed(()=>workflowSteps[activeStep.value])
const moduleSteps={overview:0,retrieval:2,gold:5,navigation:7}
const operationBlocked=computed(()=>workflowSteps.slice(0,activeStep.value).some(step=>preview.value?.stepStates?.[step.id]!=='complete'))
const executionReady=computed(()=>explorationReady(preview.value?.execution))
const corpusReady=computed(()=>snapshotReady(preview.value))
const draftConfirmed=ref(false)
const sideBlockers=computed(()=>{
  if(!preview.value)return[]
  if(operationBlocked.value) return [{code:'PREDECESSOR_REQUIRED',message:'还不能操作这一步',recovery:'请从上方第一个未完成的步骤继续。'}]
  if(currentStep.value.id==='evaluation') return gate.value.blockers.map((message,index)=>({code:`EVAL_${index+1}`,message,recovery:'请按提示修改，结果会自动更新。'}))
  if(currentStep.value.id==='scope'&&selected.value?.demo&&!preview.value.scope.confirmed) return [{code:'DEMO_SCOPE_REQUIRED',message:'请填写研究范围并选择检索词',recovery:'核对筛选条件后，点击“确认范围”。'}]
  if(currentStep.value.id==='scope'&&!selected.value?.demo&&preview.value.scope.confirmed) return [{code:'SCOPE_READY',message:'研究范围已确认',recovery:'请先核对检索草稿。已有结果时，可在页面下方导入记录。'}]
  if(currentStep.value.id==='scope'&&!preview.value.scope.confirmed&&draftConfirmed.value) return [{code:'DRAFT_READY',message:'可以生成检索草稿',recovery:'要导入真实记录，请先在详细设置里确认研究范围。'}]
  if(currentStep.value.id==='scope'&&!preview.value.scope.confirmed) return [{code:'SCOPE_CONFIRMATION_REQUIRED',message:'先确认研究对象和这次想回答的问题',recovery:'要导入真实文献，请在详细设置里确认研究范围。'}]
  if(currentStep.value.id==='platforms'&&!preview.value.selectedPlatforms.length) return [{code:'PLATFORM_REQUIRED',message:'尚未选择检索平台',recovery:'选择平台后，请核对检索式。'}]
  if(currentStep.value.id==='corpus'&&!preview.value.stopDecision) return [{code:'STOP_DECISION_REQUIRED',message:'还没有结束本轮检索',recovery:'请回到第 6 步，选择结束检索的原因。'}]
  if(currentStep.value.id==='analysis'&&!preview.value.corpusFrozen) return [{code:'DATASET_SNAPSHOT_REQUIRED',message:'还没有确定要分析哪些材料',recovery:'请在第 7 步检查纳入条件和重复记录，再确认材料。'}]
  return []
})

onMounted(async()=>{try{session.value=await api.session();if(session.value.authenticated)await refreshProjects()}catch(e){error.value=e}finally{booting.value=false}})
watch(preview,value=>{if(value&&selected.value?.demo)savePreview(value)},{deep:true})
function scopeSaved(result){if(!selected.value||selected.value.demo||result.project_id!==selected.value.id)return;draftConfirmed.value=result.draft_confirmation?.applicability==='current';selected.value.revision=result.project_revision;selected.value.scope_version=result.scope.version;selected.value.scope_status=result.scope.status;selected.value.direction=result.scope.direction;selected.value.core_keywords=result.scope.core_keywords||selected.value.core_keywords;projects.value=projects.value.map(project=>project.id===selected.value.id?{...selected.value}:project);preview.value.scope.confirmed=result.scope.status==='confirmed';preview.value.stepStates.scope=result.scope.status==='confirmed'?'complete':'current'}
function revisionUpdated(result){if(selected.value&&result.project_id===selected.value.id){selected.value.revision=result.project_revision;projects.value=projects.value.map(project=>project.id===selected.value.id?{...selected.value}:project)}}

async function login(values){busy.value=true;error.value=null;try{session.value=await api.login(values.username,values.password);await refreshProjects()}catch(e){error.value=e}finally{busy.value=false}}
async function logout(){try{await api.logout()}finally{reviewOpen.value=false;queue.value={items:[]};session.value={authenticated:false,username:null};projects.value=[];selected.value=null;preview.value=null;demoMode.value=false;graphOpen.value=false;scopeDrafts.value={}}}
async function refreshProjects(){projects.value=(await api.projects()).items;if(projects.value.length)selectProject(projects.value[0])}
function selectProject(project){reviewOpen.value=false;graphOpen.value=false;draftConfirmed.value=false;selected.value={...project,role:project.role||'owner'};preview.value=loadPreview(project);demoMode.value=Boolean(project.demo);showCreate.value=false}
function loadDemo(){const project=demoProject();demoMode.value=true;session.value={authenticated:false,username:'示例访客'};projects.value=[project];selectProject(project)}
async function createProject(values){busy.value=true;error.value=null;pendingCreate.value=creationAttempt(pendingCreate.value,values);try{const project=await api.createProject(values,pendingCreate.value.key);pendingCreate.value=null;projects.value=[project,...projects.value.filter(item=>item.id!==project.id)];selectProject(project);preview.value.activeStep=1}catch(e){error.value=e}finally{busy.value=false}}
function chooseStep(index){reviewOpen.value=false;graphOpen.value=false;preview.value.activeStep=index}
function archiveAndInvalidate(stepIndex){const previous=preview.value;const meaningful=previous.execution.status!=='not_started'||previous.stopDecision||previous.corpusFrozen;if(meaningful){previous.history??=[];previous.history.push({invalidatedAt:new Date().toISOString(),execution:previous.execution,seeds:previous.seeds,evaluation:previous.evaluation,stopDecision:previous.stopDecision,corpus:previous.corpus});previous.history=previous.history.slice(-5)}const next=invalidateAfter(previous,stepIndex);if(stepIndex<=2){next.execution={status:'not_started',executedQuery:'',executedAt:'',hits:0,exported:0,sort:'',filters:'',truncated:false,file:null};next.seeds={highlyCited:0,latestQ1:0,deduped:0,shortfall:'请先导入新一轮初步检索结果。',concepts:[],relations:0};Object.assign(next.evaluation,{validGold:0,positiveGold:0,negativeGold:0,unknownCount:0,tuningRecall:0,tuningPrecision:0,independentRecall:0,independentPrecision:0,packageExposed:false});for(const key of Object.keys(next.evaluation.checks))next.evaluation.checks[key]=false;next.corpus={platformHits:0,imported:0,deduped:0,included:0,analyzable:0};next.corpusChecks={inclusion:false,dedupe:false}}preview.value=next}
function updateScope(){archiveAndInvalidate(1);preview.value.scope.confirmed=false;preview.value.stepStates.scope='current'}
function confirmScope(){if(!scopeComplete.value)return;preview.value.scope.confirmed=true;preview.value.stepStates.scope='complete';preview.value.stepStates.platforms='current';preview.value.activeStep=2}
function setSuggestion(item,decision){item.decision=decision;updateScope()}
function togglePlatform(id){const list=preview.value.selectedPlatforms,index=list.indexOf(id);index>=0?list.splice(index,1):list.push(id);preview.value.queries[id]=generateQuery(id,selected.value.core_keywords);archiveAndInvalidate(2);preview.value.stepStates.platforms='current'}
function queryChanged(){preview.value.queryDirty=true;archiveAndInvalidate(2);preview.value.stepStates.platforms='current'}
function confirmPlatforms(){if(!preview.value.selectedPlatforms.length)return;preview.value.queryDirty=false;preview.value.stepStates.platforms='complete';preview.value.stepStates.exploration='current';preview.value.activeStep=3}
function fileChosen(event){const file=event.target.files?.[0];preview.value.execution.file=file?{name:file.name,size:file.size,type:file.type||'未知类型'}:null}
function recordExploration(){if(!executionReady.value)return;preview.value.execution.status=preview.value.execution.truncated?'partial':'complete';preview.value.stepStates.exploration='complete';preview.value.stepStates.seeds='current';preview.value.activeStep=4}
function confirmSeeds(){preview.value.stepStates.seeds='complete';preview.value.stepStates.evaluation='current';preview.value.activeStep=5}
function evaluationChanged(){preview.value.stopDecision=null;preview.value.corpusFrozen=false;preview.value.stepStates.evaluation='current';preview.value.stepStates.corpus='needs_revalidation';preview.value.stepStates.analysis='needs_revalidation'}
function repairEvaluation(){Object.assign(preview.value.evaluation,{independentPrecision:.87,unknownCount:0,packageExposed:false});for(const key of Object.keys(preview.value.evaluation.checks))preview.value.evaluation.checks[key]=true;evaluationChanged()}
function exposePackage(){preview.value.evaluation.packageExposed=true;evaluationChanged()}
function stop(type){if(type==='validated'&&!gate.value.validated)return;if(type!=='validated'&&!preview.value.stopReason.trim())return;preview.value.stopDecision={type,reason:type==='validated'?'调整检索式和独立验证时，查全率和查准率都达到 85%':preview.value.stopReason,metrics:{...preview.value.evaluation},decidedAt:new Date().toISOString()};preview.value.stepStates.evaluation='complete';preview.value.stepStates.corpus='current';preview.value.activeStep=6}
function freezeCorpus(){if(!corpusReady.value)return;preview.value.corpusFrozen=true;preview.value.stepStates.corpus='complete';preview.value.stepStates.analysis='current';preview.value.activeStep=7}
function resetPreview(){preview.value=clearPreview(selected.value)}
function copyQuery(value){navigator.clipboard?.writeText(value)}
const stopLabels={validated:'验证通过',user_stopped:'主动提前停止',externally_blocked:'外部原因',scope_superseded:'研究范围变化'}
const percent=value=>{
  const rate=Number(value)
  const formatted=rate.toLocaleString('zh-CN',{style:'percent',maximumFractionDigits:12})
  return rate<.85&&formatted==='85%'?'低于 85%':formatted
}
</script>

<template>
  <div v-if="booting" class="loading-screen">正在连接研究工作台…</div>
  <LoginPanel v-else-if="!session.authenticated&&!demoMode" :busy="busy" :error="error" @login="login" @demo="loadDemo"/>
  <div v-else class="app-shell">
    <aside class="sidebar">
      <div class="brand"><b>AI4S</b><span>研究决策平台</span></div>
      <section class="project-switcher"><span class="overline light">我的项目</span><button v-for="project in projects" :key="project.id" :class="['project-option',{active:selected?.id===project.id}]" @click="leavingGraph(()=>selectProject(project))"><b>{{project.name}}</b><small>{{project.demo?'示例项目':'真实项目 · V'+project.revision}}</small></button><button v-if="session.authenticated" class="new-project" @click="leavingGraph(()=>{graphOpen=false;showCreate=true})">＋ 新建项目</button></section>
      <nav class="module-nav" aria-label="平台模块">
        <button v-for="[id,label] in stages" :key="id" :class="{active:graphOpen?id==='assets':activeStep===moduleSteps[id]}"
          :disabled="!preview||(id==='assets'?selected.demo:moduleSteps[id]===undefined)"
          @click="id==='assets'?openGraph():leavingGraph(()=>chooseStep(moduleSteps[id]))">
          {{label}}<small v-if="moduleSteps[id]===undefined&&(id!=='assets'||selected?.demo)"> · 暂未开放</small>
          <small v-else-if="moduleSteps[id]>=2"> · 仅供演示</small>
        </button>
      </nav>
      <div class="account"><b>{{session.username}}</b><small>{{demoMode?'示例访客':'已登录'}}</small><button v-if="session.authenticated" @click="showAccount=!showAccount">账号、成员与任务</button><button v-if="session.authenticated" @click="leavingGraph(openReviews)">图谱审核</button><button v-if="session.authenticated" @click="leavingGraph(logout)">退出登录</button><button v-else @click="demoMode=false;selected=null;preview=null">退出示例</button></div>
    </aside>

    <main v-if="reviewOpen" class="main-area"><section class="card">
      <h1>图谱审核</h1><button @click="reviewOpen=false">返回工作区</button> <button @click="openReviews">刷新待办</button>
      <p v-if="queueError" role="alert">{{queueError}}</p><p v-else-if="!queue.items.length">当前没有待审核申请。</p>
      <GraphRequest v-for="item in queue.items" :key="item.id+'-'+item.revision" :item="item" :admin="queue.admin" @updated="openReviews"/>
    </section></main>
    <main v-else-if="selected&&preview" class="main-area">
      <header class="topbar"><div><span class="overline">项目 · {{selected.demo?'示例':'V'+selected.revision}}</span><h1>{{selected.name}}</h1><p>{{selected.direction}}</p></div><div class="header-actions"><PreviewBadge v-if="selected.demo"/><button class="secondary" @click="resetPreview">重置示例操作</button><button v-if="session.authenticated" class="primary" @click="leavingGraph(()=>{graphOpen=false;showCreate=true})">＋ 新建项目</button></div></header>
      <div v-if="!graphOpen" class="preview-banner"><b>{{selected.demo?'示例流程':'当前可用功能'}}</b><span>{{selected.demo?'这是示例项目。你可以试用各步骤，修改只保存在当前标签页。':'第 2 步可保存研究范围和检索草稿。确认范围后可导入真实记录。第 3 至 8 步仅供演示。'}}</span></div>
      <AccountPanel v-if="showAccount&&session.authenticated" :key="selected.id" :session="session" :project="selected" @revoked="logout" @updated="revisionUpdated"/>
      <button v-if="!graphOpen&&!selected.demo" class="secondary mobile-graph" @click="openGraph">知识图谱管理</button>
      <GraphEditor v-if="graphOpen" :key="selected.id" :project="selected" ref="graphEditor" :focus="graphFocus"
        @saved="revisionUpdated" @close="closeGraph"/>
      <template v-else>
      <WorkflowStepper :active="activeStep" :states="preview.stepStates" @select="chooseStep"/>

      <div class="content-grid">
        <section class="workbench">
          <div class="section-heading"><div><span class="overline">第 {{currentStep.number}} 步，共 8 步</span><h2>{{currentStep.label}}</h2></div><span :class="['status-pill',preview.stepStates[currentStep.id]]">{{statusLabel(preview.stepStates[currentStep.id])}}</span></div>
          <p v-if="operationBlocked" class="locked-notice">你可以先查看这一步。要操作，请先完成前面的步骤。</p>
          <div :class="{'locked-panel':operationBlocked}" :inert="operationBlocked||undefined">

          <div v-if="currentStep.id==='project'" class="panel-stack">
            <article class="card"><h3>{{selected.name}}</h3><p>{{selected.direction}}</p><div class="tag-row"><span v-for="term in selected.core_keywords" :key="term" class="tag">{{term}}</span></div><dl class="facts"><div><dt>项目版本</dt><dd>V{{selected.revision}}</dd></div><div><dt>范围版本</dt><dd>{{selected.scope_status==='confirmed'?'已确认':'草稿'}} V{{selected.scope_version||1}}</dd></div><div><dt>数据位置</dt><dd>{{selected.demo?'当前标签页':'服务器项目'}}</dd></div></dl></article>
            <article class="card source-card"><PreviewBadge :label="selected.demo?'示例项目 · 仅存于当前标签页':'真实项目 · 可保存研究范围和检索草稿'"/><h3>下一步，确定研究范围</h3><p>根据关键词，先确定研究对象和想回答的问题，再查看系统建议的检索方案。</p><button class="primary" @click="chooseStep(1)">填写研究范围 →</button></article>
          </div>

          <div v-else-if="currentStep.id==='scope'&&!selected.demo" class="panel-stack">
            <ScopePanel :key="selected.id" :project="selected" :facet-refresh="facetRefresh" :drafts="scopeDrafts" @saved="scopeSaved">
              <template #plan="{needsSave,canPrepare,busy,prepare,scopeData,core,question}">
                <SearchPlanDraft :key="'plan-'+selected.id+'-'+facetRefresh" :project="selected"
                  @edit-source="openGraph" :needs-save="needsSave" :can-prepare="canPrepare" :scope-busy="busy" :prepare="prepare" :scope-data="scopeData" :core="core" :question="question"/>
              </template>
              <template #default="{project,setDomains}">
                <FacetDecisionPanel :key="'facets-'+selected.id" :project="project" @domains="setDomains" @confirmed="facetRefresh++"/>
              </template>

            </ScopePanel>
          </div>
          <div v-else-if="currentStep.id==='scope'" class="panel-stack">
            <article v-for="group in scopeGroups" :key="group.title" class="card"><div class="card-title"><PreviewBadge label="草稿仅存于当前标签页"/></div><h3>{{group.title}}</h3><div class="form-grid"><label v-for="field in group.fields" :key="field[0]">{{field[1]}}<input v-model="preview.scope[field[0]]" @change="updateScope"></label></div></article>
            <article class="card"><div class="card-title"><div><h3>选择要使用的检索词</h3></div><PreviewBadge/></div><div class="suggestion" v-for="item in preview.suggestions" :key="item.id"><div><b>{{item.term}}</b><small>{{item.source}}</small></div><div><button :class="{chosen:item.decision==='accepted'}" @click="setSuggestion(item,'accepted')">使用</button><button :class="{chosen:item.decision==='modified'}" @click="setSuggestion(item,'modified')">修改后使用</button><button :class="{chosen:item.decision==='rejected'}" @click="setSuggestion(item,'rejected')">不使用</button></div></div><label class="check-line"><input v-model="preview.scope.conflictsResolved" type="checkbox" @change="updateScope"> 我已核对年份、文献类型、纳入和排除条件，确认没有冲突</label><div class="card-actions"><span>{{preview.scope.confirmed?'范围已确认。修改后请重新检查后续步骤。':scopeComplete?'已填完必填项，请确认研究范围。':'请填完研究范围，逐个选择检索词，并确认没有冲突。'}}</span><button class="primary" :disabled="!scopeComplete" @click="confirmScope">确认范围 V{{(selected.scope_version||1)+(preview.scope.confirmed?1:0)}}</button></div></article>
          </div>

          <div v-else-if="currentStep.id==='platforms'" class="panel-stack">
            <article class="card"><div class="card-title"><div><h3>选择要检索的平台（可多选）</h3></div><span class="count-badge">21个平台</span></div><details v-for="(items,group) in groupedPlatforms" :key="group" :open="['中文文献','医学/生物','专利'].includes(group)"><summary>{{group}} <small>{{items.length}}</small></summary><div class="platform-grid"><label v-for="item in items" :key="item.id" :class="['platform-option',{selected:preview.selectedPlatforms.includes(item.id)}]"><input type="checkbox" :checked="preview.selectedPlatforms.includes(item.id)" @change="togglePlatform(item.id)"><span><b>{{item.name}}</b><small>{{item.ruleState}}</small></span><i>{{item.full?'完整示例':'目录'}}</i></label></div></details></article>
            <article v-for="id in preview.selectedPlatforms" :key="id" class="card query-card"><div class="card-title"><div><span class="overline">{{platformById(id).name}}</span><h3>{{platformById(id).full?'平台检索式示例':'检索思路示例'}}</h3></div><PreviewBadge :label="platformById(id).full?'示例规则 · 执行前核对':'请先核对平台规则，暂不能直接使用'"/></div><div class="target-meta"><span>数据库：{{id==='wos'?'Core Collection':'待选择'}}</span><span>入口：高级检索</span><span>不同平台的结果合并后去重</span><span>示例规则 V1</span></div><p v-if="preview.queries[id]===generateQuery(id,selected.core_keywords)">示例仅使用{{platformById(id).full?'前两个':''}}原始关键词。系统未加入检索草稿中的其他词组、同义词、日期、语言和文献类型等条件。</p>
              <p v-else>你已修改示例，请核对词组和筛选条件。</p>
              <p>初始示例用词：{{(platformById(id).full?selected.core_keywords.slice(0,2):selected.core_keywords).join('、')}}<span v-if="platformById(id).full&&selected.core_keywords.length<2">（缺少第二个词，示例使用“应用场景”占位）</span></p>
              <textarea v-model="preview.queries[id]" rows="3" @input="queryChanged"></textarea><button class="text-button" @click="copyQuery(preview.queries[id])">复制示例</button></article>
            <div class="sticky-actions"><span v-if="!preview.selectedPlatforms.length">至少选择一个平台。</span><span v-else-if="preview.queryDirty">检索式已修改，请重新检查并检索。已保留 {{preview.history.length}} 条历史记录。</span><span v-else>已选择 {{preview.selectedPlatforms.length}} 个平台。</span><button class="primary" :disabled="!preview.selectedPlatforms.length" @click="confirmPlatforms">确认所选平台 →</button></div>
          </div>

          <div v-else-if="currentStep.id==='exploration'" class="panel-stack">
            <article class="card"><div class="card-title"><div><h3>记录你在检索平台上的操作</h3></div><PreviewBadge/></div><div class="form-grid"><label>实际使用的检索式<textarea v-model="preview.execution.executedQuery" rows="3" placeholder="粘贴在平台上最终使用的检索式"></textarea></label><label>检索时间<input v-model="preview.execution.executedAt" type="datetime-local"></label><label>平台找到的记录数<input v-model.number="preview.execution.hits" type="number" min="0"></label><label>实际导出的记录数<input v-model.number="preview.execution.exported" type="number" min="0"></label><label>排序方式<input v-model="preview.execution.sort"></label><label>过滤条件<input v-model="preview.execution.filters"></label></div><label class="check-line"><input v-model="preview.execution.truncated" type="checkbox"> 只导出了部分结果</label></article>
            <article class="card upload-card"><h3>选择从平台导出的文件</h3><input type="file" accept=".csv,.json,.ris,.bib,.txt" @change="fileChosen"><div v-if="preview.execution.file" class="file-meta"><b>{{preview.execution.file.name}}</b><span>{{preview.execution.file.size}} 字节 · {{preview.execution.file.type}}</span><PreviewBadge label="只读取文件名、大小和类型，未上传文件"/></div><p v-else>这里仅演示选择文件。要导入真实记录，请在第 2 步确认范围后导入 CSV 文件。</p></article>
            <div class="sticky-actions"><span>{{executionReady?(preview.execution.truncated?'只导出了部分结果，暂时无法判断是否漏检或计算正式查准率。':'请核对导出数量和平台找到的记录数。'):'请填写检索式、时间和记录数，再选择导出的文件。'}}</span><button class="primary" :disabled="!executionReady" @click="recordExploration">保存示例记录 →</button></div>
          </div>

          <div v-else-if="currentStep.id==='seeds'" class="panel-stack">
            <div class="metric-grid"><article class="metric"><PreviewBadge/><span>被引用次数最多的文献</span><b>{{preview.seeds.highlyCited}}</b><small>需核对引用数据的来源和日期</small></article><article class="metric"><PreviewBadge/><span>一区期刊最新文献</span><b>{{preview.seeds.latestQ1}}</b><small>需核对期刊分区标准和年份</small></article><article class="metric"><PreviewBadge/><span>去重后记录</span><b>{{preview.seeds.deduped}}</b><small>同时符合两项条件的文献只计一次</small></article></div>
            <article class="card"><h3>选出的文献与关键词</h3><p>{{preview.seeds.shortfall}}</p><div class="knowledge-preview"><div><h4>关键词及相关术语</h4><div class="tag-row"><span v-for="term in preview.seeds.concepts" :key="term" class="tag accepted">{{term}}</span></div></div><div v-if="selected.demo" class="mini-graph" aria-label="基础知识关系示意"><span>铁死亡</span><i>脂质过氧化</i><b>GPX4</b><em>SLC7A11</em></div><p v-else>这里只列出项目关键词。请根据实际文献核对术语和关系。</p></div><PreviewBadge v-if="selected.demo" label="示例术语和关系，未调用知识图谱或 AI"/></article>
            <div class="sticky-actions"><span>这些文献用于寻找检索词，不能代表整个领域。</span><button class="primary" @click="confirmSeeds">确认示例文献和术语 →</button></div>
          </div>

          <div v-else-if="currentStep.id==='evaluation'" class="panel-stack">
            <article class="card"><div class="card-title"><div><h3>用于检查检索效果的参考文献集（Gold）</h3></div><PreviewBadge/></div><div class="gold-counts"><label>已判定总数<input v-model.number="preview.evaluation.validGold" type="number" @change="evaluationChanged"></label><label>相关文献<input v-model.number="preview.evaluation.positiveGold" type="number" @change="evaluationChanged"></label><label>不相关文献<input v-model.number="preview.evaluation.negativeGold" type="number" @change="evaluationChanged"></label><label>待判断<input v-model.number="preview.evaluation.unknownCount" type="number" @change="evaluationChanged"></label></div><p class="callout">查全率看参考集中已知相关的文献找回了多少。查准率看检索结果中有多少是相关的。参考集里的不相关文献用于检查误检。第 2 步抽取的 20 条记录只用于调整范围。调整检索式和独立验证时，查全率和查准率都要达到 85%。</p></article>
            <div class="evaluation-grid"><article class="card"><h3>调整时的检索效果</h3><label>查全率（0 到 1） <input v-model.number="preview.evaluation.tuningRecall" type="number" step="0.0001" min="0" max="1" @change="evaluationChanged"></label><label>查准率（0 到 1） <input v-model.number="preview.evaluation.tuningPrecision" type="number" step="0.0001" min="0" max="1" @change="evaluationChanged"></label><div class="metric-line"><b>{{percent(preview.evaluation.tuningRecall)}}</b><b>{{percent(preview.evaluation.tuningPrecision)}}</b></div></article><article class="card"><h3>用另一批文献验证</h3><label>查全率（0 到 1） <input v-model.number="preview.evaluation.independentRecall" type="number" step="0.0001" min="0" max="1" @change="evaluationChanged"></label><label>抽样查准率（0 到 1） <input v-model.number="preview.evaluation.independentPrecision" type="number" step="0.0001" min="0" max="1" @change="evaluationChanged"></label><div class="metric-line"><b>{{percent(preview.evaluation.independentRecall)}}</b><b :class="{danger:preview.evaluation.independentPrecision<.85}">{{percent(preview.evaluation.independentPrecision)}}</b></div><small>从 800 条结果中抽取 120 条。正式评估时还需计算 95% 置信区间。</small></article></div>
            <article class="card"><div class="card-title"><div><h3>检索前后要检查的六项内容</h3></div><span :class="['status-pill',gate.validated?'complete':'blocked']">{{gate.validated?'全部合格':'还有待完成的检查'}}</span></div><div class="check-grid"><label v-for="(value,key) in preview.evaluation.checks" :key="key"><input v-model="preview.evaluation.checks[key]" type="checkbox" @change="evaluationChanged"> {{({rules:'平台规则',syntax:'检索式格式',semantic:'符合研究问题',execution:'实际检索',return:'结果完整',quality:'检索效果'})[key]}}</label></div><ul class="blocker-list"><li v-for="item in gate.blockers" :key="item">{{item}}</li></ul><div class="button-row"><button class="secondary" @click="repairEvaluation">填入达标示例</button><button class="secondary" @click="exposePackage">模拟提前查看验证样本</button></div></article>
            <article class="card"><h3>停止本轮检索</h3><label>未达标时，请说明停止原因<textarea v-model="preview.stopReason" rows="2" placeholder="例如，数据库暂时无法访问，稍后补查"></textarea></label><div class="stop-grid"><button class="primary" :disabled="!gate.validated" @click="stop('validated')">验证通过</button><button :disabled="!preview.stopReason.trim()" @click="stop('user_stopped')">主动提前停止</button><button :disabled="!preview.stopReason.trim()" @click="stop('externally_blocked')">因外部原因停止</button><button :disabled="!preview.stopReason.trim()" @click="stop('scope_superseded')">因研究范围变化停止</button></div></article>
          </div>

          <div v-else-if="currentStep.id==='corpus'" class="panel-stack">
            <article class="card"><div class="card-title"><div><h3>确认哪些记录用于分析</h3></div><PreviewBadge/></div><div class="funnel"><div v-for="(value,key) in preview.corpus" :key="key"><b>{{value}}</b><span>{{({platformHits:'平台找到',imported:'实际导入',deduped:'去除重复后',included:'确认纳入',analyzable:'可用于分析'})[key]}}</span></div></div><p class="callout">结束原因：{{stopLabels[preview.stopDecision?.type]||'尚未记录'}}。请核对要分析的记录。如只导入了部分结果，请补齐或说明缺少哪些材料。</p><label class="check-line"><input v-model="preview.corpusChecks.inclusion" type="checkbox"> 我已确认哪些记录纳入分析，哪些排除</label><label class="check-line"><input v-model="preview.corpusChecks.dedupe" type="checkbox"> 我已核对重复记录</label></article><div class="sticky-actions"><span>{{preview.corpusFrozen?'已保存这批示例材料和停止原因。':corpusReady?'已核对材料，可以保存。':'请先记录停止原因，并核对纳入条件和重复记录。'}}</span><button class="primary" :disabled="!corpusReady" @click="freezeCorpus">确认示例材料 →</button></div>
          </div>

          <div v-else class="panel-stack">
            <article class="card"><div class="card-title"><div><h3>现有材料能做哪些分析？</h3></div><PreviewBadge/></div><div class="capability-list"><div v-for="item in preview.capabilities" :key="item.name" class="capability"><div><b>{{item.name}}</b><small>{{item.connection}}</small></div><span :class="['status-pill',item.status]">{{statusLabel(item.status)}}</span></div></div><p class="callout">这里只展示示例材料能支持哪些分析。尚未实际运行统计、引文或全文分析。</p></article>
            <article class="card"><h3>如何判断证据是否充分？</h3><div class="evidence-grid"><div v-for="state in evidenceStates" :key="state.id"><b>{{state.label}}</b><p>{{state.detail}}</p><PreviewBadge label="示例"/></div></div></article>
          </div>
          </div>
        </section>

        <aside class="context-panel"><h3>当前进度</h3><dl><div><dt>范围版本</dt><dd>V{{selected.scope_version||1}}</dd></div><div><dt>当前步骤</dt><dd>{{currentStep.label}}</dd></div><div><dt>保存位置</dt><dd>{{['project','scope'].includes(currentStep.id)&&!selected.demo?'服务器（修改后请保存）':'当前标签页（示例）'}}</dd></div></dl><h4>下一步要做什么？</h4><div v-if="sideBlockers.length" class="mini-blocker" v-for="item in sideBlockers" :key="item.code"><b>{{item.message}}</b><small>{{item.recovery}}</small></div><p v-else class="empty-note">可以继续操作。</p><details><summary>如何判断步骤是否完成？</summary><p>{{selected.demo?'示例中的步骤状态随你的操作更新。':'确认研究范围后，第 2 步显示已完成。检索草稿仍需单独核对。第 3 至 8 步的状态只反映示例操作。'}}</p></details></aside>
      </div>
      </template>
    </main>

    <div v-else class="empty-project"><div><h1>从一个研究方向开始</h1><p>创建项目只需要名称、研究方向和至少一个核心关键词。</p><button class="primary" @click="leavingGraph(()=>{graphOpen=false;showCreate=true})">＋ 新建项目</button><button class="text-button" @click="loadDemo">体验示例项目</button></div></div>
    <AccountPanel v-if="showAccount&&session.authenticated&&!selected" :session="session" @revoked="logout"/>
    <div v-if="showCreate" class="modal" @click.self="showCreate=false"><ProjectForm :busy="busy" :server-error="error" @submit="createProject" @cancel="showCreate=false"/></div>
  </div>
</template>
