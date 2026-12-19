<script setup lang="ts">
import {onMounted, reactive, ref, watch} from 'vue'
import {api} from '../api'
type Method={scope:string; formula:string; b0_kg_ch4_per_kg_bod:number; mcf:number; ef_kg_ch4_per_kg_bod:number; gwp100_non_fossil:number; limits:string; sources:{url:string;title:string}[]}
type Result={available_kg_bod:number;gross_kg_ch4:number;net_kg_ch4:number;kg_co2e:number|null}
const method=ref<Method>()
const result=ref<Result>()
const busy=ref(false), error=ref('')
const fields=[
  ['year','清单年度','年'],
  ['tow_kg_bod','TOW · 该路径输入','kg BOD/年'],
  ['sludge_kg_bod','S · 随污泥移除的有机物','kg BOD/年'],
  ['recovered_kg_ch4','R · 回收或火炬处理','kg CH₄/年']
] as const
const input=reactive({year:'',tow_kg_bod:'',sludge_kg_bod:'',recovered_kg_ch4:'',evidence:'',non_fossil:false})
const confirmed=ref(false)
let generation=0
watch([input,confirmed],()=>{generation++;result.value=undefined;error.value=''}, {deep:true,flush:'sync'})
onMounted(async()=>{
  try{method.value=(await api.get('/carbon/methane-method')).data}
  catch{error.value='方法依据加载失败，无法估算'}
})
async function calculate(){
  const id=generation
  busy.value=true
  result.value=undefined
  error.value=''
  try{
    const response=await api.post('/carbon/methane-inventory',{...input,pathway:'domestic-central-aerobic'})
    if(id===generation)result.value=response.data
  }catch(e:any){
    const detail=e.response?.data?.detail
    if(id===generation)error.value=typeof detail==='string'?detail:'请核实年度、输入和台账来源'
  }finally{busy.value=false}
}
function save(){
  const blob=new Blob([JSON.stringify(result.value,null,2)],{type:'application/json'})
  const a=document.createElement('a')
  a.href=URL.createObjectURL(blob)
  a.download='IPCC-CH4-'+input.year+'.json'
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
const fmt=(n:number)=>n.toLocaleString('zh-CN',{maximumSignificantDigits:8})
</script>
<template>
<article class="inventory">
  <template v-if="method">
    <div class="eyebrow">IPCC　/　2019 REFINEMENT　 ·　 独立试算</div>
    <h3>{{method.scope}}</h3>
    <div class="equation"><b>{{method.formula}}</b>
      <span>B₀　{{method.b0_kg_ch4_per_kg_bod}} kg CH₄/kg BOD</span><span>MCF　{{method.mcf}}</span>
      <span>EF　{{method.ef_kg_ch4_per_kg_bod}} kg CH₄/kg BOD</span>
    </div>
    <p>{{method.limits}}</p>
    <a v-for="item in method.sources" :key="item.url" :href="item.url" target="_blank" rel="noopener noreferrer">{{item.title}} ↗</a>
    <details>
      <summary>填入年度台账并复算</summary>
      <p>按同一年、同一处理路径填写。TOW 使用输入有机负荷，不能填 COD 去除量。S 不能填干泥或湿泥重量。确认无回收或火炬处理时 R 填 0。</p>
      <form @submit.prevent="calculate">
        <div class="numbers">
          <label v-for="[key,label,unit] in fields" :key="key">{{label}}<input type="number" required v-model.number="input[key]" :step="key==='year'?1:'any'" :min="key==='year'?1900:0" :placeholder="unit">{{unit}}</label>
        </div>
        <label>台账来源与边界说明<input required maxlength="300" v-model.trim="input.evidence" placeholder="填写台账名称、处理线和取数范围"></label>
        <label><input type="checkbox" v-model="confirmed" required> 已核对生活污水、集中式好氧处理及同年度输入边界</label>
        <label><input type="checkbox" v-model="input.non_fossil"> 已确认非化石来源，按 AR6 GWP₁₀₀ = {{method.gwp100_non_fossil}} 折算</label>
        <button :disabled="!confirmed||busy">估算年度甲烷</button>
      </form>
      <section v-if="result" aria-live="polite">
        扣除污泥后 {{fmt(result.available_kg_bod)}} kg BOD　·　扣除回收前 {{fmt(result.gross_kg_ch4)}} kg CH₄
        <strong>{{fmt(result.net_kg_ch4)}} kg CH₄/年</strong>
        <span>{{result.kg_co2e===null?'来源未确认，暂不折算 CO₂e':fmt(result.kg_co2e)+' kg CO₂e/年'}}</span>
        <button @click="save">导出输入、结果和原文依据</button>
      </section>
    </details>
  </template>
  <p v-if="error" role="alert">{{error}}</p>
</article>
</template>
<style scoped>
.inventory{background:linear-gradient(118deg,#0e3043,#0c5358);color:#eafcfc;border-radius:15px;padding:22px 26px;margin:12px 0;font-size:14px;line-height:1.65}
.inventory h3{color:white!important;font-size:20px;margin:6px 0 14px}
.eyebrow,.inventory a{font-size:12px;color:#89f1db;display:inline-block;margin-right:22px}
.inventory p{margin:10px 0;color:#d5e9ed}
.equation,.numbers{display:flex;gap:18px;align-items:center;flex-wrap:wrap}
.equation{background:#051d2f77;padding:12px 16px;border-radius:8px}
.equation b{font-size:18px;color:#9cffe9}
.inventory summary{cursor:pointer;margin-top:16px;font-weight:600}
.numbers label{flex:1;min-width:175px}.inventory label{display:block;margin:10px 0;color:#e7f7fa}
.inventory input:not([type=checkbox]){display:block;margin:5px 0;border:1px solid #70b7bb;background:white;color:#153344;border-radius:6px;padding:10px;width:100%}
.inventory input[type=checkbox]{width:auto;vertical-align:middle}
.inventory button{border:0;background:#80ecd1;color:#093c44;padding:10px 16px;border-radius:8px;cursor:pointer}
.inventory button:disabled{opacity:.6}
.inventory section{margin-top:14px;border-top:1px solid #5e949a;padding-top:12px}
.inventory strong{display:block;font-size:24px;color:white}
.inventory section button{margin-left:14px}
.inventory [role=alert]{color:#ffdda3}
:global(.method-note){background:#fff5dc;color:#77501c;border-left:4px solid #dc9f31;padding:12px 16px;font-size:13px;line-height:1.6}
</style>
