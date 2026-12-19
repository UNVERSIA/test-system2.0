import * as T from "three"
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js"

// Static inspection props. No fabricated measurements or control affordances.
export function airHeader(parent:T.Group,id:string,width:number,h:number,depth:number){
  const parts:T.BufferGeometry[]=[]
  const steel=0x9eafb8, blue=0x23649a, charcoal=0x354a59, red=0xd44c35
  function part(geometry:T.BufferGeometry,color:number,x:number,y:number,z:number){
    const g=geometry.index?geometry.toNonIndexed():geometry
    const c=new T.Color(color)
    const tint=new Float32Array(3*g.attributes.position.count)
    for(let i=0;i<tint.length;i+=3)c.toArray(tint,i)
    g.setAttribute('color',new T.BufferAttribute(tint,3))
    parts.push(g.translate(x,y,z))
  }
  const x=width*.38,y=h+.34
  function pipe(r:number,length:number,c:number,px:number,py:number,pz:number,axis="y"){
    const g=new T.CylinderGeometry(r,r,length,20)
    if(axis==="x")g.rotateZ(Math.PI/2)
    if(axis==="z")g.rotateX(Math.PI/2)
    part(g,c,px,py,pz)
  }
  pipe(.094,depth-.32,steel,x,y,0,"z")
  for(const side of [-1,1]){
    const z=side*(depth/2-.16)
    pipe(.124,.045,blue,x,y,z,"z")
    part(new T.BoxGeometry(.24,.29,.12),charcoal,x,h+.17,z)
    part(new T.BoxGeometry(.32,.03,.18),steel,x,h+.07,z)
  }
  for(const sign of [-1,1]){
    const z=sign*depth*.14
    pipe(.096,.22,0x288fab,x,y,z,"z")
    for(const end of [-1,1])pipe(.097,.019,0xeeeeea,x,y,z+end*.098,"z")
  }
  for(const z of [-depth*.28,0,depth*.28]){
    pipe(.058,.92,steel,x-.46,y,z,"x")
    for(const dx of [.28,.62]){
      pipe(.11,.065,blue,x-dx,y,z,"x")
      pipe(.113,.009,charcoal,x-dx,y,z,"x")
      for(let i=0;i<8;i++){
        const a=i*Math.PI/4
        pipe(.012,.088,steel,x-dx,y+.087*Math.cos(a),z+.087*Math.sin(a),"x")
      }
    }
    const v=x-.45
    pipe(.088,.23,blue,v,y,z,"x")
    pipe(.038,.14,blue,v,y+.105,z)
    pipe(.017,.1,steel,v,y+.21,z)
    part(new T.TorusGeometry(.123,.014,8,32).rotateX(Math.PI/2),red,v,y+.26,z)
    pipe(.009,.24,red,v,y+.26,z,"x")
    pipe(.009,.24,red,v,y+.26,z,"z")
    pipe(.026,.03,steel,v,y+.26,z)
    part(new T.TorusGeometry(.14,.058,12,20,Math.PI/2).rotateZ(Math.PI/2),steel,x-.92,y-.14,z)
    pipe(.058,h+.04,steel,x-1.06,(h+.04)/2+.16,z)
    pipe(.084,.055,blue,x-1.06,h-.04,z)
  }
  const merged=mergeGeometries(parts)
  const assembly=new T.Mesh(merged,new T.MeshStandardMaterial({vertexColors:true,metalness:.36,roughness:.38}))
  assembly.userData={unitId:id,objectType:"unit"}
  assembly.castShadow=assembly.receiveShadow=true
  parent.add(assembly)
}
