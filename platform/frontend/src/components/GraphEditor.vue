<script setup>
import {computed, onBeforeUnmount, onMounted, ref} from 'vue'
import {api} from '../api.js'
import GraphRequest from './GraphRequest.vue'

const props = defineProps({project:Object, drafts:Object, focus:Object})
const emit = defineEmits(['saved','close'])
const id = props.project.id
const relations = {synonym:'同义词', narrower:'下位词', broader:'上位词', related:'相关词'}
const fields = ['parent_keyword','relation','term','definition','source_position']
const snapshot = ref(null), rows = ref([]), reason = ref(''), query = ref(''), parent = ref('')
const version = ref(''), error = ref(''), notice = ref(''), busy = ref(false), editing = ref(null)
const previousRequest=ref(null), requests=ref([]), shared=ref(false), savedDraft=ref(null), groups=ref({}), editingMode=ref(false)
let active = true
async function refreshRequests(){
  requests.value=(await api.proposals(id)).items
}

const previewGroups=computed(()=>parents.value.map(parent=>{
  const terms=rows.value.filter(r=>r.parent_keyword===parent)
  return {parent,expression:[parent,...terms.filter(r=>r.relation==='synonym').map(r=>r.term)].join(' OR '),
    extensions:terms.filter(r=>r.relation!=='synonym').map(r=>r.term)}
}))
const previous = computed(()=>new Map((snapshot.value?.rows||[]).map(r=>[r.id,r])))
const parents = computed(()=>[...new Set([...props.project.core_keywords,...rows.value.map(r=>r.parent_keyword)])])
const visible = computed(()=>{
  const search=query.value.trim().toLowerCase()
  return rows.value.filter(r=>r===editing.value||((!parent.value||parent.value===r.parent_keyword)&&
    [r.parent_keyword,r.term,r.definition,r.source_position,relations[r.relation]].some(v=>v.toLowerCase().includes(search))))
})
const changes = computed(()=>{
  const result=[]
  const kept=new Set()
  for(const row of rows.value){
    const original=previous.value.get(row.id)
    if(original)kept.add(row.id)
    if(original&&fields.every(key=>original[key]===row[key]))continue
    const values=Object.fromEntries(fields.map(key=>[key,row[key].trim()]))
    result.push(original?{op:'update',id:row.id,...values}:{op:'add',...values})
  }
  for(const id of previous.value.keys())if(!kept.has(id))result.push({op:'remove',id})
  return result
})
const dirty = computed(()=>changes.value.length>0)
const invalid = computed(()=>rows.value.some(r=>!r.term.trim()||!r.parent_keyword.trim()||!r.source_position.trim()))
const labels = {add:'新增',update:'修改',remove:'移除'}
const describe = row=>[row.parent_keyword,relations[row.relation],row.term].join(' → ')
const date = value=>new Date(value).toLocaleString('zh-CN',{hour12:false})
const current = computed(()=>snapshot.value?.history.find(h=>h.version===snapshot.value.version))
function apply(data){
  snapshot.value=data
  rows.value=data.rows.map(r=>({...r}))
  editing.value=null
  reason.value=''
  version.value=''
  parent.value=''
  query.value=''
  previousRequest.value=null
  savedDraft.value=null
  groups.value={}
}
async function load(target='',scope=shared.value){
  if(busy.value)return
  if(dirty.value&&!window.confirm('放弃本次未保存的修改？'))return
  busy.value=true
  error.value=''
  try{
    const data=await api.graph(id,target,scope)
    if(!active)return
    apply(data)
    shared.value=scope
    await refreshRequests()
    version.value=target
    notice.value=''
    if(!target)emit('saved',data)
  }catch(e){error.value=e.message}
  finally{busy.value=false}
}
function add(){
  const row={parent_keyword:parent.value||props.project.core_keywords[0]||'',term:'',relation:'synonym',
    definition:'',source_position:'项目手动录入',local:crypto.randomUUID()}
  rows.value.unshift(row)
  editing.value=rows.value[0]
}
function remove(row){
  rows.value=rows.value.filter(r=>r!==row)
  if(editing.value===row)editing.value=null
}
const groupKey=c=>c.id||JSON.stringify([c.parent_keyword,c.term])
async function save(action){
  if(busy.value||!dirty.value||invalid.value||(action==='submit'&&!reason.value.trim()))return
  busy.value=true
  error.value=''
  try{
    const result=await api.propose(id,{action,shared:shared.value,previous:previousRequest.value,id:savedDraft.value?.id,revision:savedDraft.value?.revision,
      fingerprint:snapshot.value.fingerprint,changes:changes.value,groups:changes.value.map(c=>groups.value[groupKey(c)]||''),reason:reason.value})
    if(!active)return
    if(action==='save')savedDraft.value=result
    else apply(await api.graph(id,'',shared.value))
    await refreshRequests()
    notice.value=action==='save'?'草稿已保存，可在“我的修改”中继续。':'已提交，等待后台审核。'
  }catch(e){error.value=e.message}
  finally{busy.value=false}
}
async function resume(item){
  if(busy.value||(dirty.value&&!window.confirm('放弃当前未保存的编辑？')))return
  busy.value=true
  try{
    const data=await api.graph(id,'',item.shared)
    apply(data)
    shared.value=item.shared
    editingMode.value=true
    reason.value=item.reason
    if(item.status==='draft')savedDraft.value=item
    else previousRequest.value=item.id
    for(const entry of item.items){
      if(['returned','published'].includes(item.status)&&entry.decision!=='return')continue
      const c=entry.change, old=entry.before
      const row=rows.value.find(r=>r.id===old?.id||(old&&r.parent_keyword===old.parent_keyword&&r.term===old.term))
      if(c.op==='remove'){if(row)remove(row)}
      else if(row)Object.assign(row,Object.fromEntries(fields.map(f=>[f,c[f]])))
      else rows.value.push({...c,id:undefined,local:crypto.randomUUID()})
      groups.value[groupKey(row?{id:row.id}:c)]=entry.group
    }
    notice.value='请核对当前词条和修改内容后提交。'
  }catch(e){error.value=e.message}finally{busy.value=false}
}
async function updated(){
  await refreshRequests()
  if(!dirty.value)await load()
}
onMounted(async()=>{
  const draft=props.drafts[id]
  if(!draft){
    await load()
    if(props.focus){
      const matches=r=>r.id===props.focus.id||(r.term===props.focus.term&&r.parent_keyword===props.focus.parent_keyword)
      if(!rows.value.some(matches))await load('',true)
      query.value=props.focus.term
      editingMode.value=true
      editing.value=rows.value.find(matches)
    }
    return
  }
  snapshot.value=draft.snapshot
  rows.value=draft.rows; reason.value=draft.reason; shared.value=draft.shared
  previousRequest.value=draft.previousRequest; savedDraft.value=draft.savedDraft; groups.value=draft.groups; editingMode.value=true
  await refreshRequests()
})
onBeforeUnmount(()=>{
  active=false
  if(dirty.value)props.drafts[id]={snapshot:snapshot.value,rows:rows.value,reason:reason.value,
    shared:shared.value,previousRequest:previousRequest.value,savedDraft:savedDraft.value,groups:groups.value}
  else delete props.drafts[id]
})
</script>

<template>
  <section class="card graph" aria-label="知识图谱管理">
    <div class="bar">
      <h2>项目知识图谱</h2>
      <button class="secondary" @click="emit('close')">返回研究范围与检索草稿</button>
    </div>
    <p>修改提交后由指定审核人核对。审核期间可在下方预览拟用词。</p>
    <p v-if="dirty" role="status">有 {{changes.length}} 项修改待保存。切换页面后可以继续编辑，刷新前请保存。</p>
    <p v-if="error" role="alert" class="form-error">{{error}}</p>
    <p v-if="notice" role="status">{{notice}}</p>
    <p v-if="busy" role="status">正在同步图谱…</p>
    <button v-if="!snapshot&&!busy" class="secondary" @click="load()">重新读取</button>
    <template v-if="snapshot">
      <div class="bar"><button :disabled="busy||!shared" @click="load('',false)">项目图谱</button><button :disabled="busy||shared" @click="load('',true)">共享图谱</button>
      <button v-if="snapshot.editable" class="primary" @click="editingMode=true">编辑图谱</button></div>
      <details><summary>我的修改与项目审核进度（{{requests.length}}）</summary>
        <GraphRequest v-for="item in requests" :key="item.id+'-'+item.revision" :item="item" @updated="updated" @resume="resume"/>
      </details>
      <div class="bar">
        <b>{{version?'历史版本 · 只读':snapshot.editable?'当前版本':'当前版本 · 只读'}} · {{rows.length}} 条关系</b>
        <small>{{current?.created_at?date(current.created_at):snapshot.version||'尚未建立图谱'}}</small>
        <button class="secondary" :disabled="busy" @click="load()">{{version?'回到当前版本':'重新读取'}}</button>
        <button v-if="snapshot.editable&&editingMode" class="primary" :disabled="busy" @click="add">＋ 新增词条</button>
      </div>
      <div class="bar filters">
        <label>原关键词<select v-model="parent"><option value="">全部关键词</option><option v-for="p in parents" :key="p">{{p}}</option></select></label>
        <label>筛选词条<input type="search" v-model="query" placeholder="输入关键词、关系或来源"></label>
        <span>显示 {{visible.length}} 条</span>
      </div>
      <datalist id="graph-parents"><option v-for="p in parents" :key="p" :value="p"/></datalist>
      <p v-if="!visible.length">{{rows.length?'没有匹配的词条。':'图谱为空。可从项目关键词开始添加同义词或下位词。'}}</p>
      <article v-for="row in visible" :key="row.id||row.local">
        <fieldset v-if="editing===row" :disabled="busy">
          <div class="bar">
            <label>原关键词<input v-model="row.parent_keyword" list="graph-parents" maxlength="200"></label>
            <label>关系<select v-model="row.relation"><option v-for="(label,key) in relations" :key="key" :value="key">{{label}}</option></select></label>
            <label>关联词<input v-model="row.term" maxlength="200" placeholder="填写关联词"></label>
          </div>
          <label>来源或依据<input v-model="row.source_position" maxlength="500"></label>
          <label>说明<textarea v-model="row.definition" rows="2" maxlength="4000" placeholder="注明适用范围或词义区别"></textarea></label>
          <button class="secondary" @click="editing=null">收起编辑</button>
          <button class="text-button" @click="remove(row)">移除词条</button>
        </fieldset>
        <div v-else class="bar">
          <div class="edge"><b>{{row.parent_keyword}}</b><span>→ {{relations[row.relation]}} →</span><b>{{row.term}}</b></div>
          <button v-if="snapshot.editable&&editingMode" class="secondary" :disabled="busy" @click="editing=row">编辑</button>
          <button v-if="snapshot.editable&&editingMode" class="text-button" :disabled="busy" @click="remove(row)">移除</button>
        </div>
        <details v-if="editing!==row"><summary>来源与说明</summary><p>{{row.source_position}} · {{row.license||'项目手动录入'}}</p><p>{{row.definition}}</p></details>
      </article>
      <div v-if="dirty" class="save">
        <details><summary>核对 {{changes.length}} 项修改</summary>
          <p v-for="(change,index) in changes" :key="index">
            {{labels[change.op]}} · {{change.id?describe(previous.get(change.id)):''}}
            {{change.op==='update'?'改为':''}} {{change.op!=='remove'?describe(change):''}}
            <label>须一起审核的修改可填相同组名<input v-model="groups[groupKey(change)]" maxlength="100"></label>
          </p>
        </details>
        <details><summary>预览修改后的推荐词组合</summary><p v-for="g in previewGroups" :key="g.parent">{{g.expression}}<small v-if="g.extensions.length"> · 可单独补查：{{g.extensions.join('、')}}</small></p></details>
        <label>修改原因<input v-model="reason" maxlength="500" placeholder="例如，修正术语译名"></label>
        <small v-if="invalid">请补齐原关键词、关联词和来源。</small>
        <button class="secondary" :disabled="busy" @click="load()">撤销本次修改</button>
        <button class="secondary" :disabled="busy||invalid" @click="save('save')">保存草稿</button>
        <button class="primary" :disabled="busy||invalid||!reason.trim()" @click="save('submit')">提交审核</button>
        <p v-if="error" role="alert">{{error}}</p>
      </div>
      <details class="history">
        <summary>版本历史（{{snapshot.history.length}}）</summary>
        <div class="bar" v-for="item in snapshot.history" :key="item.version">
          <span>{{item.created_at?date(item.created_at):item.version}} · {{item.actor}} {{item.reason}}</span>
          <button class="secondary" :disabled="busy||item.version===snapshot.version" @click="load(item.version)">查看版本</button>
        </div>
      </details>
    </template>
  </section>
</template>

<style scoped>
.graph{container-type:inline-size;overflow-wrap:anywhere}
.bar,.edge{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.bar h2,.edge{flex:1;margin:0}
.bar label{flex:1 1 170px;margin:6px 0}
select{font:inherit;border:1px solid #cbd8d1;border-radius:9px;padding:11px;color:var(--ink);background:white}
.filters{margin:12px 0}
article{border-top:1px solid var(--line);padding:12px 0}
.edge{min-width:180px}
.edge span,small,details{color:var(--green-2);font-size:14px}
details p{margin:8px 0}
summary{cursor:pointer}
fieldset{border:0;padding:0;margin:0;min-width:0}
.save{padding:16px;background:#edf5ef;border-radius:10px;margin:12px 0}
.save button{margin:6px 8px 0 0}
.history{margin-top:18px}
.history .bar{margin-top:10px;justify-content:space-between}
@container (max-width:480px){.edge{flex-basis:100%}.bar label{flex-basis:100%}}
</style>
