import {shallowRef} from "vue"
import type {Report} from "./outletReport"
export type Reference=Pick<Report,"start"|"site"|"source_classification"|"parameters">
export const pendingPeriod=shallowRef<Reference>()
export function stagePeriod({start,site,source_classification,parameters}:Report){
  pendingPeriod.value={start,site,source_classification,parameters}
}
