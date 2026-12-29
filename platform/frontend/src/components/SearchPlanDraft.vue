<script setup>
import {watch,onBeforeUnmount,ref,nextTick} from 'vue'
import {searchPlanController,taskScopeLabel} from '../searchPlanController.js'
import {api} from '../api.js'
const props=defineProps({project:{type:Object,required:true},needsSave:Boolean,canPrepare:Boolean,scopeBusy:Boolean,prepare:Function})
const {plans,inputs,error,busy,title,load,create,reset,dispose}=searchPlanController({api,project:()=>props.project})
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
  if(!props.needsSave)return create()
  preparing.value=true
  try{
    if(!await props.prepare())return
    await nextTick()
    await load()
    if(!props.needsSave&&inputs.value)await create()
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
    <p>系统会把研究问题拆成几组检索词，建议如何组合。请核对词组和检索任务。保存草稿后，系统不会自动检索。</p>
    <p v-if="error" role="alert">{{error.message}} {{error.recovery}}</p>
    <p v-if="needsSave" role="status">当前草稿基于上次保存的内容。生成新草稿前将保存修改，并按需确认研究对象和问题。</p>
    <p v-if="needsSave&&!canPrepare">请先核对研究对象、问题和检索角度，处理上方提示后再生成草稿。</p>
    <label v-if="inputs&&!inputs.confirmation_id&&!needsSave">研究题目（可选；默认使用项目名称）<textarea rows="2" v-model="title" maxlength="2000" :placeholder="project.name" /></label>
    <div class="actions">
      <button @click="load" :disabled="busy||preparing||scopeBusy">重新读取草稿</button>
      <button class="primary" @click="generate" :disabled="busy||preparing||scopeBusy||project.role==='reviewer'||(needsSave?!canPrepare:!inputs)">
        {{busy||preparing?'读取／保存中…':needsSave?'保存修改并生成草稿':'生成并保存草稿'}}
      </button>
    </div>
    <p v-if="!plans.length&&!busy&&inputs&&!needsSave&&project.role!=='reviewer'">点击“生成并保存草稿”查看建议的检索词组。</p>
    <article v-for="plan in plans" :key="plan.id">
      <h4>草稿 V{{plan.version}} · {{plan.applicability!=='current'?'研究内容已变，请重新核对':needsSave?'基于上次保存的内容':'与当前研究范围一致'}}</h4>
      <p v-if="plan.input_snapshot.scope.confirmation">对象与问题 V{{plan.input_snapshot.scope.confirmation.version}} · 研究对象 {{plan.input_snapshot.scope.content.core_object}} · 检索词仍需确认</p>
      <p class="meta">研究范围 V{{plan.scope_version}} · <span v-if="plan.concept_version">检索词表 V{{plan.concept_version}} · </span>{{plan.template_id==='life_science'?'生命科学模板':'研究模板'}} V{{plan.template_version}}</p>
      <p>研究题目：{{plan.input_snapshot.research_title}}（{{sourceLabel(plan.input_snapshot.title_source)}}）</p>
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
      <h4>建议的检索顺序</h4>
      <ul><li v-for="batch in plan.batches" :key="batch.batch_key">{{batch.batch_key==='initial'?'先查':'再补查'}}：{{batch.task_refs.join('、')}} · {{batch.batch_key==='initial'?'回答相关问题并确认方案后再检索。':'导入首批结果后，由你决定是否补查。'}}</li></ul>
      <h4>还需要核对的内容</h4><ul><li v-for="(item,index) in plan.unresolved_items" :key="index">{{reviewText(item)}}<span v-if="item.marker">（{{item.marker}}）</span></li></ul>
    </article>
  </section>
</template>


<style scoped>
.search-plan-draft {container-type:inline-size}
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
