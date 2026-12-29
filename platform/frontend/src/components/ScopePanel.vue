<script setup>
import {computed,watch,onBeforeUnmount,ref} from 'vue'
import {api} from '../api.js'
import {scopeController} from '../m0Controllers.js'
import ScopeQuestions from './ScopeQuestions.vue'
import FeedbackPanel from './FeedbackPanel.vue'
import {projectGuidance} from '../projectGuidance.js'
const props=defineProps({project:{type:Object,required:true},drafts:{type:Object,required:true},facetRefresh:Number})
const emit=defineEmits(['saved'])
const controller=scopeController({api,project:()=>props.project,emit,drafts:props.drafts})
const {data,details,busy,error,dirty,saved,changed,load,command,suggestions,recommend,setExternal,selectOption}=controller
const labels={object:'研究对象',mechanism:'核心机制',method:'方法／干预',outcome:'主要结局',context:'场景／人群',years:'年份（2020—2026）',languages:'语言',types:'文献类型',include:'纳入标准',exclude:'排除标准',resources:'资源条件'}
const readonly=computed(()=>props.project.role==='reviewer'||data.value?.scope?.status==='confirmed')
const core=ref(''),question=ref(''),checked=ref([])
const confirmation=computed(()=>data.value?.draft_confirmation)
const suggestedDomains=ref([])
const currentProject=computed(()=>({...props.project,core_keywords:data.value?.scope.core_keywords??props.project.core_keywords}))
const guidance=computed(()=>{
  const context=data.value?.facet_context
  const domains=suggestedDomains.value.length ? suggestedDomains.value
    : context?.applicability==='current' ? context.templates.map(row=>row.domain_code) : []
  return projectGuidance(currentProject.value,domains)
})
const originalInputs=ref(null)
const mainEdited=computed(()=>!!originalInputs.value &&
  (core.value!==originalInputs.value.core_object||question.value!==originalInputs.value.main_question))
const needsSave=computed(()=>dirty.value||mainEdited.value)
const canPrepare=computed(()=>!readonly.value&&core.value.trim()&&question.value.trim()&&
  error.value?.code!=='REVISION_CONFLICT'&&
  data.value?.facet_context?.applicability!=='needs_revalidation')
function preparePlan(){
  if(!canPrepare.value)return false
  return controller.preparePlan({core_object:core.value,main_question:question.value})
}
onBeforeUnmount(()=>{
  controller.dispose()
  if(mainEdited.value){
    const draft=props.drafts[props.project.id]??={}
    draft.main={core_object:core.value,main_question:question.value}
  }
})
watch(data, value=>{
  if(!value?.scope)return
  const keepEdits=mainEdited.value&&value.scope.status==='draft'
  const pending={core_object:core.value,main_question:question.value}
  core.value=value.draft_confirmation?.core_object || value.scope.details.answers?.object ||
    value.facet_context?.items.find(item=>item.is_core_object)?.label || ''
  question.value=value.draft_confirmation?.main_question || props.project.name
  originalInputs.value={core_object:core.value,main_question:question.value}
  if(keepEdits){
    core.value=pending.core_object
    question.value=pending.main_question
  }
  checked.value=[]
})
const bulkTerms=computed(()=>details.value?.candidates.filter(item=>item.decision==='pending' &&
  ['synonym','related'].includes(item.relation)&&!item.conflict&&!item.review_required&&!item.variant_selected)??[])
const selectedTerms=computed(()=>bulkTerms.value.filter(item=>checked.value.includes(item.id)))
watch(()=>props.project.id,async id=>{
  const main=props.drafts[id]?.main
  await load(true)
  if(main&&props.project.id===id&&data.value){
    core.value=main.core_object
    question.value=main.main_question
    delete props.drafts[id].main
  }
},{immediate:true})
watch(()=>props.project.revision,controller.syncRevision)
watch(()=>props.facetRefresh,async()=>{
  if(!dirty.value&&!busy.value) await load(false)
})
function editable(item){
  return item.source==='manual' && !data.value.scope.details.candidates.some(old=>old.id===item.id)
}
function addCandidate(){details.value.candidates.push({id:crypto.randomUUID(),term:'',source:'manual',decision:'pending',replacement:'',relation:'related',parent_keyword:data.value.scope.core_keywords?.[0]||'',variant_selected:false});changed()}
function addConflict(){details.value.conflicts.push({id:crypto.randomUUID(),description:'',resolution:''});changed()}
const facetFields={object:'object',population:'object',mechanism:'mechanism',intervention:'method',
  method:'method',validation:'method',outcome:'outcome',context:'context'}
function facetReferences(field){
  const context=data.value?.facet_context
  if(context?.applicability!=='current')return []
  return context.items.filter(row=>!['deferred','not_in_scope'].includes(row.use)
    && (row.is_core_object?'object':facetFields[row.source.key]||facetFields[row.source.relation])===field)
}
const relationLabels={original:'原关键词',synonym:'同义词（与原词一起检索）',broader:'上位词（范围更广）',narrower:'下位词（范围更窄）',related:'相关词（单独补查）'}
const sourceLabels={project_keyword:'项目关键词',graph:'知识图谱',model:'AI 建议',manual:'自行添加'}
const changeLabels={
  core_object:'研究对象',main_question:'研究问题',direction:'研究方向',core_keywords:'关键词',
  answers:'研究范围',pending_fields:'待回答的问题',boundary:'日期、语言或类型',conflicts:'冲突记录',
  candidates:'检索词',facet_decision_ref:'检索角度',facet_templates:'领域模板',facets:'检索角度',
  facet_review_required:'检索角度待确认',object_conflict:'研究对象不一致'
}
const modelStatusLabels={AVAILABLE:'已生成',DENIED:'未获许可',UNCONFIGURED:'暂未接入',FAILED:'生成失败',QUOTA_EXHAUSTED:'额度已用完，仍可使用知识图谱建议'}
const options={languages:{unlimited:'不限',zh:'中文',en:'英文',ja:'日文',de:'德文',fr:'法文',other:'其他'},literature_types:{unlimited:'不限',article:'研究论文',review:'综述',systematic_review:'系统综述',meta_analysis:'Meta分析',preprint:'预印本',conference:'会议论文',thesis:'学位论文',other:'其他'},patent_types:{unlimited:'不限',invention:'发明',utility_model:'实用新型',design:'外观设计',other:'其他'}}
function toggleBoundary(key,value,checked){let values=details.value.boundary[key];values=checked?(value==='unlimited'?['unlimited']:[...values.filter(v=>v!=='unlimited'),value]):values.filter(v=>v!==value);details.value.boundary[key]=values.length?values:['unlimited'];changed()}
const expanded=ref({})
const groups=computed(()=>{
  if(!data.value||!details.value)return []
  const keywords=data.value.scope.core_keywords
  return [...keywords.map(keyword=>({keyword,items:details.value.candidates.filter(item=>item.parent_keyword===keyword)})),
    {keyword:'历史或待调整关键词',items:details.value.candidates.filter(item=>!keywords.includes(item.parent_keyword))}].filter(group=>group.items.length)
})
function derived(group){const rank={synonym:0,narrower:1,broader:2,related:3,original:4};return group.items.filter(item=>item.source!=='project_keyword').sort((a,b)=>(rank[a.relation]??5)-(rank[b.relation]??5))}
function visible(group){return [...group.items.filter(item=>item.source==='project_keyword'),
  ...(expanded.value[group.keyword]?derived(group):derived(group).slice(0,5))]}
function changeKeywords(event){data.value.scope.core_keywords=event.target.value.split(/[,，;；\n]/).map(x=>x.trim()).filter(Boolean);changed()}
</script>
<template>
  <div class="panel-stack scope-workspace">
    <article class="card entry-card" v-if="data?.scope?.status==='draft'">
      <h3>先确定研究对象和问题</h3>
      <p v-if="confirmation" role="status">对象与问题 V{{confirmation.version}} · {{needsSave?'有未保存的修改':confirmation.applicability==='current'?'已确认':'请重新确认'}} </p>
      <p v-if="confirmation?.changes.length">变化项：{{[...new Set(confirmation.changes.map(key=>changeLabels[key]||'项目内容'))].join('、')}}。上次确认：{{confirmation.core_object}} · {{confirmation.main_question}}</p>
      <fieldset class="entry-grid main-question" :disabled="busy||project.role==='reviewer'">
        <label>核心研究对象<input v-model="core" maxlength="240" :placeholder="guidance.object"></label>
        <label>这次想回答的问题<textarea rows="3" v-model="question" maxlength="2000"></textarea></label>
        <p>确认这两项后，可在下方生成检索草稿。其他问题和检索词可以稍后补充。</p>
        <button class="primary" :disabled="!core.trim()||!question.trim()||dirty||data.facet_context?.applicability==='needs_revalidation'"
          @click="command('confirm_draft',{core_object:core,main_question:question})">确认研究对象和问题</button>
      </fieldset>
      <p v-if="dirty">请先保存详细设置中的修改，或在下方选择“保存修改并生成草稿”。</p>
    </article>
    <slot name="plan" :needs-save="needsSave" :can-prepare="!!canPrepare" :busy="busy||!data" :prepare="preparePlan"/>
    <p v-if="error" role="alert">{{error.message}} {{error.recovery}}</p>
    <details :open="readonly||dirty||!!error">
    <summary>{{readonly?'查看研究范围和检索词':'详细设置 · 回答五个问题、选择检索词、确认范围'}}</summary>
    <p v-if="!readonly" class="callout">保存回答后，可以请系统推荐检索词。遇到一词多义或不同来源说法不一致时，请逐条核对。</p>
    <p v-if="data?.facet_context">检索角度 V{{data.facet_context.ref.version}} · {{data.facet_context.applicability==='current'?'已保存，可在回答问题时参考':'建议有变化，请先检查检索角度'}}</p>
    <div v-if="data?.scope?.status==='draft'&&project.role!=='reviewer'"><p>知识图谱：{{data.providers.knowledge_graph==='AVAILABLE'?'有可参考的词':'没有找到相关词'}}；外部 AI：{{data.external_processing_allowed?'已允许':'未允许'}}。</p><button :disabled="busy||dirty" @click="setExternal(!data.external_processing_allowed)">{{data.external_processing_allowed?'撤回外部 AI 使用许可':'允许将已保存的研究内容发送给外部 AI'}}</button></div>
    <p v-if="suggestions" role="status">{{({ready:'建议已生成，请在下方选择。',UNCONFIGURED:'暂未接入 AI，你可以自行填写。',DENIED:'项目未允许使用外部 AI，你可以自行填写。',failed:'AI 暂时无法生成建议，请自行填写或重试。',pending:'正在生成建议，请稍后查看。',stale:'项目内容有变化，请重新生成建议。',QUOTA_EXHAUSTED:'AI 使用额度已用完，请自行填写。'})[suggestions.status]||'请稍后重新查看建议。'}}</p>
    <button v-if="!readonly" :disabled="busy||dirty" @click="recommend(false)">根据已保存的回答推荐检索词</button>
    <button v-if="!readonly&&suggestions" :disabled="busy||dirty" @click="recommend(true)">重新生成建议（可能消耗 AI 额度）</button>
    <button v-if="!readonly&&suggestions?.status==='pending'" :disabled="busy" @click="recommend()">查看生成进度（不消耗额度）</button>
    <div v-if="error" class="form-error" role="alert"><b>{{error.message}}</b><span>{{error.recovery}}</span><p v-if="error.code==='REVISION_CONFLICT'">你的修改还在。请先复制需要保留的内容，再载入最新版本并重新填写。</p><button v-if="dirty" :disabled="busy" @click="load(false)">载入已保存版本（会覆盖未保存的修改）</button><button v-else :disabled="busy" @click="load(false)">重新读取研究范围</button></div>
    <p role="status">{{busy?'正在同步…':needsSave?'你有未保存的修改':saved?'已保存':'尚未保存'}}</p>
    <template v-if="data&&details">
      <fieldset :disabled="busy||readonly" class="scope-fields">
        <article v-if="bulkTerms.length" class="card entry-card bulk">
          <h3>批量选择补充检索词</h3>
          <label v-for="item in bulkTerms" :key="item.id"><input type="checkbox" v-model="checked" :value="item.id">
            {{item.term}} · {{relationLabels[item.relation]}} · {{item.parent_keyword}} · {{item.source==='graph'?'知识图谱':item.source==='model'?'AI 建议':'自行添加'}}</label>
          <button :disabled="!selectedTerms.length" @click="command('save',{bulk_ids:selectedTerms.map(item=>item.id)})">确认所选 {{selectedTerms.length}} 个词</button>
        </article>
        <article class="card entry-card keywords">
          <h3>原始关键词</h3>
          <textarea aria-label="原始关键词" rows="2" :value="data.scope.core_keywords.join('，')" @change="changeKeywords" />
          <small v-if="!readonly">用逗号或换行分隔。修改后先保存草稿，再检查之前选过的词。</small>
        </article>
      </fieldset>
      <ScopeQuestions v-if="details.schema_version===2" :fields="details.research_fields" :labels="labels" :references="facetReferences" :guidance="guidance"
            :suggestions="suggestions" :readonly="readonly||busy" @changed="changed" @select="selectOption"/>
      <fieldset :disabled="busy||readonly" class="scope-fields">
        <template v-if="details.schema_version===2">
          <article class="card boundary-card">
            <h3>检索日期、语言和类型</h3>
            <div class="date-controls">
              <label>起始日期<input type="date" :value="details.boundary.start||''" @input="details.boundary.start=$event.target.value||null;changed()"></label>
              <label>结束日期<input type="date" :value="details.boundary.end||''" @input="details.boundary.end=$event.target.value||null;changed()"></label>
              <button type="button" @click="details.boundary.start=null;details.boundary.end=null;changed()">日期不限</button>
              <label>专利日期依据<select v-model="details.boundary.patent_date" @change="changed">
                <option value="publication">公开日期</option><option value="application">申请日期</option>
              </select></label>
            </div>
            <p>默认不限日期。起止当天都算在内。文献按发表日期筛选，日期不完整时请手动核对。</p>
            <div v-for="(choices,key) in options" :key="key" class="boundary-group">
              <h4>{{({languages:'语言',literature_types:'文献类型',patent_types:'专利类型'})[key]}}</h4>
              <div class="boundary-options">
                <label v-for="(label,value) in choices" :key="value">
                  <input type="checkbox" :checked="details.boundary[key].includes(value)" @change="toggleBoundary(key,value,$event.target.checked)">{{label}}
                </label>
              </div>
            </div>
            <div v-if="details.legacy_boundary"><p>以前设置的范围：{{details.legacy_boundary}}</p><label><input type="checkbox" v-model="details.legacy_boundary_reviewed" @change="changed">我已核对新旧范围，确认没有误删条件</label></div>
          </article>
          <article class="card entry-card"><h3>其他说明（第一次检索可留空）</h3><div class="entry-grid"><label v-for="field in ['include','exclude','resources']" :key="field">{{labels[field]}}<input v-model="details.answers[field]" maxlength="2000" @input="changed"></label></div></article>
        </template>
        <article v-for="group in (details.schema_version===2?[]:data.groups)" :key="group.id" class="card entry-card"><h3>{{group.title}}</h3><div class="form-grid"><label v-for="field in group.fields" :key="field">{{labels[field]}}<input v-model="details.answers[field]" maxlength="2000" @input="changed"></label></div></article>
        <article class="card entry-card candidates">
          <h3>按关键词选择检索词</h3>
          <p v-if="!readonly">同义词可和原词一起检索。范围更广或更窄的词可单独补查。请逐个选择使用、替换或不使用。</p>
          <p v-if="suggestions?.status==='ready'">知识图谱：{{suggestions.result.graph_status==='AVAILABLE'?'已查询':'没有找到相关词'}}；AI：{{modelStatusLabels[suggestions.result.model_status]||'状态待确认'}}。有歧义的词请逐个检查。</p>
          <section v-for="group in groups" :key="group.keyword">
            <h4>{{group.keyword}}（{{group.items.length}}）</h4>
            <div v-for="item in visible(group)" :key="item.id" class="scope-candidate">
              <div class="term">
                <template v-if="editable(item)">
                  <label>检索词<input v-model="item.term" maxlength="200" @input="changed"></label>
                  <label>对应的原关键词<input v-model="item.parent_keyword" @input="changed"></label>
                </template>
                <strong v-else>{{item.term}}</strong>
                <small v-if="group.keyword!==item.parent_keyword && !editable(item)">所属关键词：{{item.parent_keyword}}</small>
                <small>来源：{{sourceLabels[item.source]}}</small>
              </div>
              <label v-if="editable(item)">与原词的关系
                <select v-model="item.relation" @change="changed">
                  <option v-for="(label,key) in relationLabels" :key="key" :value="key">{{label}}</option>
                </select>
              </label>
              <span v-else class="relation">{{relationLabels[item.relation]}}</span>
              <label>如何处理
                <select v-model="item.decision" @change="changed">
                  <option value="pending">待选择</option>
                  <option value="accepted">使用</option>
                  <option v-if="item.source!=='project_keyword'" value="replaced">替换</option>
                  <option value="rejected">不使用</option>
                </select>
              </label>
              <label v-if="item.decision==='replaced'" class="full-row">改用这个词<input v-model="item.replacement" maxlength="200" @input="changed"></label>
              <div v-if="item.source==='graph'||item.source_position||item.definition||item.reason" class="full-row evidence">
                <small v-if="item.source==='graph'">概念：{{item.concept_id}} · 版本：{{item.graph_version}} · 许可：{{item.license}}</small>
                <small v-if="item.source_position">出处：{{item.source_position}}</small>
                <p v-if="item.definition">定义：{{item.definition}}</p>
                <p v-if="item.reason">理由：{{item.reason}}</p>
              </div>
              <p v-if="item.conflict" class="full-row warning">这个词可能有多种含义，或不同来源对它的解释不一致。请核对它与关键词的关系。</p>
              <label v-if="item.conflict" class="full-row check-line"><input type="checkbox" v-model="item.relation_reviewed" @change="changed">我已核对这个词与关键词的关系</label>
              <label v-if="item.conflict&&item.relation_reviewed" class="full-row">说明判断依据<textarea v-model="item.relation_review_reason" rows="3" maxlength="2000" @input="changed" /></label>
              <label v-if="item.review_required" class="full-row check-line"><input type="checkbox" @change="item.review_required=false;changed()">我已根据最新范围、知识图谱和权限重新检查这个词</label>
              <label v-if="['broader','narrower'].includes(item.relation)" class="full-row check-line"><input type="checkbox" v-model="item.variant_selected" @change="changed">用这个词单独补查，保留原检索词</label>
            </div>
            <button v-if="derived(group).length>5" @click="expanded[group.keyword]=!expanded[group.keyword]">{{expanded[group.keyword]?'收起':'显示其余 '+(derived(group).length-5)+' 项'}}</button>
          </section>
          <button v-if="!readonly" @click="addCandidate">自行添加检索词</button>
        </article>
        <article class="card entry-card">
          <div class="review-title"><h3>核对研究范围和检索词</h3><button v-if="!readonly" @click="addConflict">记录一处冲突</button></div>
          <div v-for="item in details.conflicts" :key="item.id" class="entry-grid">
            <label>哪里有冲突？<textarea rows="4" v-model="item.description" :readonly="data.scope.details.conflicts.some(old=>old.id===item.id)" @input="changed"></textarea></label>
            <label>如何处理？<textarea rows="4" v-model="item.resolution" @input="changed"></textarea></label>
          </div>
          <label>核对结果（确认范围时必填）
            <textarea rows="4" v-model="details.semantic_review" placeholder="例如，日期和筛选条件一致，已核对检索词的含义。" @input="changed"></textarea>
          </label>
        </article>
      </fieldset>
      <div class="sticky-actions"><span>范围 V{{data.scope.version}} · {{data.scope.status==='confirmed'?'已确认，修改请新建草稿':'草稿'}}</span><template v-if="project.role!=='reviewer'"><button v-if="data.scope.status==='confirmed'" :disabled="busy" @click="command('edit')">新建草稿并修改</button><template v-else><button :disabled="busy" @click="command('save')">保存草稿</button><button class="primary" :disabled="busy" @click="command('confirm')">确认研究范围</button></template></template></div>
    </template>
    </details>

    <slot :project="currentProject" :set-domains="domains=>suggestedDomains=domains"/>
    <details v-if="data?.scope?.status==='confirmed'" class="card">
      <summary>已有检索结果？导入记录并调整筛选条件</summary>
      <FeedbackPanel :key="data.scope.id" :project="project" :scope-id="data.scope.id" @saved="emit('saved',$event);load(false)" />
    </details>
    <details v-if="data?.history?.length" class="history">
      <summary>服务器版本历史（{{data.history.length}}）</summary>
      <details v-for="version in data.history" :key="version.id">
        <summary>V{{version.version}} · {{version.status==='confirmed'?'已确认':'草稿'}} {{version.confirmed_at||''}}</summary>
        <dl>
          <template v-for="(value,key) in version.details.answers" :key="key">
            <template v-if="value"><dt>{{labels[key]}}</dt><dd>{{value}}</dd></template>
          </template>
        </dl>
        <p v-for="item in version.details.candidates" :key="item.id">
          {{item.term}} · {{relationLabels[item.relation]}} · {{({accepted:'使用',pending:'待选择',rejected:'不使用',replaced:'替换为 '+item.replacement})[item.decision]}}
        </p>
        <p v-if="version.details.semantic_review">核对结果：{{version.details.semantic_review}}</p>
        <details><summary>查看检索词来源</summary>
          <p v-for="item in version.details.candidates" :key="item.id">{{item.term}} · {{sourceLabels[item.source]}} · 对应关键词 {{item.parent_keyword}}<span v-if="item.source_position"> · {{item.source_position}}</span></p></details>
      </details>
    </details>
  </div>
</template>
<style scoped>
.scope-fields{border:0;padding:0;margin:0;display:grid;gap:16px;min-width:0}
.scope-workspace,.scope-workspace>details{min-width:0;overflow-wrap:anywhere}
.scope-workspace>details:not(.history)>summary{padding:8px 0}
.scope-workspace>details>p{font-size:14px;margin:8px 0;line-height:1.55}
.scope-workspace>details>button{margin:4px 8px 4px 0}
.scope-workspace>details>.card,.scope-workspace>details>.scope-fields,.sticky-actions{margin-top:12px}
.sticky-actions{flex-wrap:wrap;gap:8px;padding:10px 12px}
.entry-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,200px),1fr));gap:4px 12px;border:0;padding:0;margin:0;min-width:0}
.entry-grid label{margin:6px 0}
.entry-grid>p,.entry-grid>button{grid-column:1/-1;justify-self:start}
.main-question>label{grid-column:1/-1}
.review-title{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px}
.review-title h3{margin:0}
.bulk label{display:flex;align-items:center;font-weight:400}
.keywords small{display:block;margin-top:6px}
.candidates{container-type:inline-size}
.candidates section{margin:10px 0}
.candidates h4{background:#f2f6f3;border-radius:6px;font-size:14px;padding:6px 10px;margin:0}
.scope-candidate{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr) 136px;align-items:center;gap:8px 12px;padding:8px 0}
.scope-candidate+.scope-candidate{border-top:1px solid var(--line)}
.scope-candidate label{margin:0}
.term{display:grid;gap:5px;min-width:0}
.relation,.evidence{font-size:14px;color:#49665e}
.full-row{grid-column:1/-1}
.scope-candidate .warning{color:#9b491a}
.evidence{display:grid;gap:4px;padding:8px 12px;background:#f5f8f6;border-radius:6px}
@container (max-width:510px){
  .scope-candidate{grid-template-columns:minmax(0,1fr) minmax(0,130px)}
  .term{grid-column:1/-1}
}
@container (max-width:250px){
  .scope-candidate{grid-template-columns:1fr}
}
.history{font-size:13px;color:#526961;border-top:1px solid var(--line);padding:12px 0 0;line-height:1.6}
.history summary{font-weight:500}
.history details{margin:8px 0 0 12px}
.history dl{display:grid;grid-template-columns:auto minmax(0,1fr);gap:4px 12px}
.history dd,.history p{margin:0}
.boundary-card{container-type:inline-size;min-width:0;padding:16px}
.boundary-card h3,.boundary-card h4,.boundary-card label{margin:0}
.boundary-card h4{font-size:14px;line-height:30px}
.boundary-card p{font-size:13px;margin:6px 0 10px}
.date-controls{display:flex;flex-wrap:wrap;gap:8px 12px;align-items:end;margin-top:12px}
.date-controls label{flex:1 1 145px;min-width:0;gap:4px}
.date-controls input,.date-controls select,.date-controls button{height:36px;padding:6px 9px;font-size:14px}
.date-controls input{min-width:0}
.date-controls select{border:1px solid #cbd8d1;border-radius:9px;background:white;color:var(--ink)}
.boundary-group{display:grid;grid-template-columns:80px minmax(0,1fr);gap:4px 12px;padding:6px 0;border-top:1px solid var(--line)}
.boundary-options{display:flex;flex-wrap:wrap;gap:2px 14px}
.boundary-options label{display:flex;align-items:center;gap:5px;min-height:30px;cursor:pointer}
.boundary-card input[type=checkbox]{width:16px;height:16px;margin:0;accent-color:var(--green)}
@container (max-width:420px){
  .boundary-group{grid-template-columns:1fr;gap:0}
  .date-controls{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));column-gap:8px}
  .date-controls input{font-size:13px;padding-inline:4px}
  .date-controls button{order:1}
  .date-controls label:last-child{grid-column:1}
  .boundary-options{gap:0 10px}
  .boundary-group{padding:4px 0}
}
@container (max-width:265px){
  .date-controls{grid-template-columns:1fr}
}
</style>
