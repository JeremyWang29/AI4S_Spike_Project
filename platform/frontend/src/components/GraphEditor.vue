<script setup>
import {computed,nextTick,onMounted,onBeforeUnmount,ref} from 'vue'
import {api} from '../api.js'
import {relations,fields,pathOf,fieldValue,differences,valuesOf,applyEntries,serialize,conceptRows,coreSubjects,newSynonym} from '../graphTerms.js'
import GraphRequest from './GraphRequest.vue'
import GraphNeighborhood from './GraphNeighborhood.vue'

const props=defineProps({project:Object,focus:Object})
const emit=defineEmits(['saved','close'])
const id=props.project.id
const snapshot=ref(null), requests=ref([]), edits=ref({}), reason=ref(''), draft=ref(null), prior=ref(null)
const tab=ref('terms'), shared=ref(false), history=ref(''), query=ref(''), center=ref(''), trail=ref([]), map=ref(false)
const form=ref(null), drawer=ref(null), basket=ref(false), checked=ref([]), issues=ref([]), cursor=ref(0)
const busy=ref(false),error=ref(''),notice=ref(''),savedState=ref(''),pendingLeave=ref(null)
const rows=computed(()=>applyEntries(snapshot.value?.rows||[],edits.value))
const parents=computed(()=>coreSubjects(props.project.core_keywords,rows.value))
const visible=computed(()=>{
 const q=query.value.trim().toLowerCase()
 return conceptRows(rows.value).filter(card=>q?[...card.entries,...card.aliases].some(e=>[e.row,e.before].some(r=>r&&pathOf(r).toLowerCase().includes(q))):card.row.parent_keyword===center.value)
})
const changes=computed(()=>rows.value.filter(r=>edits.value[r.key]))
const own=computed(()=>requests.value.filter(p=>p.mine))
const actionable=computed(()=>own.value.filter(p=>!own.value.some(s=>s.events.some(e=>e.action==='接续修改申请 '+p.id))))
const needsReview=computed(()=>actionable.value.reduce((n,p)=>n+(p.status==='partial'?p.items.filter(i=>i.decision==='approve').length:0),0))
const returned=computed(()=>actionable.value.reduce((n,p)=>n+(['returned','published'].includes(p.status)?p.items.filter(i=>i.decision==='return').length:0),0))
const state=()=>JSON.stringify([serialize(edits.value),reason.value])
const unsaved=computed(()=>!!(form.value&&differences(form.value.initial,form.value.value).length)||(changes.value.length>0||draft.value)&&state()!==savedState.value)
async function afterReview(){
 if(!unsaved.value&&!changes.value.length)await load(history.value,shared.value)
 else await refresh()
}
const issue=computed(()=>issues.value.find(i=>i.key===form.value?.key))
const preview=computed(()=>[...new Set(changes.value.map(e=>e.row.parent_keyword))].map(word=>{
 const terms=rows.value.filter(e=>e.after?.parent_keyword===word)
 return {word,main:[word,...terms.filter(e=>e.after.relation==='synonym').map(e=>e.after.term)].join(' OR '),
 extra:terms.filter(e=>e.after.relation!=='synonym').map(e=>e.after.term).join('、')}
}))
function reset(data){
 snapshot.value=data;edits.value={};form.value=null;reason.value='';draft.value=null;prior.value=null
 issues.value=[];cursor.value=0;checked.value=[];basket.value=false;query.value='';trail.value=[]
 center.value=parents.value[0]||'';savedState.value=state()
}
async function refresh(){requests.value=(await api.proposals(id)).items}
async function load(version='',scope=shared.value){
 busy.value=true;error.value=''
 try{
  const data=await api.graph(id,version,scope);reset(data);shared.value=scope;history.value=version
  if(!version)emit('saved',data)
  await refresh()
 }catch(e){error.value=e.message}finally{busy.value=false}
}
function safeLeave(fn){
 if(busy.value)return
 if(unsaved.value){pendingLeave.value=fn;return}
 fn()
}
defineExpose({safeLeave})
function leave(){const next=pendingLeave.value;pendingLeave.value=null;next?.()}
function beforeUnload(event){if(unsaved.value){event.preventDefault();event.returnValue=''}}
function changeCenter(word){trail.value=[];center.value=word;query.value=''}
function follow(word){trail.value.push(center.value);center.value=word}
function focusPanel(){
 nextTick(()=>{
  if(!drawer.value)return
  if(!drawer.value.open)drawer.value.showModal()
  drawer.value.querySelector(issue.value?.field?'[name="'+issue.value.field+'"]':'input')?.focus()
 })
}
function open(e){
 const row=e.after||e.before
 form.value={key:e.key,value:{...row},initial:{...row},removed:!e.after}
 error.value=''
 focusPanel()
}
function addSynonym(subject){
 open({key:crypto.randomUUID(),after:newSynonym(subject)})
 form.value.synonymOnly=true
}
function add(){
 const row={parent_keyword:center.value||'',term:'',relation:'synonym',definition:'',source_position:''}
 open({key:crypto.randomUUID(),after:row})
}
function stage(){
 if(!form.value)return true
 const {key,value}=form.value, after=valuesOf(value)
 if(!after.parent_keyword||!after.term||!after.source_position||after.term.toLowerCase()===after.parent_keyword.toLowerCase()){
  error.value='请填写核心词、不同的关联词和来源依据。';return false
 }
 const before=snapshot.value.rows.find(r=>r.id===key)||null
 if(before&&!differences(before,after).length)delete edits.value[key]
 else edits.value[key]={before,after,group:edits.value[key]?.group||''}
 form.value=null;error.value='';notice.value='已更新本次修改';return true
}
function remove(){
 const key=form.value.key,before=snapshot.value.rows.find(r=>r.id===key)
 if(before)edits.value[key]={before,after:null,group:edits.value[key]?.group||''}
 else delete edits.value[key]
 form.value=null
}
function undo(key){issues.value=issues.value.filter(i=>i.key!==key);delete edits.value[key];checked.value=checked.value.filter(k=>k!==key)}
function group(){
 let n=1;const used=Object.values(edits.value).map(e=>e.group)
 while(used.includes('关联组 '+n))n++
 for(const k of checked.value)edits.value[k].group='关联组 '+n
 checked.value=[]
}
async function save(action){
 if(busy.value)return false
 if(form.value&&!stage())return false
 if(!changes.value.length){error.value='请先加入至少一项修改。';return false}
 busy.value=true;error.value=''
 try{
  const result=await api.propose(id,{action,shared:shared.value,previous:prior.value,id:draft.value?.id,
   revision:draft.value?.revision,fingerprint:snapshot.value.fingerprint,...serialize(edits.value),reason:reason.value})
  if(action==='save'){draft.value=result;savedState.value=state()}
  else {reset(await api.graph(id,'',shared.value));tab.value='mine'}
  await refresh();notice.value=action==='save'?'草稿已保存，可在“我的修改”中继续。':'已提交审核。'
  return true
 }catch(e){error.value=e.message;return false}finally{busy.value=false}
}
function openIssue(index){
 cursor.value=index
 const e=rows.value.find(e=>e.key===issues.value[index]?.key)
 if(e)open(e)
}
async function resume(item){
 await load('',item.shared)
 if(error.value)return
 tab.value='terms';reason.value=item.reason
 if(item.status==='draft')draft.value=item
 else prior.value=item.id
 for(const entry of item.items){
  if(['published','returned'].includes(item.status)&&entry.decision!=='return')continue
  const c=entry.change,old=entry.before
  const before=old?snapshot.value.rows.find(r=>r.id===old.id||(r.parent_keyword===old.parent_keyword&&r.term===old.term)):null
  if(c.op==='remove'&&!before)continue
  const key=before?.id||crypto.randomUUID()
  edits.value[key]={before,after:c.op==='remove'?null:valuesOf(c),group:entry.group}
  if(entry.decision==='return')issues.value.push({key,field:entry.field||'source_position',note:entry.note})
 }
 if(draft.value)savedState.value=state()
 if(issues.value.length)openIssue(0)
 else basket.value=true
}
onMounted(async()=>{
 window.addEventListener('beforeunload',beforeUnload)
 await load()
 if(props.focus&&snapshot.value){
  const match=e=>e.row.id===props.focus.id||(e.row.term===props.focus.term&&e.row.parent_keyword===props.focus.parent_keyword)
  if(!rows.value.some(match))await load('',true)
  const entry=rows.value.find(match)
  if(entry){center.value=entry.row.parent_keyword;open(entry)}
  else notice.value='这条历史关系已变更，可搜索当前词表。'
 }
})
onBeforeUnmount(()=>window.removeEventListener('beforeunload',beforeUnload))
</script>
<template>
<section class="card graph">
 <header class="bar"><h2>知识图谱</h2><button @click="safeLeave(()=>emit('close'))">返回检索草稿</button></header>
 <nav class="bar tabs" aria-label="图谱工作区"><button :aria-pressed="tab==='terms'" @click="tab='terms'">项目词表</button>
 <button :aria-pressed="tab==='mine'" @click="tab='mine';refresh().catch(e=>error=e.message)">我的修改 <small v-if="returned">{{returned}} 项需补充</small> <small v-if="needsReview">{{needsReview}} 项待确认</small></button></nav>
 <p v-if="error" role="alert" class="form-error">{{error}}</p><p v-if="notice" role="status">{{notice}}</p>
 <template v-if="tab==='mine'">
 <p v-if="!own.length">你还没有保存草稿或提交修改。</p>
 <GraphRequest v-for="p in own" :key="p.id+p.revision" :item="p" @resume="safeLeave(()=>resume(p))" @updated="afterReview"/>
 <details v-if="requests.some(p=>!p.mine)"><summary>项目其他成员的审核进度</summary><GraphRequest v-for="p in requests.filter(p=>!p.mine)" :key="p.id+p.revision" :item="p" @updated="afterReview"/></details>
 </template>
 <template v-else-if="snapshot">
 <div class="bar tools"><input aria-label="搜索全部词条" type="search" v-model="query" placeholder="搜索核心词或关联词">
 <select aria-label="词表范围" :value="shared?'shared':'project'" @change="e=>{const s=e.target.value==='shared';e.target.value=shared?'shared':'project';safeLeave(()=>load('',s))}"><option value="project">本项目图谱</option><option value="shared">共享图谱</option></select></div>
 <p v-if="history">历史版本 · 只读 <button @click="load()">返回当前版本</button></p>
 <div class="layout"><aside><h3>核心词</h3><button v-for="p in parents" :aria-pressed="center===p" @click="changeCenter(p)" :key="p">{{p}}</button></aside>
 <main><div class="bar"><h3>{{query?'全部匹配关系':center||'词条'}}</h3>
 <button v-if="issues.length" @click="openIssue(Math.min(cursor,issues.length-1))">继续处理退回项</button><button v-if="!query" @click="map=!map">{{map?'返回列表':'查看关系图'}}</button>
 <button v-if="snapshot.editable&&center&&!query" @click="addSynonym(center)">为{{center}}添加同义表达</button>
 <button v-if="snapshot.editable" @click="add()">新增关系</button></div>
 <template v-if="map&&!query"><button v-if="trail.length" @click="center=trail.pop()">返回{{trail.at(-1)}}</button>
 <GraphNeighborhood :rows="rows" :center="center" @open="open" @center="follow"/></template>
 <template v-else><p v-if="!visible.length">没有匹配的关系。</p><section v-for="(label,type) in relations" :key="type">
 <template v-if="visible.some(e=>e.row.relation===type)"><h4>{{label}}</h4><div class="concept-line" v-for="card in visible.filter(e=>e.row.relation===type)" :key="card.key">
 <span>{{card.row.parent_keyword}} → {{label}} →</span>
 <button v-for="e in card.entries" :key="e.key" :aria-label="pathOf(e.row)" @click="open(e)">{{e.row.term}}
 <small v-if="edits[e.key]">{{!e.after?'拟移除':!e.before?'拟新增':'待提交'}}<template v-if="e.before&&e.after"> · {{differences(e.before,e.after).map(k=>fields[k]+'：'+fieldValue(e.before,k)+' → '+fieldValue(e.after,k)).join('；')}}</template></small></button>
 <template v-if="card.aliases.length"><small>同义表达</small><button v-for="e in card.aliases" :key="e.key" :aria-label="pathOf(e.row)" @click="open(e)">{{e.row.term}}<small v-if="edits[e.key]">待提交</small></button></template>
 <button v-if="snapshot.editable&&type==='narrower'&&card.entries[0].after" @click="addSynonym(card.row.term)">＋ 添加同义表达</button>
 </div></template></section></template>
 </main></div>
 <details class="history"><summary>版本历史</summary><button v-for="h in snapshot.history" :key="h.version" @click="safeLeave(()=>load(h.version))">{{h.created_at?new Date(h.created_at).toLocaleDateString():h.version}} · {{h.reason}}</button></details>
 </template>
 <button v-else :disabled="busy" @click="load()">重新读取词表</button>
 <div v-if="snapshot?.editable&&tab==='terms'" class="basket"><button :aria-expanded="basket" @click="basket=!basket">本次修改（{{changes.length}}）</button>
 <section v-if="basket"><p v-if="!changes.length">编辑关系后，点击“加入本次修改”。</p>
 <div class="bar" v-for="e in changes" :key="e.key"><input type="checkbox" :aria-label="'一起审核 '+e.row.term" :value="e.key" v-model="checked">
 <span>{{!e.after?'拟移除':!e.before?'拟新增':'拟修改'}} · {{pathOf(e.row)}} {{e.group}}</span>
 <small v-if="e.before&&e.after">{{differences(e.before,e.after).map(k=>fields[k]+'：'+fieldValue(e.before,k)+' → '+fieldValue(e.after,k)).join('；')}}</small>
 <button @click="open(e)">编辑</button><button @click="undo(e.key)">撤销此项</button><button v-if="e.group" @click="edits[e.key].group=''">移出关联组</button></div>
 <button v-if="checked.length>=2" @click="group">一起审核所选项</button>
 <template v-if="changes.length"><details><summary>预览推荐词组合</summary><p v-for="g in preview" :key="g.word">{{g.main}} <small v-if="g.extra">可补查：{{g.extra}}</small></p></details>
 <label>修改原因<input maxlength="500" v-model="reason"></label><button :disabled="busy" @click="save('save')">保存草稿</button> <button class="primary" :disabled="busy||!reason.trim()" @click="save('submit')">提交审核</button></template></section></div>
 <dialog v-if="form" @cancel.prevent="form=null" ref="drawer" class="panel" aria-label="关系详情">
 <header class="bar"><h3>{{form.synonymOnly?'为“'+form.initial.parent_keyword+'”添加同义表达':form.initial.term?pathOf(form.initial):'新增关系'}}</h3><button @click="form=null">取消</button></header>
 <p v-if="issue">退回补充 · 第 {{cursor+1}} 条，共 {{issues.length}} 条 <button v-if="issues.length>1" @click="openIssue((cursor+1)%issues.length)">跳到下一条</button></p>
 <fieldset v-if="form.synonymOnly"><label>同义表达<input name="term" v-model="form.value.term" maxlength="200" placeholder="输入另一种写法"></label></fieldset>
 <fieldset v-else :disabled="!snapshot.editable"><label v-for="(title,k) in fields" :key="k">{{title}}
 <select v-if="k==='relation'" :name="k" v-model="form.value[k]"><option v-for="(l,t) in relations" :value="t">{{l}}</option></select>
 <textarea v-else-if="k==='definition'" :name="k" v-model="form.value[k]" rows="2" maxlength="4000"></textarea>
 <input v-else :name="k" v-model="form.value[k]" :maxlength="k==='source_position'?500:200">
 <small v-if="issue?.field===k" class="feedback">审核意见：{{issue.note}}</small></label></fieldset>
 <p v-if="error" role="alert">{{error}}</p>
 <div class="bar" v-if="snapshot.editable"><button class="primary" @click="stage">加入本次修改</button><button v-if="form.initial.term" @click="remove">拟移除关系</button>
 <button v-if="issue&&issues.length>1" @click="stage()&&openIssue((cursor+1)%issues.length)">保存并看下一条</button></div></dialog>
 <dialog v-if="pendingLeave" open class="panel guard" aria-label="未保存的修改"><h3>离开前保存本次修改？</h3><p v-if="error">{{error}}</p>
 <button :disabled="busy" @click="async()=>{if(await save('save'))leave()}">保存草稿并离开</button> <button @click="leave">放弃修改</button> <button @click="pendingLeave=null">继续编辑</button></dialog>
</section></template>
<style scoped>
.graph{container-type:inline-size;overflow-wrap:anywhere}.bar{display:flex;align-items:center;flex-wrap:wrap;gap:8px}.bar h2,.bar h3{margin:0 auto 0 0}.tabs{border-bottom:1px solid var(--line);padding:16px 0}.graph button,.graph select{font:inherit;border:1px solid #c4d3cd;border-radius:8px;padding:7px 12px;background:white;color:#234e44;cursor:pointer}.graph button:disabled{opacity:.5}.graph button[aria-pressed=true],.graph .primary{background:#16483e;color:white}.tools{margin:16px 0}.tools input{flex:1;min-width:12ch}.layout{display:grid;grid-template-columns:minmax(120px,21%) 1fr;gap:20px}.layout aside{border-right:1px solid var(--line);padding-right:12px}.layout aside button{display:block;margin:5px 0}.layout main{min-width:0}.layout h3{margin-top:0}.layout h4{margin:16px 0 4px}.concept-line{display:flex;align-items:baseline;gap:4px 8px;flex-wrap:wrap;padding:6px 0;border-bottom:1px solid var(--line)}.concept-line span{font-size:13px;color:var(--green-2)}.concept-line button{border:0;padding:3px 5px;background:#f3f7f4}.concept-line small{display:block}.term{display:block;text-align:left;margin:4px 0}.term small,.feedback{display:block}.history{font-size:13px;margin:14px 0}.history button{display:block}.basket{position:sticky;bottom:0;z-index:2;margin-top:12px;background:#edf5ef;padding:10px;border:1px solid #c5d9ce;border-radius:10px}.basket section{max-height:45vh;overflow:auto}.basket .bar{padding:8px 0;border-bottom:1px solid var(--line)}.basket input[type=checkbox]{width:auto}.panel{position:fixed;inset:auto 12px 12px auto;width:min(440px,calc(100vw - 24px));max-height:85vh;overflow:auto;border:1px solid #adc1b7;border-radius:12px;padding:18px;z-index:20;box-shadow:0 10px 50px #143a343b;color:var(--ink);background:white}.guard{z-index:25}.panel::backdrop{background:#173a333d}.panel fieldset{border:0;padding:0}.feedback{color:#8e4417}.panel h3{font-size:17px}.history summary,summary{cursor:pointer}@container(max-width:580px){.layout{display:block}.layout aside{border:0;margin-bottom:12px}.layout aside button{display:inline-block;margin-right:4px}.tools input{width:100%}}
</style>
