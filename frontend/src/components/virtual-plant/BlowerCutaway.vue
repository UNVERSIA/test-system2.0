<script setup lang="ts">
import {computed,onMounted,onUnmounted,ref} from 'vue'
import {useVirtualPlantStore} from '../../stores/virtualPlant'
import {blowerModel,type Part} from './blowerModel'

const emit=defineEmits<{close:[]}>()
const store=useVirtualPlantStore()
const unit=computed(()=>store.selectedUnit?.equipment.find(e=>e.id==='blower_main'))
const statuses={on:'开启',off:'停止',maintenance:'维护',fault:'故障',unknown:'未知'}
const parts={
  motor:['电机','电机驱动传动轴。频率为示范设定值，动画速度仅供观察。'],
  shaft:['传动轴','联轴器连接电机轴与叶轮轴，传递扭矩。'],
  wheel:['叶轮','空气从轴向进入，旋转叶片将空气推向外缘。'],
  shell:['机壳','汇集叶轮排出的空气，经风管送往好氧池和 MBR 膜池。']
}
const part=ref<Part>('wheel'),closed=ref(false),paused=ref(false)
const moving=computed(()=>unit.value?.status==='on' && store.animationEnabled && store.state?.running && !paused.value)
function select(key:Part){
  part.value=key
  if(key==='wheel')closed.value=false
}
const panel=ref<HTMLDialogElement>(),canvas=ref<HTMLCanvasElement>()
let model:ReturnType<typeof blowerModel>|undefined,frame=0
const failed=ref(false)
onMounted(()=>{
  panel.value!.showModal()
  try{model=blowerModel(canvas.value!,select)}catch{failed.value=true;return}
  let prev=performance.now()
  function tick(now:number){
    model?.draw(moving.value?Math.min(.08,(now-prev)/1000):0,part.value,closed.value)
    prev=now
    frame=requestAnimationFrame(tick)
  }
  tick(prev)
})
onUnmounted(()=>{cancelAnimationFrame(frame);model?.dispose()})
</script>
<template>
  <dialog ref="panel" class="cutaway" aria-label="主鼓风机剖视" @keydown.esc.stop @close="emit('close')">
    <canvas ref="canvas" aria-label="可拖动旋转、滚轮缩放的离心式鼓风机结构示意"/>
    <header><div>鼓风机房　/　示范仿真<h2>主鼓风机</h2>
      {{unit?statuses[unit.status]:'未配置'}}　·　{{unit?.parameter_value??'—'}} {{unit?.parameter_unit}}
      <span>{{moving?'转动示意':'静止示意'}}</span></div>
      <button @click="panel?.close()">返回巡检　×</button>
    </header>
    <p v-if="failed" role="alert">三维视图加载失败，请检查浏览器硬件加速。</p>
    <footer>
      <div class="explain">
        <small>离心式结构示意　·　非现场型号或实测转速</small>
        <p>{{parts[part][1]}}</p>
        <button v-for="(info,key) in parts" :key="key" :aria-pressed="part===key" @click="select(key)">{{info[0]}}</button>
      </div>
      <div>
        <button @click="closed=!closed;if(closed)select('shell')">{{closed?'打开前盖':'装上前盖'}}</button>
        <button v-if="store.state?.running && unit?.status==='on' && store.animationEnabled" @click="paused=!paused">{{paused?'继续动画':'暂停动画'}}</button>
        <button @click="model?.reset()">复位视角</button>
      </div>
    </footer>
  </dialog>
</template>
<style scoped>
.cutaway[open]{position:fixed;inset:0;padding:0;margin:0;border:0;width:100vw;height:100dvh;max-width:none;max-height:none;color:#1c343b;background:#e5e9e8;font-size:15px}
.cutaway canvas{display:block;width:100%;height:100%;touch-action:none;cursor:grab}
.cutaway header,.cutaway footer{position:absolute;left:3%;right:3%;display:flex;justify-content:space-between;align-items:flex-start;pointer-events:none}
.cutaway header{top:4%}
.cutaway h2{font-size:34px;font-weight:500;margin:6px 0;color:inherit}
.cutaway span{margin-left:12px;color:#11645a}
.cutaway footer{bottom:4%;align-items:end;gap:10px}
.cutaway .explain{background:#ffffffda;backdrop-filter:blur(16px);padding:18px 22px;border-radius:22px}
.cutaway small{color:#537070}
.cutaway button{pointer-events:auto;cursor:pointer;color:#183939;background:#fff;border:0;border-radius:30px;padding:12px 19px;margin-right:5px;font:inherit}
.cutaway button:hover{background:#bfe6dc}
.cutaway button[aria-pressed=true],.cutaway header button{background:#1c3136;color:white}
.cutaway [role=alert]{position:absolute;top:40%;left:35%}
</style>
