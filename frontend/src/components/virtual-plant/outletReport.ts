type Sample = {timestamp:string;kg_ch4_h:number|null;interval_kg:number|null;issues:string[];
  seconds:number;included:boolean;excluded:string|null;sources:{row:number}[]};
type Timing = {expired:number;unavailable_labels:number;blocks:Array<{
  candidates:number;retained:number;min_lead_s:number|null
}>}
type Metric = {mae:number;rmse:number;bias:number};
type Driver={name:string;unit:string;metric:string;before:number;after:number;contribution:number}
type High={threshold:number;actual_count:number;counts:Record<string,{hits:number;missed:number;false_positives:number;recall:number|null}>}
export type Report = {
  outlook:Outlook|null;
  generated_at:string;source_sha256:string;checksums:Record<string,string>;algorithm:string;
  parameters:{unit_id:string;location:string;import_id:string;revision:string;max_gap_seconds:number;confirmed_dry_absolute:boolean};
  change:null|{start:string;end:string;from_rate:number;to_rate:number;delta:number;drivers:Driver[]};
  site:string;source_classification:string;grade:string;quarantined_rows:number;
  start:string;end:string;covered_kg_ch4:number|null;coverage:number|null;scope:string;formula:string;
  covered_seconds:number;duration_seconds:number;excluded_seconds:Record<string,number>;samples:Sample[];
  valid_points:number;evaluation:null|{timing?:Timing;cadence_seconds:number;predictions:Array<{timestamp:string;actual:number;residual_forest:number;relative_forest:number;rolling_mean:number;persistence:number}>;
    rolling?:Rolling|{status:"insufficient";reason:string};high_values:High;sklearn:string;seed:number;status:string;reason?:string;windows:number;train_count:number;
    test_count:number;train_end:string;test_start:string;test_end:string;metrics:Record<string,Metric>;relative_better:boolean;better_than_both:boolean}};
export const names: Record<string,string> = {selected:"逐轮选模",persistence:"上次读数持平",rolling_mean:"前四次均值",residual_forest:"随机森林残差校正",relative_forest:"相对变化森林（探索）"};
export const fmt = (v:number|null)=>v===null ? "—" : Number(v.toPrecision(6)).toString();

type Detection={hits:number;missed:number;false_positives:number;recall:number|null}
export type Rolling=Detection & {
  status:"evaluated";protocol:string;nominal:number;covered:number;coverage:number;mean_width:number
  test_count:number;metrics:Record<string,Metric>;upper_check:Detection
  folds:Array<{
    timing?:Timing;selected:string;train_count:number;selection_count:number;calibration_count:number;test_count:number
    test_start:string;test_end:string;metrics:Record<string,Metric>;coverage:number;radius:number;high_values:High
    predictions:Array<{timestamp:string;actual:number;selected:number;lower:number;upper:number}>
  }>
}

type Risk={status:"insufficient";positives:number}|{
  status:"evaluated";scores:number[];cutoff:number;threshold:number;prevalence:number
  brier:number;baseline_brier:number;early:number;eligible:number;false_starts:number
  false_points:number;signals:number
}
export type Horizon={
  steps:number;seconds:number;windows:number;reason?:string;chosen:string;wins:Record<string,number>
  beat_both:boolean;reference_mae:number
  final:{timing?:{timely:number;expired:number;min_remaining_s:number;mean_remaining_s:number;timely_metrics:Record<string,Metric>|null};risk:Risk;predictions:Array<{timestamp:string;origin:string;actual:number}>;count:number;metrics:Record<string,Metric>;high_values:High
    events:{eligible:number;unknown:number
      methods:Record<string,{early:number;late:number;already_high:number;missed:number;false_starts:number;duplicates:number;uncertain:number}>
      episodes:Array<{start:string;end:string;status:string;issued?:string;lead_seconds?:number;peak:number;samples:number;left_unknown:boolean;right_unknown:boolean}>}
  }
  projection?:{target:string;value:number|null;last:number;lower:number|null;upper:number|null;remaining_s?:number}
}
export type Outlook={protocol:string;origin:string;items:Horizon[];reason?:string}
