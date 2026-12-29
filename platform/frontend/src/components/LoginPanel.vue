<script setup>
import {ref} from 'vue'
import {api} from '../api.js'
const props=defineProps({busy:Boolean,error:Object})
const emit=defineEmits(['login','demo'])
const username=ref(''),password=ref('')
const redeemMode=ref(false),token=ref(''),newPassword=ref(''),redeemBusy=ref(false),redeemError=ref(null),redeemed=ref(false)
async function redeem(){redeemBusy.value=true;redeemError.value=null;try{await api.redeem({token:token.value,password:newPassword.value});token.value='';newPassword.value='';redeemed.value=true;redeemMode.value=false}catch(e){redeemError.value=e}finally{redeemBusy.value=false}}
function submit(){emit('login',{username:username.value,password:password.value})}
</script>
<template>
  <div class="entry-screen">
    <section class="entry-copy"><span class="overline">AI4S 研究决策平台</span><h1>从研究问题出发<br>找到有依据的选题</h1><p>先确定研究范围，再制定检索方案。平台会记录每次修改，方便你回看选题依据。</p><div class="entry-points"><span>明确研究范围</span><span>记录检索过程</span><span>核对证据来源</span></div></section>
    <section class="login-card"><span class="overline">受邀账号</span><h2>登录研究工作台</h2><p>首次使用请先用邀请码设置密码。</p><p v-if="redeemed" role="status">密码已设置，请登录。</p><div v-if="redeemError" class="form-error" role="alert">{{redeemError.message}}</div><form v-if="redeemMode" @submit.prevent="redeem"><label>邀请码或密码重置码<input v-model="token" required autocomplete="off"></label><label>新密码（至少12字符）<input v-model="newPassword" type="password" minlength="12" required autocomplete="new-password"></label><button class="primary" :disabled="redeemBusy">设置密码</button></form><form v-else @submit.prevent="submit">
      <label>账号<input v-model="username" autocomplete="username" required></label>
      <label>密码<input v-model="password" type="password" autocomplete="current-password" required></label>
      <div v-if="error" class="form-error" role="alert"><b>{{error.message}}</b><span>{{error.recovery}}</span></div>
      <button class="primary wide" :disabled="busy">{{busy?'正在登录…':'登录'}}</button>
    </form><button class="text-button wide" @click="redeemMode=!redeemMode">{{redeemMode?'返回登录':'激活账号或重置密码'}}</button><div class="or"><span>或</span></div><button class="text-button wide" @click="emit('demo')">体验示例项目</button><small class="demo-note">无需登录。示例中的操作只保存在当前浏览器标签页。</small>
    </section>
  </div>
</template>
