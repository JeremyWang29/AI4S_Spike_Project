<script setup>
import {computed, nextTick, ref, watch} from 'vue'

const props = defineProps({
  fields: {type: Object, required: true},
  labels: {type: Object, required: true},
  references: {type: Function, required: true},
  suggestions: Object,
  readonly: Boolean,
})
const emit = defineEmits(['changed', 'select'])
const questions = [
  ['object', '你主要研究什么对象？'],
  ['mechanism', '你希望核查哪种机制？'],
  ['method', '你关注什么方法或干预？'],
  ['outcome', '你最关心什么结果？'],
  ['context', '研究涉及哪些场景或人群？'],
]
const index = ref(0)
const heading = ref(null)
const key = computed(() => questions[index.value][0])
const answer = computed(() => props.fields[key.value])
const options = computed(() => props.suggestions?.result?.fields?.[key.value])
const filled = computed(() => answer.value.status === 'answered' && Boolean(answer.value.text?.trim()))
const complete = computed(() => questions.filter(([name]) => props.fields[name].status === 'answered' &&
  props.fields[name].text?.trim()).length)
const last = computed(() => index.value === questions.length - 1)

async function move(next) {
  index.value = next
  await nextTick()
  heading.value?.focus()
}

function update(value) {
  const field = answer.value
  field.text = value
  field.status = value.trim() ? 'answered' : 'unanswered'
  if (!value.trim()) {
    field.selected = []
  } else if (field.selected?.length) field.review_required = true
  emit('changed')
}

function defer() {
  if (!props.readonly && answer.value.status === 'unanswered') {
    answer.value.status = 'exploratory'
    emit('changed')
  }
  if (!last.value) move(index.value + 1)
}

watch(() => props.fields, fields => {
  const next = questions.findIndex(([name]) => fields[name].status === 'unanswered')
  index.value = next < 0 ? 0 : next
}, {immediate: true})
</script>

<template>
  <article class="card question">
    <header>
      <h3 ref="heading" tabindex="-1">{{labels[key]}}</h3>
      <div class="progress" aria-live="polite">第 {{index + 1}} / {{questions.length}} 题 · 已填写 {{complete}} 项</div>
    </header>
    <p>{{questions[index][1]}}</p>
    <ul v-if="references(key).length">
      <li v-for="(row,i) in references(key)" :key="i">
        可参考的角度：{{row.label}}（{{row.source.source==='user'?'自行添加':row.source.source==='graph'?'知识图谱':'领域模板'}}）
      </li>
    </ul>
    <p v-if="key==='mechanism'">如果机制还没有得到证实，请按假设填写。</p>
    <template v-if="options">
      <p v-if="options.question">{{options.question}}</p>
      <label class="option" v-for="option in options.options" :key="option.id">
        <input type="checkbox" :disabled="readonly" :checked="answer.selected?.includes(option.id)"
          @change="emit('select',key,option,$event.target.checked)">
        {{option.text}}<small>理由：{{option.reason}} · 来源：AI 建议</small>
      </label>
    </template>
    <label>{{labels[key]}}的回答
      <textarea :key="key" :value="answer.text" :readonly="readonly" maxlength="2000" rows="3" placeholder="填写答案，或稍后补充"
        @input="update($event.target.value)" />
    </label>
    <label class="check-line" v-if="answer.review_required && !readonly">
      <input type="checkbox" @change="answer.review_required=false;emit('changed')">我已核对上次的回答
    </label>
    <p v-if="answer.status==='not_applicable'">这道题不适用于本研究。</p>
    <p v-else-if="answer.status==='exploratory'">你可以稍后补充这道题。</p>
    <div class="actions">
      <button type="button" :disabled="index===0" @click="move(index-1)">上一题</button>
      <button v-if="!readonly && !filled" type="button" @click="answer.status=answer.status==='not_applicable'?'unanswered':'not_applicable';emit('changed')">
        {{answer.status==='not_applicable'?'撤销不适用':'此题不适用'}}
      </button>
      <button v-if="!last && (filled || readonly)" type="button" class="primary" @click="move(index+1)">下一题</button>
      <button v-else-if="!readonly && !filled && (!last || answer.status==='unanswered')" type="button" @click="defer">
        {{answer.status==='unanswered'?'稍后补充':'下一题'}}
      </button>
      <span v-if="last">最后一题</span>
    </div>
  </article>
</template>

<style scoped>
.question {display:grid;gap:8px;min-width:0}
.question header,.actions {display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.question header {justify-content:space-between}
.question h3,.question p,.question label,.question ul {margin:0}
.question ul {padding-left:18px;font-size:14px;color:#49665e}
.progress {font-size:13px;color:#49665e}
.question .option {grid-template-columns:16px minmax(0,1fr);gap:4px 10px;align-items:start;padding:9px 10px;background:#f5f8f6;border-radius:8px;font-size:14px}
.option input {margin-top:3px}
.option small {grid-column:2;font-weight:400;font-size:13px}
.question textarea {min-height:96px}
.actions {margin-top:4px}
</style>
