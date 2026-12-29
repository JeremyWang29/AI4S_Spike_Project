<script setup>
import {computed, onMounted, ref, watch} from 'vue'
import {api} from '../api.js'
import {projectGuidance} from '../projectGuidance.js'

const props = defineProps({project: {type: Object, required: true}})
const emit = defineEmits(['confirmed','domains'])
const proposal = ref(null), decision = ref(null), selected = ref([]), manual = ref([])
const suggestions = ref({}), loading = ref(false), saving = ref(false), error = ref('')
const uses = {core: '核心', expansion: '单独补查', screening: '筛选时参考', deferred: '稍后决定', not_in_scope: '不纳入'}
let pending = null

const activeSuggestions = computed(() => Object.values(suggestions.value)
  .filter(row => !row.domain || selected.value.includes(row.domain)))
const rows = computed(() => [...activeSuggestions.value, ...manual.value])
const checked = ref([])
const optional = computed(()=>activeSuggestions.value.filter(row=>row.optional&&!row.use))
const chosen = computed(()=>optional.value.filter(row=>checked.value.includes(row.id)))
const applicable = computed(() => decision.value?.basis_fingerprint &&
  decision.value.basis_fingerprint === proposal.value?.basis_fingerprint)
const activeDomains = computed(() => {
  const domains = proposal.value?.domains ?? []
  const active = selected.value.length ? domains.filter(row=>selected.value.includes(row.domain_code)) : domains
  return active.map(row=>row.domain_code+' '+row.label)
})
watch(activeDomains,domains=>emit('domains',domains),{immediate:true})
const guidance = computed(()=>projectGuidance(props.project,activeDomains.value))
const availableAngles = computed(()=>guidance.value.angles.filter(label=>!rows.value.some(row=>row.label===label)))
const ready = computed(() => rows.value.length && rows.value.every(row => row.label.trim() && row.use
  && (!row.is_core_object || row.use === 'core')) && rows.value.some(row => row.is_core_object))

function add(label = '') {
  manual.value.push({id: crypto.randomUUID(), source_key: '', label, use: '', is_core_object: false, reason: ''})
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [next, saved] = await Promise.all([api.facetProposal(props.project.id), api.facetDecision(props.project.id)])
    proposal.value = next
    decision.value = saved.decision
    const items = saved.decision?.items ?? []
    const previous = new Map(items.filter(row => row.source_key).map(row => [row.source_key, row]))
    selected.value = (saved.decision?.domains ?? []).map(row => row.domain_code)
      .filter(code => next.domains.some(row => row.domain_code === code))
    const entries = next.domains.flatMap(domain => domain.facets.map(facet =>
      [`${domain.domain_code}:${facet.key}`, facet.label, facet.question, domain.domain_code,
       facet.key!=='object'&&facet.relation!=='population']))
    for (const edge of next.graph_candidates) entries.push([`graph:${edge.id}`, edge.term, edge.source_position, ''])
    checked.value=[]
    suggestions.value = Object.fromEntries(entries.map(([key, label, basis, domain, optional]) => [key, {
      id: key, source_key: key, label, use: '', is_core_object: false, reason: '',
      ...previous.get(key), basis, domain, optional,
    }]))
    manual.value = items.filter(row => !row.source_key).map(row => ({...row, id: crypto.randomUUID()}))
  } catch (failure) {
    error.value = failure.message
  } finally {
    loading.value = false
  }
}

async function save(bulk=false) {
  if (saving.value || (bulk ? !chosen.value.length : !ready.value)) return
  const body = {
    expected_revision: proposal.value.project_revision,
    expected_decision_version: decision.value?.version ?? 0,
    input_fingerprint: proposal.value.input_fingerprint,
    domain_codes: selected.value,
    items: (bulk?chosen.value:rows.value).map(({source_key, label, use, is_core_object, reason}) =>
      ({source_key, label, use, is_core_object, reason})),
  }
  if(bulk){
    body.bulk_ids=body.items.map(item=>item.source_key)
    for(const item of body.items)item.use='expansion'
  }
  const snapshot = JSON.stringify(body)
  if (pending?.snapshot !== snapshot) pending = {snapshot, key: crypto.randomUUID()}
  saving.value = true
  error.value = ''
  try {
    decision.value = await api.confirmFacets(props.project.id, body, pending.key)
    if(bulk){
      for(const row of chosen.value)row.use='expansion'
      checked.value=[]
    }
    pending = null
    emit('confirmed')
  } catch (failure) {
    error.value = failure.message
  } finally {
    saving.value = false
  }
}

watch(()=>props.project.revision,()=>{if(!saving.value&&!loading.value)load()})
onMounted(load)
</script>

<template>
  <details class="card">
    <summary>选择研究领域和检索角度（可选）</summary>
    <p v-if="decision" role="status">已保存的选择 V{{ decision.version }}{{ applicable ? '' : '，请重新检查建议' }}</p>
    <p v-if="loading" role="status">正在读取建议…</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <button type="button" :disabled="loading || saving" @click="load">重新读取建议</button>
    <fieldset v-if="proposal" :disabled="loading || saving || project.role === 'reviewer'">
      <legend>选择领域，确定每个角度的用途</legend>
      <p>围绕“{{guidance.subject}}”，可以从以下角度查找文献。请按研究需要选择。</p>
      <label v-for="domain in proposal.domains" :key="domain.domain_code">
        <input v-model="selected" type="checkbox" :value="domain.domain_code">
        {{ domain.label }} · 匹配 {{ domain.matched_terms.join('、') }}
      </label>
      <template v-if="!proposal.domains.length">
        <p>没有匹配的已发布模板。以下角度仅供填写参考，点击即可添加。</p>
        <div class="tag-row">
          <button v-for="label in availableAngles" :key="label" type="button" @click="add(label)">{{label}}</button>
        </div>
      </template>
      <p v-else-if="!selected.length">请选择领域查看建议的检索角度。</p>
      <p v-for="domain in proposal.domains" :key="domain.domain_code">
        {{domain.label}}：{{domain.facets.map(facet=>facet.label).join('、')}}
      </p>
      <div v-if="optional.length">
        <h4>勾选想单独补查的角度</h4>
        <label v-for="row in optional" :key="row.id"><input type="checkbox" v-model="checked" :value="row.id">
          {{row.label}} · {{proposal.domains.find(domain=>domain.domain_code===row.domain)?.label}} · {{row.basis}}</label>
        <button type="button" :disabled="!chosen.length" @click="save(true)">确认所选 {{chosen.length}} 个补查角度</button>
      </div>
      <div class="tag-row">
        <button v-for="term in proposal.core_object_candidates" :key="term" type="button" @click="add(term)">添加 {{ term }}</button>
        <button type="button" @click="add()">添加检索角度</button>
      </div>
      <div v-for="row in rows" :key="row.id" class="form-grid">
        <label>检索角度<input v-model="row.label" maxlength="240"></label>
        <label>用途<select v-model="row.use"><option value="">请选择</option>
          <option v-for="(label, value) in uses" :key="value" :value="value">{{ label }}</option>
        </select></label>
        <label><input v-model="row.is_core_object" type="checkbox"> 核心研究对象</label>
        <label>备注<input v-model="row.reason" maxlength="500"></label>
        <small v-if="row.basis">{{ row.basis }}</small>
        <button v-if="!row.source_key" type="button" @click="manual = manual.filter(item => item.id !== row.id)">移除</button>
      </div>
      <p>请为每个角度选择用途，至少将一个核心角度标为研究对象。</p>
      <button type="button" :disabled="!ready" @click="save(false)">{{ saving ? '正在保存…' : '保存检索角度' }}</button>
    </fieldset>
  </details>
</template>
