<script setup lang="ts">
import {computed,ref,watch} from "vue"
import {useRouter} from "vue-router"
import {useVirtualPlantStore,type Medium,type UnitState} from "../../stores/virtualPlant"
import {layout,route} from "./processLayout"
import {reading,isHeld} from "./reading"
import ProcessGlyph from "./ProcessGlyph.vue"
const store=useVirtualPlantStore(),router=useRouter()
const current=computed(()=>store.selectedUnit)
const demo=computed(()=>store.state?.data_mode==="DEMO")
const colors={water:"#2385c2",sludge:"#ac6a2b",air:"#008f80"}
const media={water:"水流",sludge:"污泥",air:"空气"}
const labels={normal:"正常",critical:"严重",attention:"关注",high:"较高",unknown:"未知"}
const filter=ref<Medium|"all">("all")
type Layer="methane"|"flow"|"level"|"ch4_concentration"
const layer=ref<Layer>("methane")
watch(demo,()=>layer.value="methane")
const points=computed(()=>current.value?.sensors.slice().sort((a,b)=>Number(b.metric===layer.value)-Number(a.metric===layer.value))||[])
const units=computed(()=>store.config!.units)
const positions=computed(()=>layout(units.value.map(u=>u.id)))
const states=computed(()=>Object.fromEntries(store.state!.units.map(u=>[u.unit_id,u])))
const alarms=computed(()=>store.state!.alarms)
const edges=computed(()=>store.config!.connections.filter(c=>filter.value==="all"||filter.value===c.medium))
const related=computed(()=>edges.value.filter(c=>[c.source_unit_id,c.target_unit_id].includes(store.selectedUnitId)))
const peers=computed(()=>related.value.map(c=>({
  id:c.id,medium:c.medium,incoming:c.target_unit_id===store.selectedUnitId,
  unit:c.target_unit_id===store.selectedUnitId?c.source_unit_id:c.target_unit_id
})))
const name=(id:string)=>units.value.find(u=>u.id===id)?.name||id
const flagged=(id:string)=>alarms.value.some(a=>a.unit_id===id)||!!states.value[id]?.alarms.length
function metric(unit?:UnitState,key:Layer=layer.value){
  if(unit&&!demo.value){
    const sensors=unit.sensors.filter(s=>s.metric===key)
    if(!sensors.length)return "无测点"
    if(sensors.length>1)return sensors.filter(s=>s.value!=null&&!isHeld(s.sampled_at,store.state?.timestamp)).length+"/"+sensors.length+" 同步"
    const s=sensors[0]
    if(s.value==null)return "缺测"
    const caution=s.quality_code?.trim().toUpperCase()!=="GOOD"?"待核 ":""
    const held=isHeld(s.sampled_at,store.state?.timestamp)?"沿用 ":""
    return caution+held+(typeof s.value==="number"?Number(s.value.toPrecision(5)):s.value)+" "+s.unit
  }
  if(!unit)return "—"
  const v=key==="methane"?unit.methane_mg_l:key==="flow"?unit.outflow_m3_d:unit.level_pct
  if(v==null)return "无读数"
  return key==="methane"?v.toFixed(2)+" mg/L":key==="level"?reading(v)+" %":reading(v)+" m³/d"
}
function locate(){
  store.locate(store.selectedUnitId,store.selectedSensorId)
  router.push("/3d")
}
</script>
<template>
<section class="monitor" data-testid="flow-monitor">
  <div class="map-area">
    <div class="switches">
      <button :aria-pressed="filter==='all'" @click="filter='all'">全部管线</button>
      <button v-for="(label,k) in media" :key="k" :aria-pressed="filter===k" @click="filter=k">
        <i :style="{background:colors[k]}"></i>{{label}}
      </button>
      <select aria-label="节点指标" v-model="layer"><option value="methane">水中甲烷</option><option v-if="!demo" value="ch4_concentration">气相甲烷</option><option value="flow">出水流量</option><option value="level">液位</option></select>
    </div>
    <div class="sheet">
      <svg :viewBox="'0 0 1200 '+Math.max(600,...Object.values(positions).map(p=>p.y+100))" role="group" aria-label="工艺连接与单元读数">
        <defs>
          <marker v-for="(color,k) in colors" :key="k" :id="'link-'+k" viewBox="0 0 10 10" markerUnits="userSpaceOnUse" markerWidth="12" markerHeight="12" refX="9" refY="5" orient="auto">
            <path d="M0 0L10 5 0 10 2 5Z" :fill="color"/>
          </marker>
        </defs>
        <g v-for="c in edges" :key="c.id" class="connection" :data-medium="c.medium" :class="{direct:related.includes(c)}">
          <title>{{name(c.source_unit_id)}} → {{name(c.target_unit_id)}} · {{media[c.medium]}}</title>
          <path :d="route(c,positions)" fill="none" :stroke="colors[c.medium]" :stroke-width="related.includes(c)?5:3" :stroke-dasharray="c.medium==='sludge'?'10 4':c.medium==='air'?'4 4':''" :marker-end="'url(#link-'+c.medium+')'"/>
        </g>
        <g v-for="(unit,i) in units" :key="unit.id" class="station" :data-id="unit.id"
          :transform="'translate('+positions[unit.id].x+' '+positions[unit.id].y+')'"
          tabindex="0" role="button" :aria-label="unit.name+' '+metric(states[unit.id])" :aria-pressed="store.selectedUnitId===unit.id"
          :class="{warn:flagged(unit.id),neighbor:peers.some(p=>p.unit===unit.id)}"
          @click="store.selectUnit(unit.id)" @keydown.enter="store.selectUnit(unit.id)" @keydown.space.prevent="store.selectUnit(unit.id)">
          <rect class="base" x="-80" y="-60" width="160" height="120" rx="12"/>
          <text x="-66" y="-34" class="index">{{String(i+1).padStart(2,"0")}}</text>
          <ProcessGlyph :kind="unit.visual_layout.structure" :id="unit.id" transform="translate(0,-29)"/>
          <text v-if="flagged(unit.id)" x="54" y="-32" fill="#ca4336" font-size="23">!</text>
          <text text-anchor="middle" y="19" class="title">{{unit.name}}</text>
          <text text-anchor="middle" y="44" class="value" :textLength="metric(states[unit.id]).length>12?143:undefined" lengthAdjust="spacingAndGlyphs">{{metric(states[unit.id])}}</text>
        </g>
      </svg>
    </div>
    <footer>{{units.length}} 个单元　·　{{edges.length}} 条连接　·　箭头表示配置方向，线宽突出所选单元的直接连接。{{demo?'示范仿真数据':'同步数仅统计本时刻有值测点，请复核质量码'}}</footer>
  </div>
  <aside>
    <div class="alert-list">
      <h4>当前告警　{{alarms.length}}</h4>
      <button v-for="a in alarms" :key="a.id" :disabled="!a.unit_id" @click="a.unit_id&&store.selectUnit(a.unit_id)">{{a.message}}</button>
    </div>
    <template v-if="current">
      <h3>{{current.name}}</h3>
      <div class="facts">
        <span>水中甲烷</span><b>{{metric(current,'methane')}}</b>
        <template v-if="!demo"><span>气相甲烷</span><b>{{metric(current,'ch4_concentration')}}</b></template>
        <span>甲烷分级</span><b>{{labels[current.methane_risk]}}</b>
        <span>出水流量</span><b>{{metric(current,'flow')}}</b>
      </div>
      <button class="locate" @click="locate">三维定位　↗</button>
      <h4>直接连接　{{peers.length}}</h4>
      <button class="peer" v-for="p in peers" :key="p.id" @click="store.selectUnit(p.unit)">
        <span :style="{color:colors[p.medium]}">{{media[p.medium]}} · {{p.incoming?'来自':'去往'}}</span>
        {{name(p.unit)}}　›
      </button>
      <p v-if="!peers.length">当前筛选下无直接连接</p>
      <template v-if="!demo">
        <h4>回放测点　{{current.sensors.length}}</h4>
        <button class="sensor" v-for="s in points" :key="s.id" :aria-pressed="store.selectedSensorId===s.id" @click="store.selectSensor(current.unit_id,s.id)">
          {{s.source_tag||s.name}} · {{reading(s.value,'缺测')}} {{s.value==null?'':s.unit}}
          <small>{{isHeld(s.sampled_at,store.state?.timestamp)?'沿用 · ':''}}{{s.quality_code||s.quality_status}}　{{s.sampled_at}}</small>
        </button>
      </template>
    </template>
  </aside>
</section>
</template>
<style scoped src="./processMonitor.css"></style>
