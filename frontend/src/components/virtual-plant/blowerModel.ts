import * as T from 'three'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'

export type Part = 'motor'|'shaft'|'wheel'|'shell'
export function blowerModel(canvas:HTMLCanvasElement, select:(part:Part)=>void) {
  const renderer=new T.WebGLRenderer({canvas,antialias:true})
  renderer.setPixelRatio(Math.min(devicePixelRatio,2))
  renderer.shadowMap.enabled=true
  renderer.shadowMap.type=T.PCFShadowMap
  const scene=new T.Scene()
  scene.background=new T.Color(0xe5e9e8)
  const camera=new T.PerspectiveCamera(34,1,.1,60)
  const controls=new OrbitControls(camera,canvas)
  controls.enablePan=false
  controls.minDistance=4
  controls.maxDistance=24
  controls.maxPolarAngle=Math.PI*.49
  controls.target.set(0,.1,0)
  function reset(){
    camera.position.set(9,4.3,10)
    controls.update()
  }
  reset()
  const resize=new ResizeObserver(()=>{
    const w=canvas.clientWidth,h=canvas.clientHeight
    if(!w||!h)return
    renderer.setSize(w,h,false)
    camera.aspect=w/h
    camera.zoom=Math.min(1,camera.aspect/1.34)
    camera.updateProjectionMatrix()
  })
  resize.observe(canvas)
  scene.add(new T.HemisphereLight(0xffffff,0x9faabb,1.8))
  const sun=new T.DirectionalLight(0xfff5e4,2.4)
  sun.position.set(4,8,4)
  sun.castShadow=true
  sun.shadow.mapSize.set(2048,2048)
  sun.shadow.normalBias=.012
  scene.add(sun)
  const rim=new T.DirectionalLight(0xc9ebff,2)
  rim.position.set(-3,2,-5)
  scene.add(rim)
  const rotor=new T.Group(),cover=new T.Group()
  scene.add(rotor,cover)
  const teal=0x136563,steel=0x90a4ac,dark=0x253643,gold=0xf1a53b
  const items:T.Mesh<T.BufferGeometry,T.MeshStandardMaterial>[]=[]
  function mesh(geo:T.BufferGeometry,color:number,x:number,y:number,z:number,part?:Part,parent:T.Object3D=scene){
    const mat=new T.MeshStandardMaterial({color,metalness:color===steel ? .62 : .22,roughness:.36})
    const obj=new T.Mesh(geo,mat)
    obj.position.set(x,y,z)
    obj.castShadow=obj.receiveShadow=true
    obj.userData.part=part
    items.push(obj)
    parent.add(obj)
    return obj
  }
  function box(w:number,h:number,d:number,...args:Parameters<typeof mesh> extends [unknown,...infer A]?A:never){
    return mesh(new T.BoxGeometry(w,h,d),...args)
  }
  function disk(x:number,r:number,len:number,color:number,part:Part,parent:T.Object3D=scene,y=0,z=0){
    const m=mesh(new T.CylinderGeometry(r,r,len,64),color,x,y,z,part,parent)
    m.rotation.z=Math.PI/2
  }
  function ring(x:number,r:number,t:number,color:number,parent:T.Object3D=scene){
    mesh(new T.TorusGeometry(r,t,12,80),color,x,0,0,'shell',parent).rotation.y=Math.PI/2
  }
  const floor=mesh(new T.PlaneGeometry(100,100),0x95a2aa,0,-1.66,0)
  floor.rotation.x=-Math.PI/2
  floor.castShadow=false
  floor.material.metalness=0
  floor.material.roughness=1
  scene.fog=new T.Fog(0xe5e9e8,16,32)
  box(6.6,.18,2.6,dark,0,-1.49,0)
  for(const x of [-2.5,-1.1,1.23,2.01]){
    box(.28,.22,2.25,steel,x,-1.3,0)
    if(x<0)box(.22,.75,1.1,teal,x,-.87,0,'motor')
    else for(const z of [-.73,.73])box(.18,.31,.24,teal,x,-1.07,z,'shell')
    for(const z of [-.91,.91])mesh(new T.CylinderGeometry(.085,.085,.075,6),dark,x,-1.16,z)
  }
  disk(-1.8,.78,2.2,teal,'motor')
  for(let i=0;i<32;i++){
    const a=i*Math.PI/16
    box(1.7,.14,.048,teal,-1.85,.82*Math.cos(a),.82*Math.sin(a),'motor').rotation.x=a
  }
  disk(-2.99,.81,.27,dark,'motor')
  disk(-.77,.82,.13,dark,'motor')
  disk(-.61,.62,.24,teal,'motor')
  disk(-.44,.32,.14,steel,'motor')
  box(.85,.42,.65,dark,-1.93,.91,0,'motor')
  box(.9,.06,.7,teal,-1.93,1.14,0,'motor')
  disk(.92,.137,2.72,steel,'shaft',rotor)
  disk(.17,.29,.48,dark,'shaft',rotor)
  for(const x of [.01,.33])disk(x,.33,.14,gold,'shaft',rotor)
  box(.5,.04,.1,steel,.17,.33,0,'shaft',rotor)
  disk(1.23,1.32,.18,teal,'shell')
  const casing=mesh(new T.CylinderGeometry(1.32,1.32,1,80,1,true),teal,1.77,0,0,'shell')
  casing.rotation.z=Math.PI/2
  casing.material.side=T.DoubleSide
  // Keep the inner wall dark even at grazing view angles.
  const liner=mesh(new T.CylinderGeometry(1.26,1.26,.94,80,1,true),dark,1.78,0,0,'shell')
  liner.rotation.z=Math.PI/2
  liner.material.side=T.BackSide
  liner.material.roughness=.96
  ring(1.79,1.32,.04,teal)
  box(1.05,1.32,.68,teal,1.76,.91,-1.47,'shell')
  box(1.25,.1,.92,dark,1.76,1.59,-1.47,'shell')
  box(.94,.02,.57,0x080f12,1.76,1.65,-1.47,'shell')
  disk(1.4,1.08,.09,dark,'wheel',rotor)
  disk(1.83,.3,.86,gold,'wheel',rotor)
  disk(2.29,.18,.11,steel,'wheel',rotor)
  for(let i=0;i<12;i++){
    const blade=new T.Shape()
    blade.moveTo(.24,0)
    blade.quadraticCurveTo(.76,.02,.91,.5)
    blade.lineTo(.96,.47)
    blade.quadraticCurveTo(.8,-.04,.24,-.06)
    blade.closePath()
    const geo=new T.ExtrudeGeometry(blade,{depth:.64,bevelSize:.009,bevelThickness:.009,bevelSegments:2})
    geo.rotateY(Math.PI/2)
    mesh(geo,gold,1.45,0,0,'wheel',rotor).rotation.x=i*Math.PI/6
  }
  ring(2.24,1.29,.096,steel)
  for(let i=0;i<16;i++){
    const angle=i*Math.PI/8
    disk(2.34,.048,.06,dark,'shell',scene,1.29*Math.cos(angle),1.29*Math.sin(angle))
  }
  const face=mesh(new T.RingGeometry(.46,1.28,80),teal,2.25,0,0,'shell',cover)
  face.rotation.y=Math.PI/2
  face.material.side=T.DoubleSide
  const intake=mesh(new T.CylinderGeometry(.46,.46,.64,64,1,true),teal,2.56,0,0,'shell',cover)
  intake.material.side=T.DoubleSide
  intake.rotation.z=Math.PI/2
  ring(2.88,.48,.075,steel,cover)
  const ray=new T.Raycaster()
  let origin:T.Vector2|undefined
  canvas.onpointerdown=e=>{origin=new T.Vector2(e.clientX,e.clientY)}
  canvas.onpointerup=e=>{
    const p=new T.Vector2(e.clientX,e.clientY)
    if(!origin||p.distanceTo(origin)>5)return
    const b=canvas.getBoundingClientRect()
    p.set((p.x-b.left)/b.width*2-1,1-(p.y-b.top)/b.height*2)
    ray.setFromCamera(p,camera)
    const hit=ray.intersectObjects(items.filter(o=>o.parent!==cover||cover.visible),false)[0]
    if(hit?.object.userData.part)select(hit.object.userData.part)
  }
  return {
    reset,
    draw(dt:number,part:Part,closed:boolean){
      rotor.rotation.x+=dt*1.65
      cover.visible=closed
      for(const item of items)item.material.emissive.setHex(item.userData.part===part?0x253c3a:0)
      renderer.render(scene,camera)
    },
    dispose(){
      resize.disconnect()
      controls.dispose()
      canvas.onpointerup=canvas.onpointerdown=null
      for(const obj of items){obj.geometry.dispose();obj.material.dispose()}
      sun.shadow.dispose()
      renderer.dispose()
    }
  }
}
