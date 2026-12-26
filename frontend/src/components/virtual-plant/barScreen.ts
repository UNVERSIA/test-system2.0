import * as T from "three"
import {mergeGeometries} from "three/addons/utils/BufferGeometryUtils.js"

// Illustrative headworks only. No equipment tag, measured spacing or motor state.
export function barScreen(group:T.Group,id:string,night:boolean){
  const parts:T.BufferGeometry[]=[]
  const steel=0xc3d2d9, iron=0x394c5a, blue=0x17628e, gold=0xffb62c
  function add(shape:T.BufferGeometry,c:number,x:number,y:number,z:number){
    const g=shape.index?shape.toNonIndexed():shape
    const rgb=new T.Color(c)
    const colors=new Float32Array(g.attributes.position.count*3)
    for(let i=0;i<colors.length;i+=3)rgb.toArray(colors,i)
    g.setAttribute("color",new T.BufferAttribute(colors,3))
    parts.push(g.translate(x,y,z))
  }
  function box(w:number,h:number,d:number,c:number,x:number,y:number,z:number,angle=0){
    add(new T.BoxGeometry(w,h,d).rotateZ(angle),c,x,y,z)
  }
  function shaft(r:number,len:number,c:number,x:number,y:number,z:number){
    add(new T.CylinderGeometry(r,r,len,24).rotateX(Math.PI/2),c,x,y,z)
  }
  // The rack runs across the channel. The upper shaft is at the downstream end.
  const tilt=-.39
  const xAt=(y:number)=>.32+(y-2.04)*Math.tan(-tilt)
  const bars=id==="coarse_screen"?23:47
  for(let i=0;i<bars;i++)
    box(.075,1.96,bars===23 ? .036 : .021,steel,xAt(1.15),1.15,(i/(bars-1)-.5)*2.5,tilt)
  for(const y of [.46,1.05,1.74]){
    box(.07,.075,2.65,iron,xAt(y)+.073,y,0,tilt)
  }
  for(const side of [-1,1]){
    const z=side*1.34
    box(.23,2.16,.125,blue,xAt(1.2),1.2,z,tilt)
    box(.034,2.05,.135,steel,xAt(1.2)-.112,1.24,z,tilt)
    box(.35,1.12,.14,iron,.46,1.48,z)
    box(.66,.075,.32,steel,.41,.96,z)
    shaft(.164,.17,iron,.32,2.04,z)
    for(let j=0;j<8;j++){
      const a=j*Math.PI/4
      shaft(.018,.19,steel,.32+.13*Math.cos(a),2.04+.13*Math.sin(a),z)
    }
    for(let i=0;i<4;i++)box(.045,.03,.145,gold,xAt(1.39+i*.1)-.12,1.43+i*.1,z,tilt)
  }
  shaft(.072,2.96,steel,.32,2.04,0)
  box(.4,.08,2.87,blue,.32,2.27,0)
  box(.04,.04,2.88,gold,.12,2.25,0)
  // Ribbed gearmotor with mounting plate and blank nameplate.
  shaft(.19,.24,blue,.32,2.04,1.55)
  shaft(.142,.47,iron,.32,2.04,1.87)
  for(let j=0;j<10;j++)shaft(.165,.018,blue,.32,2.04,1.68+j*.041)
  shaft(.16,.065,steel,.32,2.04,2.13)
  box(.135,.14,.19,iron,.16,2.04,1.88)
  box(.01,.074,.125,steel,.089,2.04,1.88)
  shaft(.132,.01,iron,.32,2.04,2.166)
  for(let i=-6;i<=6;i++){
    const v=i*.019
    box(2*Math.sqrt(.13**2-v**2),.007,.009,steel,.32,2.04+v,2.174)
  }
  for(const x of [.16,.48]){
    box(.145,.035,.61,blue,x,1.875,1.83)
    box(.076,.085,.39,blue,x<.32 ? .225 : .415,1.93,1.86)
    for(const z of [1.59,2.065]){
      add(new T.CylinderGeometry(.022,.022,.008,16),iron,x,1.896,z)
      add(new T.CylinderGeometry(.016,.016,.016,6),steel,x,1.908,z)
    }
  }
  const wire=new T.CatmullRomCurve3([
    new T.Vector3(.14,2.04,1.79),new T.Vector3(.06,2,1.68),
    new T.Vector3(-.018,1.89,1.57),new T.Vector3(-.03,1.62,1.52),
    new T.Vector3(.11,1.53,1.54)
  ])
  add(new T.TubeGeometry(wire,18,.013,8,false),0x1b262f,0,0,0)
  shaft(.026,.05,steel,.14,2.04,1.77)
  box(.56,.055,.8,steel,.32,1.83,1.75)
  for(const x of [.12,.52])box(.05,.91,.08,iron,x,1.38,1.54)
  // Service grating, toe board and double handrail.
  for(const x of [.76,1.24,1.72])box(.08,.16,3.14,iron,x,.98,0)
  for(let i=0;i<48;i++)box(1.13,.043,.042,steel,1.24,1.08,(i-23.5)*.066)
  box(.05,.14,3.16,gold,1.78,1.16,0)
  for(let i=0;i<5;i++)box(.04,.82,.04,gold,1.78,1.51,(i-2)*.77)
  for(const y of [1.53,1.92])shaft(.023,3.16,gold,1.78,y,0)
  const mesh=new T.Mesh(mergeGeometries(parts),new T.MeshStandardMaterial({
    vertexColors:true,metalness:.27,roughness:.38
  }))
  mesh.castShadow=mesh.receiveShadow=true
  mesh.userData={unitId:id,objectType:"unit"}
  group.add(mesh)
  if(night){
    const lamp=new T.PointLight(0xffefcd,3.6,4)
    lamp.position.set(-.75,2.78,1.23)
    group.add(lamp)
  }
}
