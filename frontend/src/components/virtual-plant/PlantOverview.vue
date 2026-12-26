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
const routeUnits=computed(()=>store.config?.units??[])
const index=computed(()=>routeUnits.value.findIndex(u=>u.id===store.selectedUnitId))
const guide=ref<HTMLDialogElement>()
const ranked=ref(false)
const stops=computed(()=>routeUnits.value.map((u,i)=>{
  const value=store.state?.units.find(row=>row.unit_id===u.id)?.methane_mg_l
  return {id:u.id,name:u.name,i,value,alert:store.state?.alarms.some(a=>a.unit_id===u.id)}
}))
const peak=computed(()=>Math.max(0,...stops.value.map(s=>s.value??0)))
const shown=computed(()=>ranked.value
  ? stops.value.filter(s=>s.value!=null).sort((a,b)=>Number(b.value)-Number(a.value))
  : stops.value)
function jump(i:number){
  guide.value?.close()
  visit(i-index.value)
}
const statuses={on:'运行',off:'停机',maintenance:'维护',fault:'故障',unknown:'未知'}
function visit(offset:number){
  const units=routeUnits.value
  if(!units.length)return
  store.selectUnit(units[(index.value+offset+units.length)%units.length].id)
  selected.value=near.value=true
  scene.value?.inspect()
}
function reset(){
  near.value=false
  selected.value=false
  scene.value?.resetView()
}
</script>
<template>
<div class="campus-home" :class="{day:!night}" @keydown.esc="reset">
  <VirtualPlantScene :key="Number(night)" ref="scene" showcase :night="night" :pins="pins&&!near" @locate="selected=true;if(near)scene?.inspect()"/>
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
    <template v-else-if="store.selectedUnitId==='odor_system'">
      <div>集气管路 · 结构示意</div>
      <p class="gas-note">采样位置示意，未接入气相读数。</p>
    </template>
    <template v-else-if="store.selectedConfig?.initial_methane_mg_l===null">
      <div>{{store.selectedConfig.area}} · 示范液位</div>
      <strong>{{store.selectedUnit.level_pct?.toFixed(1)??'—'}} <small>%</small></strong>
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
  <details v-if="near && store.selectedUnit" class="glass equipment-rail" :key="store.selectedUnitId">
    <summary v-if="['coarse_screen','fine_screen'].includes(store.selectedUnitId)">格栅结构示意</summary>
    <summary v-else-if="store.selectedUnitId==='odor_system'">集气设备说明</summary>
    <summary v-else>示范设备　{{store.selectedUnit.equipment.length}} 台</summary>
    <div v-for="device in store.selectedUnit.equipment" :key="device.id">
      {{device.name}} <span :class="device.status">{{statuses[device.status]}}</span>
    </div>
    <div v-if="['coarse_screen','fine_screen'].includes(store.selectedUnitId)">{{scene?.driveView?'蓝色减速电机连接横向传动轴，未接入运行信号。':'倾斜栅条拦截杂物，间距仅示意。'}}</div>
    <div v-else-if="!store.selectedUnit.equipment.length">{{store.selectedUnitId==='odor_system'?'集气设备为结构示意，未绑定设备状态':'此单元未配置设备'}}</div>
  </details>
  <button v-if="!near" class="glass guide-open" @click="guide?.showModal()" aria-label="打开巡检导航">
    <span aria-hidden="true"><i v-for="s in stops" :key="s.id" :style="{height:s.value==null?'2px':(3+20*s.value/(peak||1))+'px',opacity:s.value == null ? 0.35 : 1}"/></span>
    巡检导航　↗
  </button>
  <dialog ref="guide" class="plant-guide" aria-label="巡检导航" @keydown.esc.stop>
    <div class="guide-head">巡检导航<button aria-label="关闭导航" @click="guide?.close()">×</button></div>
    <div class="guide-switch">
      <button :aria-pressed="!ranked" @click="ranked=false">全厂路线</button>
      <button :aria-pressed="ranked" @click="ranked=true">水中甲烷从高到低</button>
    </div>
    <p>示范浓度 · mg/L　选择单元进入近景</p>
    <button v-for="s in shown" :key="s.id" class="stop-row" @click="jump(s.i)">
      <span>{{String(s.i+1).padStart(2,'0')}}</span>
      <span :class="{warn:s.alert}">{{s.name}}{{s.alert?' !':''}}</span>
      <i><b :style="{width:(s.value??0)/(peak||1)*100+'%'}"/></i>
      <span>{{s.value?.toFixed(2)??'未配置'}}</span>
    </button>
  </dialog>
  <div v-if="near" class="glass dock tour" aria-label="巡检路线">
    <button @click="visit(-1)">‹ 上一站</button>
    <output>{{index+1}} / {{routeUnits.length}}</output>
    <button @click="visit(1)">下一站 ›</button>
    <button v-if="['aerobic_tank','mbr_tank'].includes(store.selectedUnitId)" @click="scene?.inspectHeader()">管路特写</button>
    <button v-else-if="store.selectedUnitId==='odor_system'" @click="scene?.inspectGas(!scene?.atProbe)">{{scene?.atProbe?'设备全景':'采样口特写'}}</button>
    <button v-else-if="['coarse_screen','fine_screen'].includes(store.selectedUnitId)" @click="scene?.inspectScreen(!scene?.driveView)">{{scene?.driveView?'栅面全景':'驱动特写'}}</button>
    <button v-else @click="scene?.inspect()">复位</button>
  </div>
  <div v-else class="glass dock">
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
.campus-home .tour{align-items:center;white-space:nowrap}
.campus-home .tour output{font-size:13px;font-variant-numeric:tabular-nums;padding:0 8px;color:#c4efdf}
.campus-home .equipment-rail{right:3.2%;top:15%;padding:14px 18px;border-radius:18px;max-width:260px;font-size:14px}
.equipment-rail summary{cursor:pointer;color:#c2ffe7}
.equipment-rail div{display:flex;justify-content:space-between;gap:24px;padding-top:10px}
.equipment-rail .on{color:#91f6d7}
.equipment-rail :is(.maintenance,.fault){color:#ffcb86}
@media(max-width:850px){
 .campus-home .equipment-rail{top:auto;bottom:calc(218px + env(safe-area-inset-bottom));max-height:24vh;overflow:auto;padding:10px 14px;right:4%}
 .campus-home .tour output{padding:0 3px}
}
@media(max-height:540px){.campus-home .equipment-rail{bottom:auto;top:70px}}
.campus-home .campus-pick .gas-note{color:#e4f2f3!important;font-size:13px}
.campus-home .guide-open{right:3.2%;bottom:35px;display:flex;align-items:center;gap:14px;padding:13px 18px}
.guide-open span{display:flex;align-items:end;gap:2px;height:23px}
.guide-open i{width:3px;background:#89efd8;border-radius:2px}
.campus-home .plant-guide{position:fixed;inset:0;margin:auto 3vw auto auto;width:min(390px,94vw);max-height:86dvh;box-sizing:border-box;overflow:auto;padding:17px;border-radius:20px;border:1px solid #55717e;background:#0c2131f5;color:white;box-shadow:0 15px 70px #03162070;backdrop-filter:blur(18px)}
.plant-guide::backdrop{background:#04162240}
.guide-head,.guide-switch{display:flex;align-items:center;justify-content:space-between;font-size:19px}
.guide-switch{justify-content:start;gap:4px}
.plant-guide button[aria-pressed=true]{background:#a2ebd7;color:#102c39}
.plant-guide p{color:#bdceda;font-size:12px;margin:12px 6px}
.campus-home .stop-row{display:grid;grid-template-columns:22px 1.4fr 1fr 47px;text-align:left;align-items:center;gap:6px;width:100%;border-radius:8px;padding:10px 6px;font-size:13px;font-variant-numeric:tabular-nums}
.studio .campus-home .plant-guide .stop-row span{color:#e2f1fa}
.studio .campus-home .plant-guide .stop-row span.warn{color:#ffcd83}
.studio .campus-home .plant-guide .stop-row span:first-child{color:#a1bdcf}
.stop-row span:last-child{text-align:right}
.stop-row i,.stop-row b{display:block;height:5px;background:#294559;border-radius:5px}
.stop-row b{background:#85ead3}
@media(max-width:1050px){.campus-home .guide-open{top:128px;bottom:auto;right:4%;padding:9px 12px}.guide-open span{display:none}}
@media(max-height:540px){.campus-home .guide-open{top:70px}}
</style>
