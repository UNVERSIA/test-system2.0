import * as T from "three"
import { Reflector } from "three/addons/objects/Reflector.js"

// Share a single low-resolution render target across inspection stops.
export function inspectionWater(map:T.Texture){
  const mirror=new Reflector(new T.PlaneGeometry(1,1),{
    textureWidth:640,textureHeight:360,multisample:0,clipBias:.002,
    shader:{
      name:"BasinReflection",
      uniforms:Object.fromEntries(["tDiffuse","textureMatrix","color","ripples","elapsed","air"].map(k=>[k,{value:null}])),
      vertexShader:`
        uniform mat4 textureMatrix;
        varying vec4 reflected;
        varying vec3 world;
        void main(){
          reflected=textureMatrix*vec4(position,1.);
          world=(modelMatrix*vec4(position,1.)).xyz;
          gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
        }`,
      fragmentShader:`
        uniform sampler2D tDiffuse,ripples;
        uniform float elapsed,air;
        varying vec4 reflected;
        varying vec3 world;
        #include <common>
        #include <fog_pars_fragment>
        void main(){
          vec2 p=world.xz;
          vec2 a=texture2D(ripples,p*.32+elapsed*vec2(.022,.041)).rg-.5;
          vec2 b=texture2D(ripples,vec2(p.y,-p.x)*.56-elapsed*vec2(.028,.014)).rg-.5;
          vec2 slope=a+b*.66;
          vec3 view=normalize(cameraPosition-world);
          vec3 n=normalize(vec3(slope.x*.48,1.,slope.y*.48));
          float glancing=1.-clamp(dot(n,view),0.,1.);
          vec2 uv=reflected.xy/reflected.w+slope*vec2(.029,.078);
          vec3 image=texture2D(tDiffuse,clamp(uv,.001,.999)).rgb;
          vec3 water=vec3(.008,.133,.142)*(1.+slope.y*.6);
          vec3 rgb=mix(water,image,.16+.72*pow(glancing,3.));
          float sun=max(0.,dot(reflect(-view,n),normalize(vec3(-15.,24.,12.))));
          rgb+=vec3(1.,.97,.84)*pow(sun,220.)*.8;
          float band=pow(abs(sin(p.x*2.8+.1*sin(p.y*6.)+slope.x)),6.);
          float fizz=smoothstep(.23,.55,length(slope));
          rgb+=vec3(.39,.59,.58)*air*band*fizz;
          gl_FragColor=vec4(rgb,1.);
          #include <tonemapping_fragment>
          #include <colorspace_fragment>
        }`
    }
  })
  const uniforms=(mirror.material as T.ShaderMaterial).uniforms
  uniforms.ripples.value=map
  mirror.rotation.x=-Math.PI/2
  mirror.position.y=.021
  return {
    update(surface:T.Mesh|undefined,near:boolean,air:boolean,elapsed:number){
      mirror.visible=!!surface?.visible && near
      if(!mirror.visible||!surface)return
      if(mirror.parent!==surface){
        surface.add(mirror)
        const {width,depth}=(surface.geometry as T.BoxGeometry).parameters
        mirror.scale.set(width,depth,1)
      }
      uniforms.elapsed.value=elapsed
      uniforms.air.value=air?1:0
    },
    dispose(){
      mirror.removeFromParent()
      mirror.geometry.dispose()
      mirror.dispose()
    }
  }
}
