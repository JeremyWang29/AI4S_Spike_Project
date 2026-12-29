<script setup>
import {watch,onBeforeUnmount,ref} from 'vue'
import {searchPlanController} from '../searchPlanController.js'
import {api} from '../api.js'
const props=defineProps({project:{type:Object,required:true}})
const {plans,inputs,error,busy,title,load,create,reset,dispose}=searchPlanController({api,project:()=>props.project})
function logic(node){return node.type==='block'?node.ref:`(${node.children.map(logic).join(` ${node.op} `)})`}
const answers=ref({})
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
  <section class="card search-plan-draft" aria-label="2B检索方案草稿">
    <h3>检索块与方案草稿</h3>
    <p><strong>待追问／待确认／不可执行</strong> · 当前仅保存拆分建议，尚未批准方案或执行检索。</p>
    <p v-if="error" role="alert">{{error.message}} · {{error.recovery}}</p>
    <label v-if="!inputs?.confirmation_id">研究题目（可选；默认使用项目名称）<textarea rows="2" v-model="title" maxlength="2000" :placeholder="project.name" /></label>
    <div class="actions"><button @click="load" :disabled="busy">刷新服务端草稿</button><button class="primary" @click="create" :disabled="busy||!inputs||project.role==='reviewer'">{{busy?'读取／保存中…':'生成并保存草稿'}}</button></div>
    <p v-if="!plans.length&&!busy">确认对象和主问题后可生成草稿。</p>
    <article v-for="plan in plans" :key="plan.id">
      <h4>草稿 V{{plan.version}} · {{plan.applicability==='current'?'当前输入适用':'输入已变化，需重新核查'}}</h4>
      <p v-if="plan.input_snapshot.scope.confirmation">草稿确认 V{{plan.input_snapshot.scope.confirmation.version}} · 核心对象 {{plan.input_snapshot.scope.content.core_object}} · 正式词表待确认</p>
      <p class="meta">服务器保存 · 范围 V{{plan.scope_version}} · <span v-if="plan.concept_version">概念 V{{plan.concept_version}} · </span>模板 {{plan.template_id}} V{{plan.template_version}}</p>
      <p>原始题目：{{plan.input_snapshot.research_title}}（{{plan.input_snapshot.title_source}}）</p>
      <div class="blocks">
      <details v-for="block in plan.blocks" :key="block.block_key"><summary>{{block.block_key}} · {{block.label}}（{{block.facet_type}}）</summary>
        <ul><li v-for="(span,index) in block.source_spans" :key="index">{{span.source}}：「{{span.fragment}}」</li></ul>
        <ul><li v-for="(term,index) in block.term_refs" :key="index">{{term.term}} · {{term.origin}} · {{term.relation}} <span v-if="term.subclass">· {{term.subclass==='resistance'?'抵抗子类':'敏感性子类'}}</span></li></ul>
        <p v-if="block.relation_hypotheses.length">关系待核查：{{block.relation_hypotheses.map(h=>h.marker).join('、')}}；不代表已证实机制或复合体。</p>
      </details>
      </div>
      <h4>任务矩阵（块内 OR；可选词不得隐性 AND）</h4>
      <ul class="tasks"><li v-for="task in plan.tasks" :key="task.task_key"><b>{{task.task_key}} · {{task.purpose}}</b><p class="logic">{{logic(task.logical_ast)}} · {{task.output_partition==='target_disease_main'?'目标疾病主集':'跨疾病补充集'}}</p><p v-if="task.expansion_conditions.length">条件：{{task.expansion_conditions.join('；')}}</p></li></ul>
      <div v-for="task in plan.tasks" :key="task.task_key">
        <template v-if="plan.task_reviews?.[task.task_key]?.questions.length">
          <h4>{{task.task_key}} · {{plan.task_reviews[task.task_key].blocked?'需复核':'已记录回答'}}</h4>
          <div class="question" v-for="q in plan.task_reviews[task.task_key].questions" :key="q.id">
            <p>{{q.message}}</p><p v-if="q.answer">{{q.answer}}</p>
            <template v-else-if="project.role!=='reviewer'&&plan.applicability==='current'">
              <label>本任务的处理决定<textarea rows="3" v-model="answers[q.id]" maxlength="2000" /></label>
              <button :disabled="busy||!answers[q.id]?.trim()" @click="reply(plan,task,q)">保存本项回答</button>
            </template>
          </div>
        </template>
      </div>
      <h4>方案执行批次</h4>
      <ul><li v-for="batch in plan.batches" :key="batch.batch_key">{{batch.batch_key==='initial'?'首批（计划中）':'后续条件批次（计划中）'}}：{{batch.task_refs.join('、')}} · {{batch.activation_conditions.join('；')}}</li></ul>
      <h4>未决项</h4><ul><li v-for="(item,index) in plan.unresolved_items" :key="index">{{item.message}}<span v-if="item.marker">（{{item.marker}}）</span></li></ul>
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
