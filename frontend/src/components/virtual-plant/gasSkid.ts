import * as T from 'three'
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js'

// Illustrative rooftop gas handling skid. No telemetry or actuator semantics.
export function gasSkid(parent:T.Group, height:number, night:boolean){
  const parts:T.BufferGeometry[]=[]
  const steel=0xc2d0d5, dark=0x233946, alloy=0x8398a5, blue=0x126875
  const amber=0xf0aa37, enamel=0xe2ebe9
  function add(source:T.BufferGeometry,color:number,x:number,y:number,z:number){
    const g=source.index?source.toNonIndexed():source
    const c=new T.Color(color)
    const rgb=new Float32Array(g.attributes.position.count*3)
    for(let i=0;i<rgb.length;i+=3)c.toArray(rgb,i)
    g.setAttribute('color',new T.BufferAttribute(rgb,3))
    parts.push(g.translate(x,y,z))
  }
  function box(x:number,y:number,z:number,w:number,h:number,d:number,c:number){
    add(new T.BoxGeometry(w,h,d),c,x,y,z)
  }
  function pipe(x:number,y:number,z:number,r:number,l:number,c:number,axis='y'){
    const g=new T.CylinderGeometry(r,r,l,r>.09?32:12)
    if(axis==='x')g.rotateZ(Math.PI/2)
    if(axis==='z')g.rotateX(Math.PI/2)
    add(g,c,x,y,z)
  }
  // Raised grating, kick plates and service rails
  for(const x of [-1.9,-.6,.6,1.9])box(x,.08,.35,.1,.16,2.33,dark)
  box(0,.17,.35,4.25,.05,2.35,alloy)
  for(let i=0;i<62;i++)box(i*.068-2.07,.2,.35,.026,.015,2.3,dark)
  for(const side of [-1,1]){
    const x=2.08*side
    for(const z of [-.76,.32,1.46])pipe(x,.48,z,.021,.58,amber)
    for(const h of [.46,.76])pipe(x,h,.35,.021,2.26,amber,'z')
    box(x,.25,.35,.03,.1,2.29,blue)
    // Two vessels with dished heads, access covers and clamping rings.
    const a=side*.96
    pipe(a,.28,0,.573,.14,dark)
    pipe(a,1,0,.495,1.38,enamel)
    for(const h of [.38,1.52])pipe(a,h,0,.504,.135,blue)
    for(const h of [.47,.84,1.19,1.61])pipe(a,h,0,.514,.034,alloy)
    add(new T.SphereGeometry(.49,32,12,0,Math.PI*2,0,Math.PI/2).scale(1,.45,1),steel,a,1.68,0)
    pipe(a,1.91,0,.155,.16,alloy)
    pipe(a,2,0,.21,.055,blue)
    pipe(a,.95,.5,.217,.105,blue,'z')
    pipe(a,.95,.56,.185,.05,steel,'z')
    pipe(a,.95,.588,.146,.01,dark,'z')
    for(let i=0;i<10;i++){
      const t=i*Math.PI/5
      pipe(a+.19*Math.cos(t),.95+.19*Math.sin(t),.565,.014,.04,steel,'z')
    }
    box(a,1.34,.495,.25,.11,.018,dark)
    for(let i=0;i<3;i++)box(a,1.37-.03*i,.506,.18-i*.024,.009,.008,enamel)
    // Branches join the common header behind its flanges.
    pipe(a,.565,.72,.102,.82,alloy,'z')
    pipe(a,.565,.84,.146,.05,blue,'z')
    for(const h of [.27,.365])box(a,h,1.1,.27,.085,.13,blue)
  }
  pipe(-.05,.565,1.1,.16,3.65,steel,'x')
  for(const x of [-1.83,-1.41,-.54,.54,1.4,1.72]){
    for(const offset of [-.032,.032])pipe(x+offset,.565,1.1,.212,.044,blue,'x')
    pipe(x,.565,1.1,.19,.022,dark,'x')
    for(let i=0;i<8;i++){
      const t=i*Math.PI/4
      pipe(x,.565+.187*Math.cos(t),1.1+.187*Math.sin(t),.013,.137,steel,'x')
    }
  }
  // Sampling assembly and a blank instrument face.
  pipe(0,.843,1.1,.041,.27,alloy)
  pipe(0,.77,1.1,.084,.06,blue)
  box(0,.87,1.1,.133,.112,.129,amber)
  pipe(0,.87,1.206,.025,.1,dark,'z')
  add(new T.TorusGeometry(.104,.013,8,32),0xca4629,0,.87,1.264)
  for(let i=0;i<3;i++)add(new T.BoxGeometry(.2,.014,.013).rotateZ(i*Math.PI/3),0xca4629,0,.87,1.264)
  pipe(0,1.129,1.1,.14,.192,blue,'z')
  pipe(0,1.129,1.2,.127,.047,steel,'z')
  pipe(0,1.129,1.23,.108,.02,dark,'z')
  box(0,1.14,1.243,.137,.053,.008,0x679796)
  for(const x of [-.045,0,.045])pipe(x,1.08,1.244,.01,.012,enamel,'z')
  // Instrument gland, armored return lead and bezel fasteners.
  pipe(.152,1.129,1.1,.043,.08,alloy,'x')
  pipe(.194,1.129,1.1,.032,.04,dark,'x')
  const lead=new T.CatmullRomCurve3([
    new T.Vector3(.21,1.129,1.1),new T.Vector3(.294,1.12,1.1),
    new T.Vector3(.33,.99,1.08),new T.Vector3(.32,.72,.85),
    new T.Vector3(.32,.2,.83)])
  add(new T.TubeGeometry(lead,24,.012,8,false),dark,0,0,0)
  for(let i=0;i<6;i++){
    const t=i*Math.PI/3
    pipe(.117*Math.cos(t),1.129+.117*Math.sin(t),1.225,.006,.008,dark,'z')
  }
  pipe(0,.87,1.264,.032,.047,alloy,'z')
  pipe(0,.87,1.29,.019,.015,dark,'z')
  // Fixed work light, independent of instrument state.
  pipe(-2.06,1.31,1.45,.038,2.22,alloy)
  box(-1.84,2.43,1.45,.51,.06,.064,dark)
  box(-1.63,2.38,1.45,.32,.075,.18,alloy)
  box(-1.63,2.335,1.45,.285,.018,.156,enamel)
  if(night){
    const lamp=new T.PointLight(0xffe7c5,7,4.6,2)
    lamp.position.set(-1.56,height+2.53,1.47)
    parent.add(lamp)
  }
  // Vertical exhaust with an open-looking rim and independent support.
  pipe(1.75,1.55,1.1,.16,2.68,steel)
  for(const y of [.4,.93,1.91,2.82])pipe(1.75,y,1.1,.18,.062,blue)
  pipe(1.75,2.892,1.1,.145,.006,dark)
  for(const x of [1.5,2])box(x,.63,1.1,.052,.86,.052,dark)
  box(1.75,1.07,1.1,.56,.054,.06,dark)
  const geometry=mergeGeometries(parts)
  const mesh=new T.Mesh(geometry,new T.MeshStandardMaterial({vertexColors:true,roughness:.44,metalness:.24}))
  mesh.name='gas-skid'
  mesh.position.y=height+.275
  mesh.userData={unitId:parent.name,objectType:'unit',objectId:parent.name}
  mesh.castShadow=mesh.receiveShadow=true
  parent.add(mesh)
}
