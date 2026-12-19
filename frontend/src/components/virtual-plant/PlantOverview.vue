<script setup lang="ts">
import {ref,computed} from 'vue'
import {useRouter} from 'vue-router'
import {useVirtualPlantStore} from '../../stores/virtualPlant'
import VirtualPlantScene from './VirtualPlantScene.vue'
defineProps<{clock:string}>()
const emit=defineEmits<{tools:[alarms:boolean]}>()
const store=useVirtualPlantStore()
const router=useRouter()
const scene=ref<InstanceType<typeof VirtualPlantScene>>()
const night=ref(true),pins=ref(true),selected=ref(false),near=ref(false)
const alarms=computed(()=>store.state?.alarms.length||0)
function reset(){
  near.value=false
  selected.value=false
  scene.value?.resetView()
}
</script>
<template>
<div class="campus-home" :class="{day:!night}" @keydown.esc="reset">
  <VirtualPlantScene :key="Number(night)" ref="scene" showcase :night="night" :pins="pins&&!near" @locate="selected=true"/>
  <header>
    <div class="campus-brand"><i/>寻清问碳</div>
    <nav aria-label="首页导航">
      <button class="here" @click="reset">厂区总览</button>
      <button @click="router.push('/process?view=monitor')">工艺流程</button>
      <button @click="router.push('/footprint')">甲烷核算</button>
      <button @click="router.push('/prediction')">排放预测</button>
    </nav>
    <button class="tools" @click="emit('tools',false)">专业工作台　↗</button>
  </header>
  <div class="intro">
    <h1>{{selected?store.selectedUnit?.name:'虚拟水厂'}}</h1>
    <span>示范仿真　·　{{clock}}　{{store.state?.running?'运行中':'已暂停'}}</span>
    <button v-if="selected&&alarms" class="warn" style="pointer-events:auto" @click="emit('tools',true)">示范告警　{{alarms}}　›</button>
    <p v-if="store.error" role="alert">{{store.error}}</p>
  </div>
  <aside v-if="selected && store.selectedUnit" class="glass campus-pick">
    <template v-if="store.selectedUnitId==='blower_house'">
      <div>主鼓风机 · 示范频率</div>
      <strong>{{store.selectedUnit.equipment.find(e=>e.id==='blower_main')?.parameter_value??'—'}} <small>Hz</small></strong>
    </template>
    <template v-else>
    <div>{{store.selectedConfig?.area}}　/　水中甲烷</div>
    <strong>{{store.selectedUnit.methane_mg_l?.toFixed(2)??'—'}} <small>mg/L</small></strong>
    </template>
    <button v-if="!near" @click="scene?.inspect();near=true">近景巡检　↗</button>
    <button v-else @click="reset">返回全厂</button>
    <button @click="emit('tools',false)">参数与趋势</button>
  </aside>
  <div v-else class="glass campus-flow">
    <div>进水流量</div><strong>{{store.state?.total_inflow_m3_d?.toLocaleString('zh-CN')??'—'}} <small>m³/d</small></strong>
    <button :class="{warn:alarms}" @click="emit('tools',true)">示范告警　{{alarms}}　›</button>
  </div>
  <div class="glass dock">
    <button @click="store.state?.running?store.pause():store.start()">{{store.state?.running?'Ⅱ　暂停':'▶　启动仿真'}}</button>
    <button @click="reset">全厂</button>
    <button :disabled="near" :aria-pressed="pins" @click="pins=!pins">标注</button>
    <button @click="night=!night;reset()">{{night?'☀　日景':'☾　夜景'}}</button>
  </div>
</div>
</template>
<style>
.studio:has(.campus-home) .main-sidebar{display:none}
.studio .campus-home{position:fixed;inset:0;background:#10182c;color:#f3f7ff;overflow:hidden;isolation:isolate}
.studio .campus-home .vp-scene-host{position:absolute;inset:0;height:100%;width:100%}
.campus-home .vp-scene-vignette{display:block;background:linear-gradient(180deg,#080f1dd9,transparent 35%,transparent 68%,#070e1bc2),radial-gradient(ellipse at center,transparent 42%,#070c1ab0 100%);box-shadow:none;pointer-events:none;position:absolute;inset:0}
.campus-home :is(.vp-scene-legend,.vp-leaders){display:none!important}
.campus-home header,.campus-home .intro,.campus-home .glass{position:absolute;z-index:8}
.campus-home header{top:24px;left:3.1%;right:3.1%;display:flex;justify-content:space-between;align-items:center}
.campus-brand{display:flex;align-items:center;gap:14px;font-size:20px;letter-spacing:2px;font-weight:600}
.campus-brand i{width:23px;height:23px;border:3px solid #88f4cf;border-radius:50% 50% 50% 4px;transform:rotate(135deg);box-shadow:inset 0 0 0 4px #153241,inset 0 0 0 8px #52aea0}
.campus-home :is(nav,.glass,.tools),.studio .campus-home .vp-unit-label{border:1px solid #ffffff38;background:#101a2b9c;backdrop-filter:blur(18px);box-shadow:0 10px 36px #030c1824;color:white}
.campus-home nav,.campus-home .dock{display:flex;border-radius:40px;padding:5px;gap:3px;left:50%;transform:translateX(-50%);position:absolute}
.campus-home button{border:0;border-radius:28px;background:transparent;color:inherit;cursor:pointer;font-size:14px;padding:10px 19px}
.campus-home button:hover,.campus-home .here,.campus-home .dock button[aria-pressed=true]{background:#ffffff24}
.campus-home button:disabled{opacity:.4}
.campus-home .intro{top:14%;left:3.2%;text-shadow:0 2px 12px #071725;pointer-events:none}
.campus-home h1{font-size:clamp(34px,3.15vw,58px);font-weight:400;margin:0 0 10px;color:white;letter-spacing:2px}
.campus-home .intro span{font-size:14px;color:#efffff}
.campus-home .dock{bottom:32px}
.campus-home .dock button:first-child,.campus-home .campus-pick button:first-of-type{background:#aeefd8;color:#123838}
.campus-home :is(.campus-flow,.campus-pick){left:3.2%;bottom:35px;padding:20px 24px;border-radius:22px;font-size:14px;min-width:210px;line-height:1.25;height:auto;display:block}
.campus-home strong{display:block;font-size:38px;line-height:1.25;font-weight:400;margin:8px 0 15px;color:white}
.campus-home small{font-size:15px;color:#c0d8e0}
.campus-home .campus-flow button{padding:9px 0 0;border-radius:0;border-top:1px solid #ffffff45;text-align:left;width:100%}
.campus-home .warn{color:#ffcd83}
.studio .campus-home .vp-unit-label{border-radius:40px;padding:8px 14px;font-size:13px}
.campus-home .vp-unit-label:before{content:'';display:inline-block;width:7px;height:7px;background:#aaefd6;border-radius:50%;margin-right:9px;box-shadow:0 0 8px #8bffdc}
.studio .campus-home .vp-unit-label:hover,.studio .campus-home .vp-unit-label.selected{background:#ebfff6;color:#132b3d}
.campus-home .vp-unit-label.selected:before{background:#078677}
@media(max-width:1250px){.campus-home button{padding:9px 12px}.campus-home .campus-pick{bottom:112px}}
@media(max-width:850px){
 .campus-home header{top:14px;left:16px;right:16px}
 .campus-brand{font-size:16px;gap:10px}
 .campus-home nav{top:48px}
 .campus-home nav,.campus-home .dock{width:min(94vw,420px);box-sizing:border-box}
 .campus-home button{font-size:13px;padding:11px 12px}
 .campus-home :is(nav,.dock) button{flex:auto;padding:11px 2px;white-space:nowrap}
 .campus-home .intro{top:126px;left:5%}
 .campus-home h1{font-size:28px;margin-bottom:4px}
 .campus-home .intro span{font-size:12px}
 .campus-home .dock{bottom:calc(12px + env(safe-area-inset-bottom))}
 .campus-home :is(.campus-flow,.campus-pick){bottom:calc(82px + env(safe-area-inset-bottom));left:4%;right:4%;padding:14px 18px}
 .campus-home strong{font-size:26px;margin:5px 0}
 .campus-home .campus-flow button{position:absolute;right:18px;top:22px;width:auto;border:none}
 .studio .campus-home .vp-unit-label{font-size:12px;padding:8px 9px}
}
@media(max-width:850px) and (max-height:540px){
 .campus-home nav,.campus-home .intro{display:none}
 .campus-home .dock{right:12px;left:auto;transform:none;width:50%}
 .campus-home :is(.campus-flow,.campus-pick){bottom:12px;right:auto;left:12px;padding:8px}
}
</style>
