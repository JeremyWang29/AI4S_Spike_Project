<script setup>
import {ref,computed,watch,onBeforeUnmount} from 'vue'
import {api} from '../api.js'
import {feedbackController} from '../m0Controllers.js'
const props=defineProps({project:{type:Object,required:true},scopeId:{type:String,required:true}})
const emit=defineEmits(['saved'])
const controller=feedbackController({api,project:()=>props.project,emit})
const {data,busy,error,result,load,command}=controller
const csv=ref('title,abstract,doi,pmid,patent_number,publication_date,application_date\n'),platform=ref(''),task=ref(''),kind=ref('literature'),seed=ref('diagnostic20-v1')
const criteria=ref({include:'',exclude:'',exclude_terms:''}),impact=ref(null),draftLabels=ref({})
const items=computed(()=>data.value?.items||[])
const samples=computed(()=>items.value.filter(i=>i.kind==='sample'&&i.scope_id===props.scopeId))
const latestSample=computed(()=>samples.value.at(-1))
const records=computed(()=>items.value.filter(i=>i.kind==='record'))
const sampledRecords=computed(()=>records.value.filter(r=>samples.value.some(s=>s.record_ids.includes(r.id))))
function sampleForRecord(id){return samples.value.find(s=>s.record_ids.includes(id))}
const readonly=computed(()=>props.project.role==='reviewer')
watch(()=>[props.project.id,props.scopeId],()=>load(),{immediate:true})
watch(()=>props.project.revision,revision=>{if(data.value&&!busy.value)data.value.project_revision=revision})
watch(result,value=>{if(value?.criteria&&value.kind==='proposal'){for(const key of Object.keys(criteria.value))criteria.value[key]=value.criteria[key].join('\n');impact.value=null}if(value?.kind==='impact')impact.value=value})
watch(data,value=>{for(const record of value?.items.filter(i=>i.kind==='record')||[]){const old=value.items.filter(i=>i.kind==='label'&&i.scope_id===props.scopeId&&i.record_id===record.id).at(-1);draftLabels.value[record.id]={label:old?.label||'uncertain',reason:old?.reason||'',reason_code:old?.reason_code||'other'}}})
onBeforeUnmount(controller.dispose)
function rules(){return Object.fromEntries(Object.entries(criteria.value).map(([key,value])=>[key,value.split('\n').map(x=>x.trim()).filter(Boolean)]))}
async function fileChanged(event){const file=event.target.files?.[0];if(file){if(file.size>10000){error.value={message:'文件超过 10,000 字节，请分批导入'};return}csv.value=await file.text()}}
</script>
<template>
  <section class="card feedback"><h3>导入检索结果并调整筛选条件</h3><p>导入记录后，抽取 20 条判断是否相关。你的判断可以帮助调整筛选条件，不能用来正式评估查全率或查准率。</p>
    <p v-if="error" role="alert">{{error.message}} {{error.recovery}} <button @click="load">重新读取记录</button></p>
    <fieldset class="import" :disabled="busy||readonly"><legend>导入文献或专利记录</legend>
      <div class="fields import-fields">
        <label>记录类型<select v-model="kind"><option value="literature">文献</option><option value="patent">专利</option></select></label>
      <label>来源平台<input v-model="platform" maxlength="100"></label><label>这次检索的编号<input v-model="task" maxlength="160"></label>
      </div>
      <p>选择 CSV 文件或直接粘贴内容。第一行保留英文列名，每条记录必须有标题。日期请按 2026-01-01 的格式填写，未知时留空。</p>
      <small>列名依次为标题、摘要、DOI、PubMed 编号、专利号、发表日期、申请日期。</small>
      <input aria-label="选择 CSV 文件" type="file" accept=".csv,text/csv" @change="fileChanged"><label>CSV 内容<textarea v-model="csv" rows="6" maxlength="10000" /></label>
      <button @click="command({action:'import',record_kind:kind,platform,task_id:task,csv})">导入并合并重复记录</button>
    </fieldset>
    <p>去重后共 {{records.length}} 条记录，已导入 {{items.filter(i=>i.kind==='import').length}} 次</p>
    <fieldset :disabled="busy||readonly"><legend>抽取记录，检查是否相关</legend><small>同一批记录使用同一个编号，可以重复抽到相同的样本。</small><div class="fields sample"><label>抽样编号<input v-model="seed" maxlength="100"></label><button @click="command({action:'sample',seed})">抽取 20 条</button><button v-if="latestSample" @click="command({action:'sample',sample_id:latestSample.id})">再抽 20 条，不重复</button></div></fieldset>
    <p v-if="latestSample">本次抽到 {{latestSample.record_ids.length}} 条<span v-if="latestSample.shortfall">，还差 {{latestSample.shortfall}} 条</span>。抽样编号 {{latestSample.seed}}</p>
    <details v-for="record in sampledRecords" :key="record.id"><summary>{{record.title}}</summary><p>{{record.abstract}}</p><p><span v-if="record.identifiers.doi">DOI {{record.identifiers.doi}} · </span>
        <span v-if="record.identifiers.pmid">PMID {{record.identifiers.pmid}} · </span>
        <span v-if="record.identifiers.patent_number">专利号 {{record.identifiers.patent_number}} · </span>
        来源：{{record.provenance.map(source=>source.platform+'（'+source.task_id+'）').join('、')}}</p><details v-if="record.source_variants?.length"><summary>查看各平台导出版本（{{record.source_variants.length}}）</summary><div v-for="(variant,index) in record.source_variants" :key="index"><b>{{variant.title}}</b><p>{{variant.abstract}}</p><small>{{variant.provenance.platform}} · 检索编号 {{variant.provenance.task_id}}</small></div></details>
      <fieldset v-if="draftLabels[record.id]" :disabled="busy||readonly"><div class="fields"><label>与研究问题是否相关？<select v-model="draftLabels[record.id].label"><option value="relevant">相关</option><option value="irrelevant">不相关</option><option value="uncertain">不确定</option></select></label>
      <label>主要依据<select v-model="draftLabels[record.id].reason_code"><option v-for="(label,key) in {object:'研究对象',mechanism:'机制',method:'方法',outcome:'结局',context:'场景',date:'日期',type:'类型',language:'语言',insufficient:'信息不足',other:'其他'}" :key="key" :value="key">{{label}}</option></select></label>
      </div>
      <label>理由<textarea rows="3" v-model="draftLabels[record.id].reason" maxlength="2000" /></label><button @click="command({action:'label',sample_id:sampleForRecord(record.id).id,record_id:record.id,...draftLabels[record.id]})">保存判断与理由</button></fieldset>
    </details>
    <fieldset :disabled="busy||readonly"><legend>根据判断调整筛选条件</legend><button @click="command({action:'propose'})">根据已保存的判断推荐筛选条件</button>
      <p v-if="result?.kind==='proposal'&&result.unresolved_labels?.length">{{result.unresolved_labels.length}} 条记录缺少理由，未用于生成建议。请补充理由或自行填写条件。</p>
      <div class="fields"><label>纳入条件（每行一条）<textarea rows="4" v-model="criteria.include" @input="impact=null" /></label><label>排除条件（每行一条）<textarea rows="4" v-model="criteria.exclude" @input="impact=null" /></label></div>
      <label>标题或摘要中要排除的词（每行一个）<textarea rows="4" v-model="criteria.exclude_terms" @input="impact=null" /></label>
      <p>预览只检查标题或摘要中的排除词。其他条件请逐条核对。这里不会自动修改检索式。</p><button @click="command({action:'preview',criteria:rules()})">检查可能误删的记录</button>
      <template v-if="impact"><p>可能误删的相关记录：{{impact.affected_relevant_ids.length}} 条</p><ul><li v-for="id in impact.affected_relevant_ids" :key="id">{{records.find(r=>r.id===id)?.title||id}}</li></ul><button @click="command({action:'confirm',criteria:rules(),impact_id:impact.id,confirmed:true});impact=null">确认筛选条件并保存为新版本</button></template>
    </fieldset>
    <details><summary>查看历次抽样、判断和筛选条件</summary><template v-for="entry in items" :key="entry.id">
        <p v-if="entry.kind==='sample'">抽样编号 {{entry.seed}} · {{entry.record_ids.length}} 条</p>
        <p v-else-if="entry.kind==='label'">{{records.find(r=>r.id===entry.record_id)?.title}} · {{({relevant:'相关',irrelevant:'不相关',uncertain:'不确定'})[entry.label]}} · {{entry.reason||'未填写理由'}}</p>
        <div v-else-if="entry.kind==='criteria'">
          <b>筛选条件 V{{entry.version}}</b>
          <p>纳入：{{entry.criteria.include.join('；')||'无'}}</p>
          <p>排除：{{entry.criteria.exclude.join('；')||'无'}}</p>
          <p>排除词：{{entry.criteria.exclude_terms.join('、')||'无'}}</p>
        </div>
      </template></details>
  </section>
</template>
<style scoped>
.feedback {display:grid;gap:12px;container-type:inline-size}
.feedback h3,.feedback p,.feedback label {margin:0}
fieldset {display:grid;gap:10px;min-width:0;border:1px solid var(--line);border-radius:10px;padding:12px;margin:0}
legend {font-size:15px;font-weight:650;padding:0 6px}
.fields {display:grid;gap:10px;grid-template-columns:repeat(2,minmax(0,1fr));align-items:end}
.import-fields {grid-template-columns:100px minmax(0,1fr) minmax(0,1.3fr)}
.sample {display:flex;flex-wrap:wrap}
.sample label {flex:1 1 160px}
fieldset>button {justify-self:start}
.import textarea {font-family:monospace;font-size:14px}
.feedback details {padding:10px;border:1px solid var(--line);border-radius:8px;min-width:0}
.feedback details p {margin:8px 0}
@container (max-width:490px) {
  .import-fields {grid-template-columns:100px minmax(0,1fr)}
  .import-fields label:last-child {grid-column:1/-1}
}
@container (max-width:360px) {
  .fields {grid-template-columns:1fr}
  fieldset {padding:8px}
}
</style>
