<script setup>
import {ref,watch,onBeforeUnmount} from 'vue'
import {api} from '../api.js'
import {actionController} from '../m0Controllers.js'
const props=defineProps({session:Object,project:Object})
const emit=defineEmits(['revoked','updated'])
const username=ref(''),kind=ref('invite'),issued=ref(null),members=ref([]),userId=ref(''),role=ref('researcher'),taskId=ref(''),task=ref(null)
const controller=actionController({projectId:()=>props.project?.id,emit})
const {busy,error,run}=controller
onBeforeUnmount(controller.dispose)
watch(()=>props.project?.id,id=>{members.value=[];task.value=null;if(id&&props.project.role==='owner')run('members',{},()=>api.members(id),result=>{members.value=result.items})},{immediate:true})
function issue(){const body={username:username.value,kind:kind.value};run('issue',body,()=>api.issue(body),result=>{issued.value=result})}
function revoke(){run('revoke',{},()=>api.revoke(),()=>emit('revoked'))}
function member(){const id=props.project.id,body={user_id:Number(userId.value),role:role.value,expected_revision:props.project.revision};run('member',body,key=>api.memberCommand(id,body,key),async(result,current)=>{const list=await api.members(id);if(current())members.value=list.items})}
function rebuild(){const id=props.project.id,revision=props.project.revision;run('rebuild',{revision},key=>api.rebuild(id,revision,key))}
function inspect(){const id=props.project.id,target=taskId.value;run('inspect',{target},()=>api.task(id,target),result=>{task.value=result})}
function retry(){const id=props.project.id,target=taskId.value,revision=props.project.revision;run('retry',{target,revision},key=>api.retry(id,target,revision,key),result=>{task.value=result})}
</script>
<template><article class="card account-panel"><h3>账号、成员与任务</h3><p>账号编号：{{session.user_id}}</p><div v-if="error" class="form-error" role="alert">{{error.message}} · {{error.recovery}}</div><fieldset :disabled="busy"><button @click="revoke">退出所有设备上的登录</button><template v-if="session.administrator"><h4>生成邀请码或密码重置码</h4><label>账号<input v-model="username" maxlength="150"></label><label>用途<select v-model="kind"><option value="invite">邀请（未激活账号可重发）</option><option value="reset">密码重置</option></select></label><button @click="issue">生成一次性代码</button><p v-if="issued">请私下将代码发给用户。平台不会自动发送邮件。账号编号 {{issued.user_id}}，截止 {{issued.expires_at}}<textarea readonly :value="issued.token"></textarea></p></template><template v-if="project?.role==='owner'"><h4>项目成员</h4><p v-for="item in members" :key="item.user_id">{{item.user__username}}（{{item.user_id}}）· {{({owner:'项目负责人',researcher:'研究者',reviewer:'审核者'})[item.role]||'其他成员'}}</p><label>账号编号<input v-model="userId" type="number" min="1"></label><label>角色<select v-model="role"><option value="researcher">研究者</option><option value="reviewer">审核者（只能查看获分配的项目）</option><option value="remove">移除成员</option></select></label><button @click="member">更新成员</button></template><template v-if="project&&project.role!=='reviewer'"><h4>修复项目进度</h4><button @click="rebuild">重新计算项目进度</button><label>任务编号<input v-model="taskId"></label><button @click="inspect">检查任务</button><p v-if="task">{{({accepted:'等待处理',running:'正在处理',succeeded:'已完成',completed:'已完成',failed:'任务失败',historical:'已归档'})[task.status]||'请刷新查看进度'}}<span v-if="task.status==='failed'&&task.recovery!=='retry'"> · 请联系管理员检查任务</span></p><button v-if="task?.status==='failed'&&task?.recovery==='retry'" @click="retry">重试任务</button></template></fieldset></article></template>
<style scoped>fieldset{border:0;padding:0;min-width:0}select,input,textarea{max-width:100%}.account-panel{max-width:700px;margin:16px auto}button{margin:6px 0}</style>
