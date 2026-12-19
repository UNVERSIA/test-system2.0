<script setup lang="ts">
import {defineAsyncComponent,onMounted,ref} from 'vue'
import {api,identity,signIn,signOut} from './api'
const App=defineAsyncComponent(()=>import('./App.vue'))
const GatewayMonitor=defineAsyncComponent(()=>import('./components/virtual-plant/GatewayMonitor.vue'))
import {useVirtualPlantStore} from './stores/virtualPlant'

const phase=ref<'loading'|'error'|'login'|'monitor'|'workbench'>('loading')
const name=ref(''), password=ref(''), message=ref(''), busy=ref(false)
const plant=useVirtualPlantStore()
const release=ref('')
const roles={viewer:'观察员',operator:'值班员',admin:'管理员'}
async function status(){
  phase.value='loading'
  try{
    const {data}=await api.get('/access/status',{timeout:7000})
    release.value=data.release || ''
    phase.value=data.required===false?'workbench':data.required===true?'login':'error'
  }catch{phase.value='error'}
}
async function login(){
  busy.value=true
  message.value=''
  try{
    await signIn(name.value,password.value)
    phase.value='monitor'
    try{plant.config=(await api.get('/virtual-plant/config')).data}
    catch{message.value='厂区布局加载失败，测点和事件仍可查看'}
  }catch(error:any){
    message.value=error.response?.status===429?'尝试频繁，请稍后重试':'请检查账号、口令或服务连接'
  }finally{password.value='';busy.value=false}
}
onMounted(status)
</script>
<template>
  <template v-if="phase==='workbench'">
    <App/>
    <button v-if="identity" class="end-session" @click="signOut">退出登录</button>
  </template>
  <main v-else class="access">
    <section class="intro">
      <div class="brand"><svg width="35" height="38" viewBox="0 0 36 40"><path d="M18 3Q4 18 4 24a14 14 0 1 0 28 0Q32 18 18 3ZM11 24q0 7 7 7" fill="none" stroke="#69e6d2" stroke-width="3"/></svg>寻清问碳</div>
      <h1>水厂运行监测</h1>
      <p>测点趋势　/　厂区定位　/　事件复核</p>
      <img src="./station.svg" alt="污水处理厂工艺示意图">
      <small>厂区示意　 ·　 非实时画面</small>
    </section>
    <form v-if="phase==='login'" @submit.prevent="login">
      <div class="terminal">STATION　 /　 运行终端</div>
      <h2>厂站登录</h2>
      <label>账号<input required v-model.trim="name" autocomplete="username" maxlength="64"></label>
      <label>口令<input required type="password" v-model="password" autocomplete="current-password" maxlength="256"></label>
      <p role="alert">{{message}}</p>
      <button :disabled="busy">{{busy?'正在验证…':'登录'}}</button>
    </form>
    <section v-else-if="identity" class="station">
      <h2>{{identity.site}}</h2>
      <p>{{roles[identity.role]}}　·　{{identity.name}}</p>
      <p v-if="message">{{message}}</p>
      <GatewayMonitor/>
      <button v-if="identity.role==='admin'" @click="phase='workbench'">管理工作台</button>
      <button class="logout" @click="signOut">退出登录</button>
    </section>
    <section v-else-if="phase==='error'">未能确认访问配置 <button @click="status">重新连接</button></section>
    <section v-else>正在连接厂站…</section>
    <footer v-if="release">单站版　·　版本 {{release}}</footer>
  </main>
</template>
<style scoped>
.access{min-height:100vh;display:flex;justify-content:space-evenly;align-items:center;color:#effbff;background:radial-gradient(circle at 0 90%,#11675e,transparent 60%),#102e40}
.brand{display:flex;gap:14px;align-items:center;font-size:24px;font-weight:700}
.access h1{font-size:42px;margin:32px 0 8px}
.access form,.station{box-sizing:border-box;color:#143649;background:white;padding:36px;border-radius:18px;width:390px;box-shadow:0 20px 70px #00192352}
.access h2{margin:0 0 24px;overflow-wrap:anywhere}
.access label{display:grid;gap:8px;font-size:14px;margin-top:18px}
.access input{padding:12px;border-radius:8px;border:1px solid #b7cad4;color:#17394b;background:#f7fafb;font-size:16px}
.access form p{font-size:13px;color:#a43816;min-height:18px}
.access form button,.station>button,.end-session{display:block;width:100%;padding:12px;border:0;border-radius:8px;cursor:pointer;background:#087872;color:white;font-size:15px;margin-top:12px}
.station button.logout{background:#eaf2f5;color:#1c4051}
.end-session{position:fixed;bottom:0;left:0;padding:6px 3px;width:65px;font-size:12px;z-index:2147483100}
:global(body:has(.access)){min-width:0}
.access{position:relative;gap:5vw;justify-content:center;padding:48px 5vw;box-sizing:border-box;background:linear-gradient(#5faeb50b 1px,transparent 1px) 0 0/42px 42px,linear-gradient(90deg,#5faeb50b 1px,transparent 1px) 0 0/42px 42px,radial-gradient(ellipse at 30% 67%,#125262,transparent 62%),#081e31}
.intro{width:min(49vw,740px)}
.intro img{display:block;width:100%;margin-top:-3%}
.intro p,.intro small,.access footer{color:#a7cbd8;letter-spacing:1px}
.intro small{font-size:12px}
.access footer{position:absolute;bottom:16px;font:12px monospace;right:5vw}
.terminal{color:#157e7c;font-size:12px;font-weight:600;margin-bottom:10px;letter-spacing:2px}
.access form button:hover{background:#09615f}
.access input{min-width:0;width:100%;box-sizing:border-box}
@media(max-width:840px){.access{flex-direction:column;gap:24px}.intro,.access form,.station{width:min(100%,390px)}.intro img,.intro small,.intro p{display:none}.intro h1{font-size:26px;margin-top:12px}.access form,.station{padding:24px}}
</style>
