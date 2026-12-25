<script setup lang="ts">
import {computed,ref} from "vue"
import ShadowPeriod from './ShadowPeriod.vue'
import {api,identity} from "../../api"
type Frame={stamp:string;delay_s:number|null;kg_ch4_h:number|null;issues:string[];last_tags:string[]}
type Trial={comparison?:{ses:number;samples:number;source:string};target:string;issued:string;lead_s:number;status:string;train_count:number
  estimates:Record<string,number>;result:null|{kg_ch4_h:number|null;issues:string[]}}
type Coverage={
  first_target:string;checked:string;due:number;issued:number;unissued:number;forest:number
  pending:number;scored:number;invalid:number;missing:number;off_grid:number
  recent:Array<{target:string;status:string;reason?:string;evidence?:string[]}>
}
const reasons:Record<string,string>={
  warmup:'启动时历史不足',gap:'缓存中缺少采样',invalid_input:'四表数据不完整或无效',
  late:'目标到时数据尚未齐全',outside_cache:'超出缓存范围',unknown:'原因未确定'
}
type Shadow={window?:{samples:number;required:number;reason:string};coverage:Coverage|null;cadence_s:number;trials:Trial[];scored:number;paired:number;paired_mae:Record<string,number>;failed:boolean}
const methods:Record<string,string>={persistence:'持平',rolling_mean:'四次均值',residual_forest:'残差森林',relative_forest:'相对森林'}
const states:Record<string,string>={pending:'等待核对',scored:'已核对',missing:'目标缺报',invalid:'目标无效'}
export type OutletAudit={shadow?:Shadow;location:string;unit_id:string;confirmed:boolean;formula:string
  inputs:Array<{tag:string;name:string;timestamp:string|null;reason:string;value:number|null;unit:string}>
  current:Frame|null;issues:string[];history:Frame[]}
const props=defineProps<{audit:OutletAudit;site?:string;revision?:string;checked?:string;synthetic?:boolean}>()
type Batch={import_id:string;site:string;original_filename:string;revision:string;source_classification:string}
const emit=defineEmits<{select:[tag:string];archived:[record:Batch]}>()
const archiving=ref(false),message=ref(""),limit=ref(288)
async function archive(){
  if(archiving.value||!props.revision)return
  archiving.value=true
  message.value=""
  try{
    const {data}=await api.post<Batch>('/virtual-plant/monitor/archive',{
      tag:props.audit.inputs[0].tag,revision:props.revision,limit:limit.value})
    message.value="已保存批次 "+data.import_id.slice(0,8)+"，历史列表刷新后可查看"
    emit("archived",data)
  }catch(e:any){
    const detail=e.response?.data?.detail
    message.value=typeof detail==="string"?detail:"归档未确认，请刷新历史列表核查"
  }finally{archiving.value=false}
}
const coverage=computed(()=>props.audit.shadow?.coverage)
const horizon=ref(300)
const valid=computed(()=>props.audit.history.filter(f=>f.kg_ch4_h!==null))
const timely=computed(()=>valid.value.filter(f=>f.delay_s!==null && f.delay_s<horizon.value))
const stamp=(s:string|null)=>s?new Date(s).toLocaleString("zh-CN",{hour12:false}):"本批缺报"
const fmt=(v:number|null)=>v===null?"—":Number(v.toPrecision(6))
function save(){
  const payload={schema:"gateway-outlet-v1",...props,horizon_s:horizon.value,timely:timely.value.length}
  const url=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{type:"application/json"}))
  const a=document.createElement("a")
  a.href=url
  a.download="gateway-outlet.json"
  a.click()
  window.setTimeout(()=>URL.revokeObjectURL(url),1000)
}
</script>
<template>
  <details class="sync" data-testid="outlet-sync">
    <summary>{{audit.location}} · 四表同步　<strong>{{audit.current?fmt(audit.current.kg_ch4_h)+' kg CH₄/h':'暂停估算'}}</strong></summary>
    <p v-if="audit.current">单出口估算 · {{stamp(audit.current.stamp)}}　到齐用时 {{fmt(audit.current.delay_s)}} 秒</p>
    <p v-else class="stop">{{audit.issues.join(' · ')}}</p>
    <div class="tags">
      <button v-for="p in audit.inputs" :key="p.tag" @click="$emit('select',p.tag)">
        {{p.name}} · {{p.tag}}<b>{{fmt(p.value)}} {{p.unit}}</b>
        <small>{{stamp(p.timestamp)}}</small>
      </button>
    </div>
    <details class="trial" v-if="audit.shadow" data-testid="trial">
      <summary>只读试预测 · {{audit.shadow.cadence_s}} 秒　已核对 {{audit.shadow.scored}} / {{audit.shadow.trials.length}}</summary>
      <ShadowPeriod v-if="revision && checked && (!identity || identity.role==='admin')" :revision="revision"
        :tag="audit.inputs[0].tag" :checked="checked"/>
      <p v-if="audit.shadow.failed" class="stop">最近一次后台计算异常，请核对运行环境。</p>
      <p v-if="audit.shadow.window" data-testid="input-window">
        缓存末端连续有效 {{audit.shadow.window.samples}} / {{audit.shadow.window.required}} 期 ·
        <template v-if="audit.shadow.window.reason==='complete'">输入窗口已齐，是否发出请查预测记录</template>
        <template v-else>{{reasons[audit.shadow.window.reason]}}，还需 {{audit.shadow.window.required-audit.shadow.window.samples}} 期连续有效采样</template>
      </p>
      <details v-if="coverage" class="coverage" data-testid="coverage">
        <summary>按期发出 {{coverage.issued}} / {{coverage.due}}　{{coverage.due?(100*coverage.issued/coverage.due).toFixed(1)+'%':'等待首期'}}</summary>
        <p>首个目标 {{stamp(coverage.first_target)}}<br>统计截至 {{stamp(coverage.checked)}}</p>
        <p>未发出 {{coverage.unissued}}　含森林预测 {{coverage.forest}}　计划外发出 {{coverage.off_grid}}</p>
        <p>按期发出中，已核对 {{coverage.scored}}，待核对 {{coverage.pending}}，目标缺报 {{coverage.missing}}，无效 {{coverage.invalid}}。</p>
        <p>含启动和中断时段。按首个新鲜读数推算周期，计划外不计入比例。下表列最近 100 期以内的采样证据。</p>
        <div class="ledger">
          <div v-for="r in coverage.recent" :key="r.target">
            {{stamp(r.target)}} · {{r.reason?'未发出 · '+reasons[r.reason]:states[r.status]}}
            <small v-if="r.evidence?.length">{{stamp(r.evidence[0])}} {{r.evidence.slice(1).join('、')}}</small>
          </div>
        </div>
      </details>
      <p v-else>等待周期内的新读数建立统计起点。</p>
      <p v-if="!audit.shadow.trials.length">等待四次连续有效采样。训练窗口达到 30 个后加入森林对照。</p>
      <template v-else>
        <p>最近 100 次已发预测（含计划外） · kg CH₄/h · 本机计算完成至目标采样的时间，未计通知耗时。</p>
        <div class="tags">
          <div v-for="(value,k) in audit.shadow.trials[0].estimates" :key="k">{{methods[k]}}<b>{{fmt(value)}}</b></div>
        </div>
        <p v-if="audit.shadow.trials[0].comparison">趋势对照 · 指数平滑 {{fmt(audit.shadow.trials[0].comparison.ses)}} kg CH₄/h（连续 {{audit.shadow.trials[0].comparison.samples}} 期） · 组合采用{{methods[audit.shadow.trials[0].comparison.source]}}</p>
        <p>最近目标 {{stamp(audit.shadow.trials[0].target)}}　{{states[audit.shadow.trials[0].status]}}</p>
        <p>四种方法共同核对 {{audit.shadow.paired}} 次<span v-for="(v,k) in audit.shadow.paired_mae" :key="k">{{methods[k]}} MAE {{fmt(v)}}</span></p>
        <div class="ledger">
          <div v-for="r in audit.shadow.trials" :key="r.target">
            {{stamp(r.target)}} · 提前 {{fmt(r.lead_s)}} 秒 · {{states[r.status]}}
            <span v-if="r.result?.kg_ch4_h!=null">核算 {{fmt(r.result.kg_ch4_h)}}</span>
          </div>
        </div>
      </template>
      <p>只用于对照，未参与报警或控制。导出同步依据包含记录。</p>
    </details>
    <h4>缓存对齐复核</h4>
    <label>假设提前量 <select v-model.number="horizon">
      <option v-for="n in [60,300,900,1800]" :key="n" :value="n">{{n/60}} 分钟</option>
    </select></label>
    <span>及时 {{timely.length}} / {{audit.history.length}} 个时刻</span>
    <div class="ticks">
      <i v-for="f in audit.history" :key="f.stamp" :class="{ok:timely.includes(f)}"
        :title="stamp(f.stamp)+' · '+(f.issues.join('、')||'到齐用时 '+fmt(f.delay_s)+' 秒')"></i>
    </div>
    <p>按四表出现过的采样时刻对齐。绿色为合格且在目标前到齐。未扣推理和通知时间，不代表全厂排放。</p>
    <button @click="save">导出同步依据</button>　含厂站和仪表数据，仅限授权使用
    <div class="freeze" v-if="audit.confirmed && (!identity || identity.role==='admin')">
      <select v-model.number="limit" aria-label="归档时刻上限">
        <option v-for="n in [288,576,2016]" :key="n" :value="n">最近 {{n}} 个时刻</option>
      </select>
      <button :disabled="archiving" @click="archive">{{archiving?'正在核对…':'归档并核算'}}</button>
      <p role="status">{{message || '按服务端缓存保存，不足上限时按实际数量归档。'}}</p>
    </div>
  </details>
</template>
<style scoped>
.sync{background:#202530;border-radius:16px;color:white;padding:15px 16px;margin-top:12px;font-size:13px}
summary{cursor:pointer;font-weight:600}
.sync strong{color:#ffe082}
.sync p,.sync small,.sync h4,.sync label{color:#dce6ec!important;font-size:12px}
.sync p.stop{color:#ffd498!important}
.tags{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px}
.sync button,.sync select{font:inherit;border:none;border-radius:12px;padding:7px 10px;cursor:pointer;color:#17222e;background:#fff}
.sync .tags button{text-align:left;background:#343b48;color:#ebeff2}
.tags button:hover{background:#445565}
.tags b{display:block;font-size:16px;margin:4px 0}
.sync h4{margin:14px 0 7px}
.sync span{display:inline-block;margin:6px}
.ticks{display:flex;gap:1px;margin-top:10px}
.ticks i{flex:1;max-width:16px;height:16px;background:#f7be82;border-radius:3px}
.ticks i.ok{background:#7de0bb}
.freeze{margin-top:14px;border-top:1px solid #ffffff33;padding-top:14px}
.freeze button{margin-left:6px;background:#ffe082}
.freeze p{margin-bottom:0}
.trial{border-block:1px solid #ffffff33;padding:14px 0;margin-top:14px}
.coverage{background:#31434b;border-radius:12px;padding:12px;margin-top:10px}
.coverage summary{cursor:pointer;color:#abf4df}
.coverage small{display:block;color:#c4d7db}
.trial .tags>div{background:#35424b;padding:10px;border-radius:12px}
.trial .tags b{color:#9fe2c7}
.ledger{max-height:130px;overflow:auto;font-size:12px;line-height:2}
</style>
