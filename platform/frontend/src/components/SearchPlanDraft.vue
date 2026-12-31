<script setup>
const emit=defineEmits(['edit-source'])
import {watch,onBeforeUnmount,ref,nextTick,computed} from 'vue'
import DraftEditor from './DraftEditor.vue'
import {searchPlanController,taskScopeLabel} from '../searchPlanController.js'
import {api} from '../api.js'
const props=defineProps({project:{type:Object,required:true},needsSave:Boolean,canPrepare:Boolean,scopeBusy:Boolean,prepare:Function,
  scopeData:Object,core:String,question:String})
const {currentPlan,history,inputs,error,busy,title,load,create,revise,reset,dispose}=searchPlanController({api,project:()=>props.project})
const source=ref(null), receipt=ref(null), modelMessage=ref(''), editing=ref(false), dirty=ref(false)
const editable=computed(()=>props.project.role!=='reviewer'&&currentPlan.value?.applicability==='current'&&!props.needsSave)
const savedAt=p=>new Date(p.created_at).toLocaleString('zh-CN',{hour12:false})
const changes=computed(()=>{
  const plan=currentPlan.value
  if(!plan)return ''
  const scope=plan.input_snapshot.scope.content
  const diffs=[]
  if(scope.core_object&&props.core!==scope.core_object)diffs.push('研究对象由“'+scope.core_object+'”改为“'+props.core+'”')
  if(scope.main_question&&props.question!==scope.main_question)diffs.push('问题由“'+scope.main_question+'”改为“'+props.question+'”')
  if(diffs.length)return diffs.join('，')+'。请更新草稿。'
  if(props.needsSave||plan.applicability!=='current'){
    const labels={core_keywords:'关键词',answers:'研究范围',candidates:'检索词',facets:'检索角度',boundary:'时间或文献类型'}
    const fields=props.scopeData?.draft_confirmation?.changes?.map(k=>labels[k]).filter(Boolean)
    return (fields?.length?fields.join('、'):'研究内容或词语来源')+'有变化，请更新草稿。'
  }
  return ''
})
watch(()=>currentPlan.value?.id,()=>{
  source.value=null
  receipt.value=null
  modelMessage.value=''
  editing.value=currentPlan.value?.template_id==='general'
  dirty.value=false
})
async function supplement(plan,retry=false){
  if(!plan?.input_snapshot.missing?.length||!inputs.value?.confirmation_id)return
  const id=plan.id
  const revision=props.project.revision
  modelMessage.value='正在补充缺少的检索词，你可以继续编辑。'
  try{
    const data=await api.suggestions(props.project.id,{draft_id:id,expected_revision:revision,
      ...(retry?{regenerate_key:crypto.randomUUID()}:{})})
    if(currentPlan.value?.id!==id||props.project.revision!==revision)return
    if(data.status==='ready')receipt.value=data
    modelMessage.value=({AVAILABLE:'请核对 AI 补充的词语。',FAILED:'AI 暂时无法补词，可手动添加。',
      DENIED:'未允许外部 AI 处理项目内容，可手动添加。',UNCONFIGURED:'暂未接入 AI，可手动添加。',
      QUOTA_EXHAUSTED:'已用完 AI 额度，可手动添加。'})[data.result?.model_status]||
      (data.status==='pending'?'还在生成，稍后可查看进度。':'研究内容已变化，请重新生成。')
  }catch{
    if(currentPlan.value?.id===id)modelMessage.value='补词失败，可以继续编辑。'
  }
}
function editSource(row){
  if(row&&(!dirty.value||window.confirm('离开将放弃检索草稿中尚未保存的修改。继续吗？')))emit('edit-source',row)
}
function startEdit(old=null){
  if(dirty.value&&!window.confirm('放弃尚未保存的修改？'))return
  source.value=old
  editing.value=true
  dirty.value=false
}
const facets={entity:'研究对象',disease:'疾病',mechanism:'机制',intervention:'干预方式',outcome:'研究结果',unresolved:'待确认'}
const relations={original:'原词',synonym:'同义词',broader:'范围更广',narrower:'范围更窄',related:'相关词'}
const purposes={
  '概念定位，待确认任务组合':'单独查这一组词',
  '疾病与机制背景覆盖':'了解疾病和相关机制',
  '核心实体与目标疾病定位':'查找研究对象与目标疾病的关联',
  '高度重合线索（不代表机制成立）':'查找同时涉及多个主题的研究',
  '已确认扩展／聚焦变体':'用范围更广或更窄的词补查',
  '跨疾病机制配对补查':'补查两者之间的关系'
}

function sourceLabel(source){
  const labels={
    'project.name':'项目名称',research_title_override:'自填题目','scope.main_question':'研究问题',
    'scope.direction':'研究方向','scope.answers.object':'研究对象','scope.answers.mechanism':'核心机制',
    'scope.answers.method':'方法或干预','scope.answers.outcome':'主要结局','scope.answers.context':'场景或人群',
    'concept.typed_terms':'已选检索词'
  }
  if(source.startsWith('scope.core_keywords.'))return '原始关键词'
  if(source.startsWith('concept.terms.'))return '已选检索词'
  return labels[source]||'研究内容'
}

function logic(node,blocks){
  if(node.type==='block')return blocks.find(block=>block.block_key===node.ref)?.label||node.ref
  const joiner=node.op==='AND'?' 且 ':node.op==='OR'?' 或 ':' '+node.op+' '
  return '('+node.children.map(child=>logic(child,blocks)).join(joiner)+')'
}

function reviewText(item){
  if(item.code==='TERM_VARIANT_CONFIRMATION_REQUIRED')return '请决定是否用这个词单独补查：'+item.term
  if(item.code==='TERM_PARENT_BLOCK_UNRESOLVED')return '请确认这个同义词应归到哪组：'+item.term
  const prompts={
    RELATION_UNVERIFIED:'请核实研究内容中提到的关系是否有证据支持',
    DECOMPOSITION_REVIEW_REQUIRED:'请检查是否漏了重要概念，每项检索是否符合研究问题。',
    SCOPE_FILTER_MAPPING_PENDING:'日期、语言和筛选条件已保存，但尚未用于检索。请在检索前核对。',
    TITLE_KEYWORD_CONFLICT:'题目和关键词指向不同的研究对象，请确认要研究哪一个。',
    RESEARCH_OBJECT_CONFLICT:'题目、关键词或研究范围涉及不同疾病，请确认要研究哪些疾病。'
  }
  return prompts[item.code]||item.message.replace('核心分面','主要检索角度').replace('请明确本轮边界','请确认这次要研究什么').replace('请核对检索边界','请核对检索范围')
}
const answers=ref({})
const preparing=ref(false)
async function generate(){
  if(preparing.value||busy.value||props.scopeBusy)return
  if(dirty.value&&!window.confirm('重新生成会放弃尚未保存的修改，继续吗？'))return
  preparing.value=true
  try{
    if(props.needsSave){
      if(!await props.prepare())return
      await nextTick()
      await load()
    }
    if(!props.needsSave&&inputs.value){
      const plan=await create()
      if(plan)supplement(plan)
    }
  }finally{preparing.value=false}
}

function termGroups(block){
  const groups=new Map()
  for(const ref of block.term_refs){
    const key=ref.subclass||'general'
    if(!groups.has(key))groups.set(key,new Map())
    const terms=groups.get(key)
    const normalized=ref.term.trim().toLowerCase()
    if(!terms.has(normalized))terms.set(normalized,{term:ref.term,sources:new Set()})
    const source=ref.origin==='vocabulary_suggestion'?'模板建议':sourceLabel(ref.source)
    const relation=key==='general'?relations[ref.relation]:null
    terms.get(normalized).sources.add([source,relation].filter(Boolean).join(' · '))
  }
  return groups
}
const groupLabels={resistance:'放疗抵抗',sensitivity:'放疗敏感性',general:'其他表达'}
async function reply(plan,task,q){
  if(busy.value||!answers.value[q.id]?.trim())return
  busy.value=true
  try{
    await api.answerTask(plan.id,{task_key:task.task_key,question_id:q.id,answer:answers.value[q.id],
      expected_revision:props.project.revision,fingerprint:plan.content_fingerprint},q.id)
    await load()
  }catch(e){error.value=e}finally{busy.value=false}
}
watch(()=>[props.project.id,props.project.scope_version,props.project.scope_status,props.project.revision],(next,previous)=>{if(!previous||next[0]!==previous[0])reset();else load()},{immediate:true})
onBeforeUnmount(dispose)
</script>

<template>
  <section class="card search-plan-draft" aria-label="检索方案草稿">
    <h3>检索方案草稿</h3>
    <p>优先使用知识图谱。{{scopeData?.providers?.ai==='AVAILABLE'?'缺少的词由 AI 补充。':'缺少的词可手动添加。'}}勾选后才会用于任务预览。</p>
    <p v-if="error&&!needsSave" role="alert">{{error.message}} {{error.recovery}}</p>
    <p v-if="changes" role="status">{{changes}}</p>
    <p v-if="needsSave&&!canPrepare">{{!core?.trim()||!question?.trim()?'请先填写研究对象和问题。':'请先处理上方提示，再生成草稿。'}}</p>
    <label v-if="inputs&&!inputs.confirmation_id&&!needsSave">研究题目（可选；默认使用项目名称）<textarea rows="2" v-model="title" maxlength="2000" :placeholder="project.name" /></label>
    <div class="actions">
      <button @click="load" :disabled="busy||preparing||scopeBusy">重新读取草稿</button>
      <button class="primary" @click="generate" :disabled="busy||preparing||scopeBusy||project.role==='reviewer'||(needsSave?!canPrepare:!inputs)">
        {{busy||preparing?'读取／保存中…':currentPlan?'更新检索草稿':'确认并生成检索草稿'}}
      </button>
    </div>
    <article v-for="plan in currentPlan?[currentPlan]:[]" :key="plan.id">
      <h4>上次保存 · {{savedAt(plan)}}</h4>
      <p v-if="plan.input_snapshot.scope.content.core_object">研究对象 {{plan.input_snapshot.scope.content.core_object}}</p>
      <p>{{plan.input_snapshot.research_title}}</p>
      <details class="meta"><summary>查看生成依据</summary>
        <p>草稿第 {{plan.version}} 版 · 范围第 {{plan.scope_version}} 版 · {{plan.template_id==='life_science'?'原生命科学规则':'通用词组'}}第 {{plan.template_version}} 版</p>
        <p v-if="plan.input_snapshot.reason">{{plan.input_snapshot.reason}}</p>
        <p v-if="plan.input_snapshot.source_id">以历史草稿第 {{history.find(h=>h.id===plan.input_snapshot.source_id)?.version}} 版为起点</p>
        <p v-for="row in plan.input_snapshot.graph" :key="row.id">{{row.term}} · {{row.graph_version}} · {{row.source_position}} <button @click="editSource(row)">修改来源词条</button></p>
      </details>
      <p v-if="modelMessage&&editable&&scopeData?.providers?.ai==='AVAILABLE'" role="status">{{modelMessage}}</p>
      <button v-if="editable&&plan.input_snapshot.missing?.length&&inputs?.confirmation_id&&scopeData?.providers?.ai==='AVAILABLE'&&!modelMessage.includes('正在')"
        @click="supplement(plan,receipt?.result?.model_status==='FAILED')">{{receipt?.result?.model_status==='FAILED'?'重试 AI 补词':'查看补词建议'}}</button>
      <button v-if="editable&&!editing" @click="startEdit()">修改词组和任务</button>
      <details v-for="diff in plan.graph_differences" :key="diff.anchor"><summary>{{diff.anchor}} 的图谱推荐有变化，查看差异</summary>
        <p v-if="diff.added.length">新增：{{diff.added.join('、')}}</p><p v-if="diff.removed.length">移除：{{diff.removed.join('、')}}</p>
        <p v-if="diff.revised.length">关系或来源已修订：{{diff.revised.join('、')}}</p><button :disabled="busy||project.role==='reviewer'" @click="generate">采用并生成新版</button></details>
      <DraftEditor v-if="editing" :key="source?.id||plan.id" :plan="plan" :source="source" :receipt="receipt"
        :disabled="busy||scopeBusy||!editable" @edit-source="editSource" @dirty="dirty=true" @save="revise" @cancel="startEdit()"/>
      <template v-else>
      <p>展开词组查看来源和建议用词。同一组中匹配任意一个词即可。</p>
      <div class="blocks">
      <details v-for="block in plan.blocks" :key="block.block_key"><summary>{{block.block_key}} · {{block.label}}（{{facets[block.facet_type]||'待确认'}}）</summary>
        <p v-if="block.term_refs.some(term=>term.subclass)">放疗抵抗和放疗敏感性是不同的研究结局。请核对本次需要检索哪一种。</p>
        <div v-for="[key,terms] in termGroups(block)" :key="key">
          <h4 v-if="key!=='general'||block.term_refs.some(term=>term.subclass)">{{groupLabels[key]||key}}</h4>
          <ul><li v-for="term in terms.values()" :key="term.term">{{term.term}}</li></ul>
          <details class="sources">
            <summary>查看词语来源</summary>
            <ul><li v-for="term in terms.values()" :key="term.term">{{term.term}} · {{[...term.sources].join('、')}}</li></ul>
          </details>
        </div>
        <p v-if="block.relation_hypotheses.length">研究内容中提到的关系：{{block.relation_hypotheses.map(h=>h.marker).join('、')}}。请查阅证据，确认这种关系是否成立。</p>
      </details>
      </div>
      <h4>每次检索要用哪些词组？</h4>
      <p>“且”表示每组都要匹配，“或”表示至少匹配一组。</p>
      <ul class="tasks">
        <li v-for="task in plan.tasks" :key="task.task_key">
          <b>{{task.task_key}} · {{purposes[task.purpose]||task.purpose}}</b>
          <p class="logic">{{logic(task.logical_ast,plan.blocks)}} · {{taskScopeLabel(task,plan.blocks)}}</p>
          <p v-if="task.expansion_conditions.length">{{task.expansion_conditions.map(condition=>condition.replace('父关键词：','原关键词：').replace('首批结果回传后确认机制补查需求','导入首批结果后，再决定是否补查机制。')).join('；')}}</p>
        </li>
      </ul>
      </template>
      <div v-for="task in plan.tasks" :key="task.task_key">
        <template v-if="plan.task_reviews?.[task.task_key]?.questions.length">
          <h4>{{task.task_key}} · {{plan.task_reviews[task.task_key].blocked?'请核对以下问题':'已记录回答'}}</h4>
          <div class="question" v-for="q in plan.task_reviews[task.task_key].questions" :key="q.id">
            <p>{{reviewText(q)}}</p><p v-if="q.answer">{{q.answer}}</p>
            <template v-else-if="project.role!=='reviewer'&&plan.applicability==='current'&&!needsSave">
              <label>你的回答<textarea rows="3" v-model="answers[q.id]" maxlength="2000" /></label>
              <button :disabled="busy||!answers[q.id]?.trim()" @click="reply(plan,task,q)">保存回答</button>
            </template>
          </div>
        </template>
      </div>
      <template v-if="!editing">
      <h4>建议的检索顺序</h4>
      <ul><li v-for="batch in plan.batches" :key="batch.batch_key">{{batch.batch_key==='initial'?'先查':'再补查'}}：{{batch.task_refs.join('、')}} · {{batch.batch_key==='initial'?'回答相关问题并确认方案后再检索。':'导入首批结果后，由你决定是否补查。'}}</li></ul>
      <h4>还需要核对的内容</h4><ul><li v-for="(item,index) in plan.unresolved_items" :key="index">{{reviewText(item)}}<span v-if="item.marker">（{{item.marker}}）</span></li></ul>
      </template>
    </article>
    <details v-if="history.length" class="history">
      <summary>历史草稿（{{history.length}}）</summary>
      <details v-for="old in history" :key="old.id">
        <summary>{{savedAt(old)}} · 第 {{old.version}} 版 · {{old.input_snapshot.reason||'生成草稿'}}</summary>
        <p>{{old.input_snapshot.research_title}}</p>
        <p v-for="group in old.blocks" :key="group.block_key">{{group.label}} · {{group.term_refs.filter(t=>t.use!==false).map(t=>t.term).join('、')}}</p>
        <button v-if="editable" @click="startEdit(old)">以这版为起点</button>
      </details>
    </details>
  </section>
</template>


<style scoped>
.search-plan-draft {container-type:inline-size}
.history,.meta {font-size:13px;color:#526961;margin:12px 0}
.history details {margin-top:8px}
.actions {display:flex;flex-wrap:wrap;gap:8px;justify-content:flex-end}
article {margin-top:16px;border-top:1px solid var(--line);padding-top:14px}
h4 {margin:16px 0 8px;font-size:15px}
article>h4:first-child {margin-top:0;font-size:16px}
article .meta {font-size:13px}
.blocks {display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:8px;align-items:start;margin:12px 0}
.blocks details {background:#f5f8f6;border-radius:8px;padding:10px 12px;font-size:14px;min-width:0}
.blocks details[open] {grid-column:1/-1}
.blocks .sources {padding:0;font-size:13px;color:#526961}
.sources summary {font-weight:500}
ul {padding-left:20px;margin:6px 0;line-height:1.6;font-size:14px}
.tasks {list-style:none;padding:0}
.tasks li {display:grid;grid-template-columns:1fr 1fr;align-items:start;gap:6px 12px;padding:9px 0;border-bottom:1px solid var(--line)}
.tasks p {margin:0;grid-column:1/-1}
.tasks .logic {grid-column:2;color:var(--green-2)}
.question {padding:12px;background:#f5f8f6;border-radius:8px;margin-top:8px}
.question p:first-child {margin-top:0;color:var(--ink)}
@container (max-width:480px) {
  .tasks li {grid-template-columns:1fr}
  .tasks .logic {grid-column:1}
  .actions {justify-content:flex-start}
}
</style>
