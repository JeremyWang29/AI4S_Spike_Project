<script setup>
import {computed,ref} from 'vue'
import {fields,fieldValue,differences,pathOf} from '../graphTerms.js'
import {api} from '../api.js'
const props=defineProps({item:Object,admin:Boolean})
const emit=defineEmits(['updated','resume'])
const assigned=ref(props.item.reviewer), consent=ref(false), busy=ref(false), error=ref('')
const decisions=ref(props.item.items.map(()=>({decision:'',note:'',field:'source_position'})))
const relation={synonym:'同义词',broader:'上位词',narrower:'下位词',related:'相关词'}
const preview=computed(()=>{
  const terms=new Map()
  for(const {change} of props.item.items){
    if(change.op==='remove')continue
    const group=terms.get(change.parent_keyword)||{synonyms:new Set([change.parent_keyword]),extensions:new Set()}
    group[change.relation==='synonym'?'synonyms':'extensions'].add(change.term)
    terms.set(change.parent_keyword,group)
  }
  return [...terms.values()].map(group=>[...group.synonyms].join(' OR ')+(group.extensions.size?' · 可单独补查：'+[...group.extensions].join('、'):''))
})
const sections=computed(()=>{
  const grouped=new Map()
  props.item.items.forEach((entry,i)=>{
    const word=(entry.change.parent_keyword||entry.before.parent_keyword)
    const key=entry.group?'一起审核 · '+entry.group:word
    if(!grouped.has(key))grouped.set(key,[])
    grouped.get(key).push({entry,i})
  })
  return grouped
})
const label={approve:'通过',return:'退回补充',reject:'拒绝'}
function describe(row){
  return row?[row.parent_keyword,relation[row.relation],row.term,row.source_position,row.definition].filter(Boolean).join(' · '):'无'
}
async function act(action){
  busy.value=true
  error.value=''
  try{
    await api.reviewAction(props.item.id,{action,revision:props.item.revision,username:assigned.value,
      decisions:decisions.value,license_confirmed:consent.value})
    emit('updated')
  }catch(e){error.value=e.message}finally{busy.value=false}
}
</script>
<template>
 <details class="request">
  <summary>{{item.label}} · {{item.reason||'未填写原因'}} · {{item.items.length}} 条修改 · {{item.author}} · {{item.shared?'共享图谱':'项目图谱'}}</summary>
  <p>审核人：{{item.reviewer||'待分配'}}</p>
  <details v-if="item.mine&&preview.length"><summary>预览本次修改涉及的词组</summary><p v-for="group in preview" :key="group">{{group}}</p></details>
  <p v-if="item.version">生效图谱版本：{{item.version}}</p>
  <fieldset :disabled="busy">
   <div v-if="admin&&item.status==='pending'"><label>审核人账号<input v-model="assigned"></label><button @click="act('assign')">分配审核人</button></div>
   <section v-for="[title,entries] in sections" :key="title"><h4>{{title}} · {{entries.length}} 条修改</h4><article v-for="{entry,i} in entries" :key="i">
    <b>{{pathOf(entry.before||entry.change)}}</b>
    <p v-for="k in differences(entry.before,entry.change.op==='remove'?null:entry.change)" :key="k">{{fields[k]}}：{{fieldValue(entry.before,k)}} → <strong>{{fieldValue(entry.change,k)}}</strong></p>
    <details><summary>来源与说明</summary><p>{{(entry.change.source_position||entry.before?.source_position)}} · {{entry.change.definition??entry.before?.definition}}</p></details>
    <p v-if="'conflict_current' in entry">当前值：{{describe(entry.conflict_current)}}</p>
    <p v-if="entry.group">一起审核：{{entry.group}}</p>
    <p v-if="entry.decision">{{label[entry.decision]}} {{entry.note}}</p>
    <template v-if="item.assigned&&item.status==='pending'">
     <label>审核结论<select v-model="decisions[i].decision"><option value="">请选择</option><option v-for="(name,key) in label" :value="key">{{name}}</option></select></label>
     <label v-if="decisions[i].decision==='return'">需补充的字段<select v-model="decisions[i].field"><option v-for="(title,k) in fields" :value="k">{{title}}</option></select></label>
     <label>审核意见<input v-model="decisions[i].note" maxlength="500"></label>
    </template>
   </article></section>
   <template v-if="item.assigned&&item.status==='pending'">
    <label v-if="item.shared"><input type="checkbox" v-model="consent">已核实来源许可与共享发布资格</label>
    <button @click="act('review')">提交审核结论</button>
   </template>
   <template v-if="item.mine">
    <button v-if="['pending','partial'].includes(item.status)" @click="act('withdraw')">撤回申请</button>
    <button v-if="item.status==='partial'" @click="act('confirm')">确认通过项并生效</button>
    <button v-if="['draft','returned','withdrawn','conflict'].includes(item.status)||(item.status==='published'&&item.items.some(i=>i.decision==='return'))" @click="emit('resume',item)">{{item.items.some(i=>i.decision==='return')?'处理退回项':'继续编辑'}}</button>
   </template>
  </fieldset>
  <p v-if="error" role="alert">{{error}}</p>
  <small v-for="event in item.events" :key="event.revision">{{new Date(event.time).toLocaleString()}} · {{event.actor}} · {{event.action}}<br></small>
 </details>
</template>
<style scoped>
.request{padding:12px 0;border-bottom:1px solid var(--line)}summary{cursor:pointer}fieldset{border:0;padding:0}article{border-top:1px solid var(--line)}button{margin:4px}
</style>

