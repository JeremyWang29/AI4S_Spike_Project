<script setup>
import {computed,ref} from 'vue'

const props=defineProps({plan:Object,source:Object,receipt:Object,disabled:Boolean})
const emit=defineEmits(['save','cancel','dirty','edit-source'])
const initial=props.source||props.plan
const spans=initial.input_snapshot.concept_spans
const groups=ref(initial.blocks.map(b=>({
  key:b.block_key,label:b.label,terms:b.term_refs.map(t=>({
    text:t.term,relation:t.relation,use:t.use??t.origin!=='vocabulary_suggestion',
    origin:t.origin,source:t.source,blocked:t.conflict||t.stale,subclass:t.subclass
  }))
})))
const tasks=ref(initial.tasks.map(t=>({key:t.task_key,groups:[...t.required_blocks],op:t.logical_ast.op||'AND'})))
const reason=ref('')
const relations={original:'原词',synonym:'同义词',broader:'上位词',narrower:'下位词',related:'相关词'}
const origins={graph:'知识图谱',model:'AI 建议',accepted_term:'已选词',vocabulary_suggestion:'旧模板建议',user_term:'研究内容'}
const extensions=['broader','narrower','related']
const selected=g=>g.terms.filter(t=>t.use)
const expression=g=>selected(g).map(t=>t.text.trim()).join(' 或 ')
const preview=t=>t.groups.map(k=>groups.value.find(g=>g.key===k)).filter(Boolean)
  .map(g=>'('+expression(g)+')').join(t.op==='AND'?' 且 ':' 或 ')
const suggestions=computed(()=>props.receipt?.result?.terms?.filter(t=>t.source==='model'&&
  !props.plan.input_snapshot.omitted?.includes(t.term)&&!groups.value.some(g=>g.terms.some(word=>word.text===t.term)))||[])
const issue=computed(()=>{
  if(!groups.value.length||!tasks.value.length)return '请保留至少一个词组和一项任务。'
  for(const group of groups.value){
    if(!group.label.trim()||!group.terms.length||group.terms.some(t=>!t.text.trim()))return '请补齐角度名称和词语，或移除空项。'
    if(new Set(group.terms.map(t=>t.text.trim().toLowerCase())).size!==group.terms.length)return '请合并同组中的重复词。'
    const used=selected(group)
    if(used.length>1&&used.some(t=>extensions.includes(t.relation)))return '请把上位词、下位词或相关词单独安排为补查词组。'
    if(new Set(used.map(t=>t.subclass).filter(Boolean)).size>1)return '相反的研究结果请分开检索。'
  }
  if(tasks.value.some(t=>!t.groups.length||t.groups.some(k=>!groups.value.some(g=>g.key===k&&selected(g).length))))
    return '每项任务至少选择一个有勾选词的词组。'
  return ''
})
function addGroup(term){
  const key=crypto.randomUUID()
  groups.value.push({key,label:term?.text||'',terms:[term||{text:'',use:true,relation:'original'}]})
  tasks.value.push({key:crypto.randomUUID(),groups:[key],op:'AND'})
  emit('dirty')
}
function removeGroup(group){
  const affected=tasks.value.filter(t=>t.groups.includes(group.key))
  if(affected.length&&!window.confirm('移除“'+group.label+'”会改变 '+affected.length+' 项任务，空任务将一起移除。继续吗？'))return
  groups.value=groups.value.filter(g=>g!==group)
  for(const t of affected)t.groups=t.groups.filter(k=>k!==group.key)
  tasks.value=tasks.value.filter(t=>t.groups.length)
  emit('dirty')
}
function addSuggestion(item){
  const term={text:item.term,relation:item.relation,use:true,origin:'model'}
  const group=groups.value.find(g=>g.terms.some(t=>t.text===item.parent_keyword))
  if(group&&item.relation==='synonym')group.terms.push(term)
  else addGroup(term)
  emit('dirty')
}
function split(group,word){
  group.terms=group.terms.filter(t=>t!==word)
  addGroup({...word,use:true})
}
function save(){
  const body={base_version:props.plan.version,content_fingerprint:props.plan.content_fingerprint,
    reason:reason.value,blocks:groups.value.map(g=>({key:g.key,label:g.label,
      terms:g.terms.map(({text,relation,use})=>({text,relation,use}))})),
    tasks:tasks.value.map(t=>({...t,groups:[...t.groups]}))}
  if(props.source)body.source_id=props.source.id
  if(props.receipt&&groups.value.some(g=>g.terms.some(t=>t.origin==='model'&&!t.source)))body.receipt_id=props.receipt.id
  emit('save',body)
}
</script>

<template>
  <fieldset :disabled="disabled" @input="emit('dirty')">
    <div v-if="spans" class="group">
      <b>研究内容拆分</b>
      <p v-for="(parts,field) in spans" :key="field">
        {{field==='core_object'?'研究对象':'研究问题'}} ·
        <span v-for="part in parts" :key="part.start" class="concept">{{part.term}} <small>{{part.role}}<template v-if="part.context"> · {{part.context.role}} {{part.context.term}}</template></small></span>
        <small v-if="!parts.length">请手动核对</small>
      </p>
      <small>保留原词组。新增概念需勾选并加入任务，才会用于检索组合。</small>
      <p v-for="(parent,term) in initial.input_snapshot.shared_terms" :key="term">
        {{term}}已由“{{parent}}”词组覆盖，无需重复补词。
      </p>
    </div>
    <div v-if="source" class="row">
      <b>以 {{new Date(source.created_at).toLocaleString()}} 的草稿为起点</b>
      <button @click="emit('cancel')">返回当前草稿</button>
    </div>
    <div v-if="suggestions.length" class="group">
      <b>AI 补充建议</b>
      <div class="row" v-for="item in suggestions" :key="item.id">
        <span>{{item.parent_keyword}} → {{item.term}} · {{relations[item.relation]}} · {{item.reason}}</span>
        <button :disabled="item.conflict" @click="addSuggestion(item)">{{item.conflict?'词义冲突，待核对':item.relation==='synonym'?'加入词组':'单独补查'}}</button>
      </div>
    </div>
    <div class="group" v-for="g in groups" :key="g.key">
      <div class="row">
        <input v-model="g.label" aria-label="检索角度" placeholder="检索角度" maxlength="240">
        <button v-if="g.terms.some(t=>t.relation==='synonym'&&!t.blocked)" @click="g.terms.forEach(t=>{if(t.relation==='synonym'&&!t.blocked)t.use=true});emit('dirty')">选中同义词</button>
        <button @click="removeGroup(g)">移除词组</button>
      </div>
      <div class="row" v-for="(word,index) in g.terms" :key="index">
        <input type="checkbox" v-model="word.use" :disabled="word.blocked" :aria-label="'使用'+word.text">
        <input v-model="word.text" aria-label="检索词" maxlength="200" placeholder="填写检索词" :disabled="word.blocked">
        <select v-model="word.relation" aria-label="词义关系" :disabled="word.blocked">
          <option v-for="(label,key) in relations" :key="key" :value="key">{{label}}</option>
        </select>
        <button v-if="word.origin==='graph'" type="button" @click="emit('edit-source',initial.input_snapshot.graph.find(r=>r.id===word.source))">修改来源词条</button>
        <small>{{word.blocked?'待核对':word.source==='scope.main_question'?'研究问题':word.source==='scope.core_object'?'研究对象':word.source==='manual'||!word.origin?'手填':origins[word.origin]}}</small>
        <button v-if="extensions.includes(word.relation)&&g.terms.length>1&&!word.blocked" @click="split(g,word)">单独补查</button>
        <button @click="g.terms.splice(index,1);emit('dirty')" :aria-label="'删除'+word.text">删除</button>
      </div>
      <button @click="g.terms.push({text:'',relation:'synonym',use:true});emit('dirty')">＋ 添加词语</button>
    </div>
    <button @click="addGroup()">＋ 新增检索角度</button>
    <h4>检索任务预览</h4>
    <div class="group" v-for="(task,index) in tasks" :key="task.key">
      <div class="row">
        <b>任务 {{index+1}}</b>
        <select v-model="task.op" aria-label="组间关系">
          <option value="AND">且 · 每组都要匹配</option><option value="OR">或 · 匹配任一组</option>
        </select>
        <button @click="tasks.splice(index,1);emit('dirty')">移除任务</button>
      </div>
      <div class="row"><label v-for="g in groups" :key="g.key"><input type="checkbox" v-model="task.groups" :value="g.key">{{g.label}}</label></div>
      <p>{{preview(task)}}</p>
    </div>
    <button @click="tasks.push({key:crypto.randomUUID(),groups:[],op:'AND'});emit('dirty')">＋ 添加任务</button>
    <div class="row">
      <input v-model="reason" placeholder="修改原因，方便以后回看" aria-label="修改原因" maxlength="500">
      <button class="primary" :disabled="!!issue||!reason.trim()" @click="save">保存为新版本</button>
    </div>
    <small v-if="issue" role="status">{{issue}}</small>
  </fieldset>
</template>

<style scoped>
fieldset{border:0;padding:0;margin:0;min-width:0}
.group{padding:12px;background:#f4f8f6;border-radius:10px;margin:10px 0}
.row{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin:8px 0}
.row input:not([type=checkbox]){flex:1 1 160px;width:auto;min-width:0}
.row input[type=checkbox]{width:auto;margin:0 6px 0 0}
.row label{display:flex;align-items:center;flex-direction:row;gap:2px}
.row select{width:auto;max-width:100%}
.row button,.group>button{padding:6px 10px;font-size:13px}
.group p{overflow-wrap:anywhere;margin:6px 0}
.concept{display:inline-block;padding:3px 8px;background:white;border-radius:6px;margin:3px 4px}
small{color:#526961}
</style>
