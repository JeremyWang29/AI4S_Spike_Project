<script setup>
import {computed, onMounted, ref} from 'vue'
import {api} from '../api.js'

const props = defineProps({project: {type: Object, required: true}})
const emit = defineEmits(['confirmed'])
const proposal = ref(null), decision = ref(null), selected = ref([]), manual = ref([])
const suggestions = ref({}), loading = ref(false), saving = ref(false), error = ref('')
const uses = {core: '核心', expansion: '扩展', screening: '筛选参考', deferred: '暂缓', not_in_scope: '不纳入'}
let pending = null

const activeSuggestions = computed(() => Object.values(suggestions.value)
  .filter(row => !row.domain || selected.value.includes(row.domain)))
const rows = computed(() => [...activeSuggestions.value, ...manual.value])
const checked = ref([])
const optional = computed(()=>activeSuggestions.value.filter(row=>row.optional&&!row.use))
const chosen = computed(()=>optional.value.filter(row=>checked.value.includes(row.id)))
const applicable = computed(() => decision.value?.basis_fingerprint &&
  decision.value.basis_fingerprint === proposal.value?.basis_fingerprint)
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

import {watch} from 'vue'
watch(()=>props.project.revision,()=>{if(!saving.value&&!loading.value)load()})
onMounted(load)
</script>

<template>
  <details class="card">
    <summary>领域与一级分面 · 可选设置</summary>
    <p v-if="decision" role="status">已保存决定 V{{ decision.version }}{{ applicable ? '' : '，请复核当前建议' }}</p>
    <p v-if="loading" role="status">正在读取分面建议…</p>
    <p v-if="error" role="alert">{{ error }}</p>
    <button type="button" :disabled="loading || saving" @click="load">重新读取建议</button>
    <fieldset v-if="proposal" :disabled="loading || saving || project.role === 'reviewer'">
      <legend>选择领域与分面用途</legend>
      <label v-for="domain in proposal.domains" :key="domain.domain_code">
        <input v-model="selected" type="checkbox" :value="domain.domain_code">
        {{ domain.label }} · 匹配 {{ domain.matched_terms.join('、') }}
      </label>
      <p v-if="!proposal.domains.length">暂无匹配的已发布模板，可手动定义分面。</p>
      <div v-if="optional.length">
        <h4>可选扩展 · 勾选后一起设为扩展</h4>
        <label v-for="row in optional" :key="row.id"><input type="checkbox" v-model="checked" :value="row.id">
          {{row.label}} · {{row.domain}} · {{row.basis}}</label>
        <button type="button" :disabled="!chosen.length" @click="save(true)">确认所选 {{chosen.length}} 个扩展分面</button>
      </div>
      <div class="tag-row">
        <button v-for="term in proposal.core_object_candidates" :key="term" type="button" @click="add(term)">添加 {{ term }}</button>
        <button type="button" @click="add()">新增分面</button>
      </div>
      <div v-for="row in rows" :key="row.id" class="form-grid">
        <label>分面名称<input v-model="row.label" maxlength="240"></label>
        <label>用途<select v-model="row.use"><option value="">请选择</option>
          <option v-for="(label, value) in uses" :key="value" :value="value">{{ label }}</option>
        </select></label>
        <label><input v-model="row.is_core_object" type="checkbox"> 核心研究对象</label>
        <label>备注<input v-model="row.reason" maxlength="500"></label>
        <small v-if="row.basis">{{ row.basis }}</small>
        <button v-if="!row.source_key" type="button" @click="manual = manual.filter(item => item.id !== row.id)">移除</button>
      </div>
      <p>逐项选择用途，并标记至少一个核心研究对象。</p>
      <button type="button" :disabled="!ready" @click="save(false)">{{ saving ? '正在保存…' : '确认并保存分面' }}</button>
    </fieldset>
  </details>
</template>
