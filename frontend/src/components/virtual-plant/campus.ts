import * as T from "three";

// Architectural context only. These meshes never participate in process picking.
export function campus(scene:T.Scene) {
  const boxes: number[][]=[], leaves:number[][]=[]
  function box(x:number,y:number,z:number,w:number,h:number,d:number,c:number){
    boxes.push([x,y,z,w,h,d,c])
  }
  let seed=731
  const rand=()=> (seed=seed*16807%2147483647)/2147483647
  function tree(x:number,z:number){
    const r=.48+rand()*.45
    box(x,.62,z,.13,1.3,.13,0x675343)
    for(let i=0;i<6;i++){
      const a=i*1.257
      leaves.push([x+.52*r*Math.cos(a),1+r*(i===5?1.2:.65+rand()*.3),z+.52*r*Math.sin(a),r*.68,r*.95,r*.67,[0x447658,0x56814e,0x749952,0x497e65][Math.floor(rand()*4)]])
    }
  }
  box(0,-.34,-3,260,.4,260,0x89a477)
  box(0,-.16,-3,46,.16,30,0x59636a)
  box(0,-.09,-3,40,.17,26,0xc0c5bf)
  // Slab joints, service lanes, kerbs and perimeter rail.
  for(let i=-19;i<20;i+=2) box(i,-.004,-3,.018,.002,26,0x909c9c)
  for(let i=-15;i<10;i+=2) box(0,-.004,i,40,.002,.018,0x909c9c)
  for(const s of [-1,1]){
    box(0,.03,-3+s*13,40,.09,.14,0xe7e8de)
    box(s*20,.03,-3,.14,.09,26,0xe7e8de)
    for(let i=-20;i<=20;i+=2) box(i,-.073,-3+s*14.45,.96,.01,.058,0xffecae)
    for(let i=-12;i<=12;i+=2) box(s*21.5,-.073,i-3,.058,.01,.96,0xffecae)
    for(let i=-24;i<=24;i+=2){
      box(i,.44,-3+s*16,.1,1.12,.1,0x52697a)
      if(i%4===0) tree(i,-3+s*17.6)
      if(i%8===0){
        box(i,1.42,-3+s*15.6,.075,3,.075,0x475461)
        box(i,2.94,-3+s*15.26,.24,.09,.79,0xd7e5ec)
      }
    }
    for(const y of [.18,.82]) box(0,y,-3+s*16,48,.06,.06,0x637885)
    for(let i=-14;i<=14;i+=3) tree(s*24,i-3)
    for(let i=0;i<97;i++) tree(rand()*78-39,-3+s*(20+rand()*15))
    for(let i=0;i<62;i++) tree(s*(26+rand()*12),rand()*42-24)
  }
  for(const [x,z,w,d] of [[-17,-10,4,9],[16,-5,4,12],[-2,-7,2,5],[11,7,2,4]]){
    box(x,.03,z,w,.09,d,0xf3f0df)
    box(x,.08,z,w-.23,.07,d-.23,0x7ba063)
    for(let j=1;j<d;j+=2.6)tree(x,z-d/2+j)
  }
  for(let i=0;i<9;i++)box(-11+i*.34,-.07,11.48,.19,.01,2.52,0xecebdd)
  for(let i=0;i<8;i++){
    const x=i*13-42,h=2+rand()*6
    const z=-43-rand()*12
    box(x,h/2,z,9,h,6,0xd4d6ce)
    box(x,h,z,9.2,.18,6.2,0x768ea0)
    box(x-2,h+.37,z,2,.75,2,0x98abb6)
    for(let y=1;y<h;y+=1.4) for(let j=0;j<7;j++)box(x+j*1.18-3.54,y,z+3,.82,.62,.04,0x698491)
  }
  function batch(geo:T.BufferGeometry,items:number[][]){
    const mesh=new T.InstancedMesh(geo,new T.MeshStandardMaterial({roughness:.91}),items.length)
    items.forEach(([x,y,z,w,h,d,c],i)=>{
      mesh.setMatrixAt(i,new T.Matrix4().makeScale(w,h,d).setPosition(x,y,z))
      mesh.setColorAt(i,new T.Color(c))
    })
    mesh.receiveShadow=mesh.castShadow=true
    scene.add(mesh)
    return mesh
  }
  batch(new T.BoxGeometry(),boxes)
  addGrain(batch(new T.IcosahedronGeometry(1,1),leaves).material,true)
}

export function rippleMap(){
  const size=256, bytes=new Uint8Array(size*size*4)
  for(let i=0;i<size*size;i++){
    const x=(i%size)*Math.PI*2/size,y=Math.floor(i/size)*Math.PI*2/size
    const wave=Math.sin(5*x+3*Math.cos(y*3))+Math.sin(13*y+2*Math.sin(x*6))
    bytes[4*i]=128+22*wave+14*Math.sin(32*x+wave)
    bytes[4*i+1]=128+31*Math.sin(y*23+wave)+14*Math.cos(x*7+y*43)
    bytes[4*i+2]=bytes[4*i+3]=255
  }
  const map=new T.DataTexture(bytes,size,size)
  map.wrapS=map.wrapT=T.RepeatWrapping
  map.magFilter=T.LinearFilter
  map.minFilter=T.LinearMipmapLinearFilter
  map.generateMipmaps=map.needsUpdate=true
  map.repeat.set(3,2)
  return map
}

// Stable in model space so surface detail follows the solids during camera motion.
export function addGrain(material:T.MeshStandardMaterial,foliage=false){
  material.customProgramCacheKey=()=>foliage?"canopy-v1":"mineral-v1"
  material.onBeforeCompile=shader=>{
    shader.vertexShader="varying vec3 vSolid;\n"+shader.vertexShader.replace("#include <begin_vertex>",`
      #include <begin_vertex>
      #ifdef USE_INSTANCING
        vSolid=(instanceMatrix*vec4(position,1.)).xyz;
      #else
        vSolid=position;
      #endif
    `)
    shader.fragmentShader=`
      varying vec3 vSolid;
      float solidHash(vec3 p){
        p=fract(p*vec3(.1031,.103,.0973));
        p+=dot(p,p.yxz+33.33);
        return fract((p.x+p.y)*p.z);
      }
      float grain(vec3 p){
        vec3 a=floor(p),f=smoothstep(vec3(0.),vec3(1.),fract(p));
        vec3 i=vec3(1.,0.,0.);
        return mix(
          mix(mix(solidHash(a),solidHash(a+i),f.x),mix(solidHash(a+i.yxz),solidHash(a+i+i.yxz),f.x),f.y),
          mix(mix(solidHash(a+i.yzx),solidHash(a+i+i.yzx),f.x),mix(solidHash(a+i.yxx),solidHash(a+1.),f.x),f.y),f.z);
      }
    `+shader.fragmentShader.replace("#include <color_fragment>",`
      #include <color_fragment>
      float fineDetail=1.-smoothstep(.008,.06,length(fwidth(vSolid)));
      ${foliage?`
        float clumps=grain(vSolid*6.);
        float leaves=grain(vSolid*31.);
        diffuseColor.rgb*=.44+.76*clumps+(leaves-.5)*.91*fineDetail;
        if(clumps+.7*leaves<.49*fineDetail)discard;
      `:`
        float stone=grain(vSolid*4.)-.5;
        float pores=solidHash(floor(vSolid*260.))-.5;
        float runoff=grain(vSolid*vec3(39.,1.4,39.))-.5;
        diffuseColor.rgb*=.975+stone*.11+fineDetail*(pores*.14+runoff*.11);
      `}
    `)
  }
}
