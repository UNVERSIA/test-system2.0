import type {ConnectionConfig} from "../../stores/virtualPlant"

// The template controls placement only. Read every connection from the plant.
const slots=[
  "coarse_screen","lift_station","fine_screen","grit_chamber","membrane_screen","anaerobic_tank",
  "odor_system","sludge_workshop","mbr_tank","aerobic_tank","anoxic_tank","",
  "","blower_house","df_system","catalytic_oxidation","disinfection","effluent_area"
]
export function layout(ids:string[]){
  const extra=ids.filter(id=>!slots.includes(id))
  return Object.fromEntries(ids.map(id=>{
    const i=slots.includes(id)?slots.indexOf(id):slots.length+extra.indexOf(id)
    return [id,{x:100+i%6*200,y:100+Math.floor(i/6)*200}]
  }))
}
export function route(edge:ConnectionConfig,points:ReturnType<typeof layout>){
  const {source_unit_id:from,target_unit_id:to}=edge
  const a=points[from],b=points[to]
  if(!a||!b)return ""
  const turn=(y:number,offset=0,end=0)=>{
    const sign=Math.sign(y-a.y),exit=Math.sign(y-b.y)
    return "M"+(a.x+offset)+" "+(a.y+sign*60)+" V"+y+" H"+(b.x+end)+" V"+(b.y+exit*65)
  }
  if(from==="grit_chamber"&&to==="odor_system")return turn(183,0,40)
  if(from==="mbr_tank"&&to==="anoxic_tank")return turn(215)
  if(from==="blower_house")return turn(to==="mbr_tank"?418:384,to==="mbr_tank"?28:-28,to==="mbr_tank"?-38:0)
  if(from==="anaerobic_tank"&&to==="anoxic_tank")return "M1100 160 V300 H985"
  const dx=Math.sign(b.x-a.x),dy=Math.sign(b.y-a.y)
  if(a.x===b.x)return "M"+a.x+" "+(a.y+dy*60)+" V"+(b.y-dy*65)
  return "M"+(a.x+dx*80)+" "+a.y+" H"+((a.x+b.x)/2)+" V"+b.y+" H"+(b.x-dx*85)
}
