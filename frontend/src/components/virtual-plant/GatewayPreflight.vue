<script setup lang="ts">
import {computed,ref} from 'vue'
import {api,identity} from '../../api'

type Report={
  schema:string;
  site?:string;synthetic?:boolean;checked:string;readable:boolean;registered:number;usable:number
  outlets:{location:string;ready:boolean}[];issue_count:number
  issues:{kind:string;where:string;message:string}[]
}
const dialog=ref<HTMLDialogElement>()
const register=ref<File>(),snapshot=ref<File>(),report=ref<Report>()
const busy=ref(false),error=ref('')
const ready=computed(()=>report.value?.outlets.filter(o=>o.ready).length||0)
const labels:Record<string,string>={block:'整批阻断',point:'测点核查',outlet:'出口核查'}
function pick(e:Event,kind:'register'|'snapshot'){
  const file=(e.target as HTMLInputElement).files?.[0]
  report.value=undefined
  error.value=''
  if(kind==='register')register.value=file
  else snapshot.value=file
}
async function run(){
  if(!register.value||!snapshot.value||busy.value)return
  error.value=''
  report.value=undefined
  const sizes=[register.value.size,snapshot.value.size]
  if(sizes.some(n=>!n||n>1048576)){
    error.value='两个文件都需有内容，每个不超过 1 MiB。'
    return
  }
  busy.value=true
  try{
    const body=new Blob([register.value,snapshot.value],{type:'application/octet-stream'})
    const {data}=await api.post<Report>('/virtual-plant/monitor/preflight',body,
      {params:{register_bytes:sizes[0]},headers:{'Content-Type':body.type}})
    if(data.schema!=='gateway-readiness-v1')throw new Error()
    report.value=data
  }catch{error.value='预检未完成，请核对服务连接及管理员权限。'}
  finally{busy.value=false}
}
function save(){
  const url=URL.createObjectURL(new Blob([JSON.stringify(report.value,null,2)],{type:'application/json'}))
  const a=document.createElement('a')
  a.href=url
  a.download='gateway-readiness.json'
  a.click()
  setTimeout(()=>URL.revokeObjectURL(url),1000)
}
</script>

<template>
  <button class="open-check" @click="dialog?.showModal()">接入预检</button>
  <dialog ref="dialog" aria-label="接入预检" class="preflight">
    <header>
      <div><small>只读检查　/　{{identity?.site||'仅合成数据'}}</small><h2>接入预检</h2></div>
      <button aria-label="关闭预检" @click="dialog?.close()">关闭</button>
    </header>
    <p>选择已授权的台账与同一时段的快照。文件送至本站后端检查，不写入网关或历史批次。</p>
    <div class="files">
      <label>测点台账 · register.json<input type="file" accept=".json" :disabled="busy" @change="pick($event,'register')"></label>
      <label>采集快照 · latest.csv<input type="file" accept=".csv" :disabled="busy" @change="pick($event,'snapshot')"></label>
    </div>
    <div class="actions">
      <button class="run" :disabled="busy||!register||!snapshot" @click="run">{{busy?'检查中…':'开始预检'}}</button>
      <button v-if="report" @click="save">导出检查报告</button>
    </div>
    <p v-if="error" role="alert">{{error}}</p>
    <section v-if="report" aria-live="polite">
      <small>{{report.site}} {{report.synthetic?'· 合成数据':''}}　{{new Date(report.checked).toLocaleString('zh-CN')}}</small>
      <div class="counts">
        <div>文件检查<b :class="{bad:!report.readable}">{{report.readable?'可读取':'整批阻断'}}</b></div>
        <div>可用测点<b>{{report.usable}} / {{report.registered}}</b></div>
        <div>满足四表条件的出口<b>{{ready}} / {{report.outlets.length}}</b></div>
      </div>
      <p v-if="report.issue_count">共 {{report.issue_count}} 项需复核{{report.issue_count>300?'，最多展示 300 项':''}}</p>
      <p v-else>本次文件检查未见异常。</p>
      <div v-for="(issue,i) in report.issues" :key="i" class="issue">
        <span :class="{bad:issue.kind==='block'}">{{labels[issue.kind]}}</span><strong>{{issue.where}}</strong>{{issue.message}}
      </div>
      <p>时效按检查时刻判断。单次快照不能验证仪表校准、历史冲突、长期同步或预测效果。</p>
    </section>
  </dialog>
</template>

<style scoped>
.open-check,.preflight button{cursor:pointer;background:white;color:#20363f;border:1px solid #d2dcda;border-radius:20px;padding:10px 18px;font-size:14px}
.open-check{margin-left:10px}
.preflight{width:min(790px,94vw);max-height:90dvh;box-sizing:border-box;border:none;border-radius:24px;padding:28px;background:#f5f4ef;color:#23353e;font-size:14px}
.preflight::backdrop{background:#10233070;backdrop-filter:blur(4px)}
.preflight header,.actions{display:flex;align-items:center;justify-content:space-between}
.preflight h2{margin:6px 0;font-size:26px;color:inherit}
.preflight p,.preflight small{color:#4f656c;line-height:1.65}
.files,.counts,.issue{display:grid;gap:12px}
.files{grid-template-columns:repeat(2,minmax(0,1fr))}
.files label,.counts>div{background:white;padding:16px;border-radius:16px;font-weight:500}
.files input{display:block;margin-top:12px;width:100%;border:none;background:white;color:#40555a}
.actions{margin:16px 0}
.preflight .run{background:#203238;color:white}
.preflight button:disabled{opacity:.5;cursor:default}
.preflight section{border-top:1px solid #d9dedb;padding-top:16px}
.counts{grid-template-columns:repeat(3,1fr);margin-top:10px}
.counts b{display:block;color:#0c7161;font-size:21px;margin-top:6px}
.issue{grid-template-columns:76px 185px 1fr;background:white;border-radius:10px;padding:12px;margin-bottom:6px;overflow-wrap:anywhere}
.issue span{color:#965617}
.preflight .bad,.preflight [role=alert]{color:#a43519}
@media(max-width:640px){.files,.counts,.issue{grid-template-columns:1fr}.preflight{padding:16px}}
</style>
