<script setup lang="ts">
import {ref} from "vue"
import {api} from "../../api"

type Entry={id:number;tag:string;checked:string;state:string;last_state:string;carry:boolean;
 current_event:boolean;ack_by:string|null;ack_note:string|null;closed_by:string|null;close_note:string|null}
type Sheet={start:string;end:string;site:string;synthetic:boolean;revision:string;pending:number;
 new:number;unresolved_tags:number;closed_active:number;items:Entry[]}
const props=defineProps<{revision:string;checked:string;labels:Record<string,string>}>()
const local=(stamp:string,offset=0)=>new Date(Date.parse(stamp)+(8+offset)*3600000).toISOString().slice(0,16)
const start=ref(local(props.checked,-8)),end=ref("")
const result=ref<Sheet>(),busy=ref(false),error=ref("")
async function generate(){
  if(busy.value)return
  busy.value=true
  error.value=""
  result.value=undefined
  try{
    const {data}=await api.get<Sheet>("/virtual-plant/monitor/shift",{params:{
      revision:props.revision,start:start.value+"+08:00",end:end.value?end.value+"+08:00":undefined}})
    if(data.revision!==props.revision)throw Error()
    result.value=data
  }catch(e:any){
    const detail=e.response?.data?.detail
    error.value=typeof detail==="string"?detail:"生成失败，请核对班次和网关状态"
  }finally{busy.value=false}
}
function save(){
  if(!result.value)return
  const url=URL.createObjectURL(new Blob([JSON.stringify(result.value,null,2)],{type:"application/json"}))
  const link=document.createElement("a")
  link.href=url
  link.download="shift-"+local(result.value.end).replace(":","")+".json"
  link.click()
  setTimeout(()=>URL.revokeObjectURL(url),1000)
}
</script>
<template>
  <details class="shift">
    <summary>班次交接单</summary>
    <form @submit.prevent="generate" @input="result=undefined;error=''">
      <label>开始 · 北京时间<input type="datetime-local" required v-model="start" :disabled="busy"></label>
      <label>结束 · 留空至生成时<input type="datetime-local" v-model="end" :disabled="busy"></label>
      <button :disabled="busy">{{busy?'汇总中':'生成交接单'}}</button>
    </form>
    <div v-if="error" role="alert">{{error}}</div>
    <template v-if="result">
      <small>{{result.synthetic?'合成演练 · ':''}}{{result.site}} · 截至 {{local(result.end).replace("T"," ")}}</small>
      <h4>新增 {{result.new}}　未办结 {{result.pending}}　未见恢复 {{result.unresolved_tags}} 点</h4>
      <strong v-if="result.closed_active">已办结仍未见恢复 {{result.closed_active}} 点，请复核</strong>
      <div class="entries">
        <article :class="{attention:r.closed_by && r.current_event}" v-for="r in result.items" :key="r.id">
          <b>{{r.tag}} · {{labels[r.state]}}</b>　{{r.carry?'跨班':'本班'}} #{{r.id}}
          <div>{{local(r.checked).replace('T',' ')}} · {{r.closed_by?'已办结':r.ack_by?'已签收':'待签收'}} · 末次状态 {{labels[r.last_state]}}</div>
          <div v-if="r.ack_by">签收 {{r.ack_by}} · {{r.ack_note}}</div>
          <div v-if="r.closed_by">办结 {{r.closed_by}} · {{r.close_note}}</div>
        </article>
        <div v-if="!result.items.length">当前台账未查到相关事件</div>
      </div>
      <small>仅汇总当前台账已记录的变化，无法证明连续在线。生成后内容固定，重新生成可更新。</small>
      <button @click="save">导出交接单 JSON</button>
    </template>
  </details>
</template>
<style scoped>
.shift{padding:12px;background:#edf5f3;border-radius:14px;font-size:13px;overflow-wrap:anywhere}
summary{cursor:pointer;font-weight:600;color:#10695e}
form{display:flex;align-items:end;flex-wrap:wrap;gap:10px;margin:12px 0}
label,small{display:block;color:#45635f}
input{display:block;max-width:100%;padding:7px 4px;border-radius:8px;border:1px solid #ccdcd8;background:white;color:#153934}
h4{margin:8px 0}
strong,[role=alert]{color:#94460a}
.entries{max-height:26vh;overflow:auto;margin:8px 0}
article{background:white;border-radius:10px;padding:10px;margin-bottom:5px;line-height:1.6;white-space:pre-wrap}
.attention{border-left:3px solid #cb7c2c;background:#fff9ef}
.shift button{margin-top:6px;padding:8px 14px;border:0;border-radius:20px;background:#17685c;color:white;cursor:pointer}
</style>
