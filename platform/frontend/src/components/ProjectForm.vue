<script setup>
import {computed,reactive,ref} from 'vue'
import {projectGuidance} from '../projectGuidance.js'
import {validateProject} from '../workflow.js'
const props=defineProps({busy:Boolean,serverError:Object})
const emit=defineEmits(['submit','cancel'])
const form=reactive({name:'',direction:'',core_keywords:''}),errors=ref({})
const guidance=computed(()=>projectGuidance(form))
function submit(){const result=validateProject(form);errors.value=result.errors;if(result.valid)emit('submit',{name:form.name.trim(),direction:form.direction.trim(),core_keywords:result.keywords})}
</script>
<template><form class="project-form" @submit.prevent="submit" novalidate>
  <div class="form-heading"><div><span class="overline">新建项目</span><h2>建立研究项目</h2></div><button type="button" class="icon-button" @click="emit('cancel')" aria-label="关闭">×</button></div>
  <p>先填写项目名称、研究方向和关键词。下一步再确定研究对象和要回答的问题。</p>
  <label>项目名称 <em>必填</em><input v-model="form.name" :aria-invalid="Boolean(errors.name)"><small v-if="errors.name" class="field-error">{{errors.name}}</small></label>
  <label>研究方向 <em>必填</em><textarea v-model="form.direction" rows="3" :aria-invalid="Boolean(errors.direction)"></textarea><small v-if="errors.direction" class="field-error">{{errors.direction}}</small></label>
  <label>核心关键词 <em>必填</em><input v-model="form.core_keywords" :placeholder="guidance.keywords" :aria-invalid="Boolean(errors.core_keywords)"><small>至少填写一个关键词，重复的词只保留一次。</small><small v-if="errors.core_keywords" class="field-error">{{errors.core_keywords}}</small></label>
  <div v-if="serverError" class="form-error" role="alert"><b>{{serverError.message}}</b><span>{{serverError.recovery}}</span></div>
  <div class="form-actions"><button type="button" class="secondary" @click="emit('cancel')">取消</button><button class="primary" :disabled="busy">{{busy?'正在创建…':'创建项目并填写研究范围'}}</button></div>
</form></template>
