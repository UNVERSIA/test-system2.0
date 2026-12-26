<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from "vue";
import { inspectionWater } from "./inspectionWater"
import { gasSkid } from "./gasSkid"
import { barScreen } from "./barScreen"
import { airHeader } from "./airHeader"
import { campus, rippleMap, addGrain } from "./campus";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import {
  useVirtualPlantStore,
  type SensorState,
  type ConnectionConfig,
  type UnitConfig,
} from "../../stores/virtualPlant";

const store = useVirtualPlantStore();
type Overlay = {selected:string; labels:Record<string,{reading:string;issue:boolean}>}
const emit = defineEmits<{locate:[unitId:string]}>()
const props = defineProps<{ gateway?:Overlay; suspended?:boolean; showcase?:boolean; night?:boolean; pins?:boolean; layer?: "name" | "methane" | "ch4_concentration" }>();
const selectedId = computed(()=>props.gateway?.selected ?? store.selectedUnitId)
function selectedLayout(){
  return store.config?.units.find(u=>u.id===selectedId.value)?.visual_layout
}
function chooseUnit(id:string){
  if(props.gateway){
    if(props.gateway.labels[id]) emit("locate",id)
  } else { void store.selectUnit(id); emit("locate",id) }
}
const readings = computed(() => {
  if(props.gateway) return new Map(Object.entries(props.gateway.labels).map(([id,item])=>[id,item.reading]))
  const state = store.state;
  const result = new Map<string, string>();
  if (!state || !props.layer || props.layer === "name") return result;
  for (const unit of state.units) {
    const points = unit.sensors.filter(s => s.metric === props.layer);
    if (state.data_mode === "UPLOADED" && points.length > 1) {
      result.set(unit.unit_id, points.filter(s => s.value != null).length + "/" + points.length + " 测点");
      continue;
    }
    const sensor = points[0];
    const demo = state.data_mode === "DEMO";
    if(demo && unit.methane_mg_l==null){result.set(unit.unit_id,"未配置");continue}
    const value = demo ? (props.layer === "methane" ? unit.methane_mg_l : null) : sensor?.value;
    const suffix = demo ? "mg/L" : sensor?.unit;
    const held = !demo && sensor?.sampled_at && state.timestamp &&
      Date.parse(sensor.sampled_at) < Date.parse(state.timestamp);
    const bad = !demo && sensor?.quality_code?.trim().toUpperCase() !== "GOOD";
    result.set(unit.unit_id, typeof value === "number"
      ? [bad && "疑值", held && "沿用", Number(value.toPrecision(4)), suffix].filter(x => x || x === 0).join(" ")
      : sensor && !demo ? "缺测" : "无测点");
  }
  return result;
});
const host = ref<HTMLElement | null>(null);
const canvas = ref<HTMLCanvasElement | null>(null);
const sceneError = ref("");
const sceneReady = ref(false);
const labels = ref<
  {
    id: string;
    name: string;
    x: number;
    y: number;
    anchorX?: number;
    anchorY?: number;
    visible: boolean;
    risk: string;
  }[]
>([]);
let scene: THREE.Scene,
  camera: THREE.PerspectiveCamera,
  renderer: THREE.WebGLRenderer,
  controls: OrbitControls,
  frame = 0,
  resizeObserver: ResizeObserver | undefined;
const unitGroups = new Map<string, THREE.Group>();
const unitBodies = new Map<string, THREE.Mesh>();
const waterSurfaces = new Map<string, THREE.Mesh>();
const equipmentMeshes = new Map<string, THREE.Mesh>();
const sensorMeshes = new Map<string, THREE.Mesh>();
const pipeObjects: THREE.Object3D[] = [];
const rotors: {drive:THREE.Mesh;rotor:THREE.Mesh}[] = [];
const normalMap = rippleMap();
let reflection: ReturnType<typeof inspectionWater> | undefined
let waterTime=0
let bubblePoints: THREE.Points | undefined;
let lastLabelUpdate = 0;
let cruiseAngle = 0.55;
const riskColors = {
  normal: 0x32c6a6,
  attention: 0xe3bd63,
  high: 0xe58542,
  critical: 0xef4f5f,
  unknown: 0x71808a,
};

function material(color: string | number, metalness = 0.25) {
  return new THREE.MeshStandardMaterial({ color, roughness: 0.58, metalness });
}
function tagged(
  mesh: THREE.Object3D,
  unitId: string,
  objectType = "unit",
  objectId = unitId,
) {
  mesh.userData = { unitId, objectType, objectId };
  return mesh;
}
function addBox(
  group: THREE.Group,
  size: number[],
  position: number[],
  color: string,
  unitId: string,
) {
  const mesh = tagged(
    new THREE.Mesh(
      new THREE.BoxGeometry(size[0], size[1], size[2]),
      material(color),
    ),
    unitId,
  ) as THREE.Mesh;
  mesh.position.set(position[0], position[1], position[2]);
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  group.add(mesh);
  return mesh;
}
// Repeated architectural details share one draw call per unit.
type Part = [number, number, number, number, number, number, string];
function addDetails(group: THREE.Group, id: string, parts: Part[]) {
  const mesh = new THREE.InstancedMesh(new THREE.BoxGeometry(), material("#ffffff", 0.18), parts.length);
  parts.forEach(([w,h,d,x,y,z,color], i) => {
    mesh.setMatrixAt(i, new THREE.Matrix4().makeScale(w,h,d).setPosition(x,y,z));
    mesh.setColorAt(i, new THREE.Color(color));
  });
  mesh.castShadow = mesh.receiveShadow = true;
  group.add(tagged(mesh,id));
  return mesh;
}
function createTank(group: THREE.Group, unit: UnitConfig, circular = false) {
  const [sx, sy, sz] = unit.visual_layout.size;
  const wall = material(unit.visual_layout.color);
  const radius = Math.min(sx, sz) * 0.48;
  const base = new THREE.Mesh(circular
    ? new THREE.CylinderGeometry(radius,radius,0.12,48)
    : new THREE.BoxGeometry(sx,0.12,sz), wall);
  base.position.y = 0.06;
  base.receiveShadow = true;
  group.add(tagged(base,unit.id));
  if (circular) {
    const ring = new THREE.Shape();
    ring.absarc(0,0,radius,0,Math.PI*2,false);
    const hole = new THREE.Path();
    hole.absarc(0,0,radius-0.16,0,Math.PI*2,true);
    ring.holes.push(hole);
    const shell = new THREE.Mesh(new THREE.ExtrudeGeometry(ring,{depth:sy,bevelEnabled:false}),wall);
    shell.rotation.x = -Math.PI/2;
    group.add(tagged(shell,unit.id));
  } else {
    const parts: Part[] = [];
    for (const side of [-1,1]) {
      const x = side*(sx/2-0.09), z = side*(sz/2-0.09);
      parts.push([sx,sy,0.18,0,sy/2,z,"#b8c5cc"],
        [0.18,sy,sz-0.36,x,sy/2,0,"#b8c5cc"],
        [sx+0.08,0.1,0.26,0,sy,z,"#a6b7bb"],
        [0.26,0.1,sz,x,sy,0,"#a6b7bb"]);
      for (const y of [sy+0.28,sy+0.52]) {
        parts.push([sx,0.035,0.035,0,y,z,"#db9a31"],[0.035,0.035,sz,x,y,0,"#db9a31"]);
      }
      for (let i=0;i<=6;i++) parts.push([0.04,0.5,0.04,(sx-0.18)*(i/6-0.5),sy+0.26,z,"#62747c"]);
      for (let i=1;i<4;i++) parts.push([0.04,0.5,0.04,x,sy+0.26,(sz-0.18)*(i/4-0.5),"#62747c"]);
    }
    parts.push([0.58,0.1,sz,0,sy+0.06,0,"#73878e"]);
    if (["aerobic_tank","mbr_tank"].includes(unit.id)) airHeader(group,unit.id,sx,sy,sz)
    for(let i=0;i<72;i++)parts.push([.52,.009,.018,0,sy+.114,sz*((i+.5)/72-.5),"#afbec3"])
    for(const side of [-1,1])parts.push([.024,.024,sz,side*.27,sy+.4,0,"#edab33"])
    // Bridge, electrical enclosure, conduit, handrails and wall stiffeners
    for(const side of [-1,1]){
      for(let i=0;i<=5;i++){
        parts.push([.1,sy,.13,(sx-.32)*(i/5-.5),sy/2,side*sz/2,"#c2c8c6"],
          [.028,.51,.028,side*.27,sy+.37,(sz-.22)*(i/5-.5),"#475b65"]);
      }
      parts.push([.04,.045,sz,side*.27,sy+.63,0,"#f5ad31"],
        [sx,.19,.06,0,.21,side*(sz/2+.03),"#285376"]);
    }
    parts.push([.46,.64,.29,.64,sy+.34,sz/2-.13,"#d6dedf"],
      [.31,.15,.02,.64,sy+.48,sz/2+.023,"#183344"],
      [.32,.24,.47,0,sy+.23,0,"#20669d"]);
    for(let j=0;j<3;j++)parts.push([.046,.046,.024,.54+j*.1,sy+.31,sz/2+.023,["#18a675","#ecb447","#d54e43"][j]]);
    for(let i=0;i<11;i++){
      parts.push([.36,.028,.015,0,sy+.27+i*.017,.236,"#7296aa"]);
    }
    parts.push([.42,.015,.27,.64,sy+.67,sz/2-.12,"#657b83"],
      [.38,.49,.018,.64,sy+.33,sz/2+.015,"#97a8ae"]);
    for(let i=0;i<6;i++) parts.push([.21,.009,.03,.64,sy+.13+i*.018,sz/2+.03,"#41596a"]);
    if (unit.id === "mbr_tank") {
      for (let i=0;i<8;i++) parts.push([0.14,sy*0.8,sz*0.58,(i-3.5)*sx/10,sy*0.5,0,"#a2c3cc"]);
    }
    addGrain(addDetails(group,unit.id,parts).material);
  }
  const surface = new THREE.Mesh(circular
    ? new THREE.CylinderGeometry(radius-0.16,radius-0.16,0.04,48)
    : new THREE.BoxGeometry(sx-0.36,0.04,sz-0.36),
    new THREE.MeshStandardMaterial({color:0x097786,transparent:true,opacity:0.91,roughness:0.29,metalness:0.04}));
  group.add(tagged(surface,unit.id));
  waterSurfaces.set(unit.id,surface);
  surface.material.normalMap = normalMap;
  return base;
}
function createChannel(group: THREE.Group, unit: UnitConfig) {
  const [sx, sy, sz] = unit.visual_layout.size;
  const floor = addBox(
    group,
    [sx, 0.25, sz],
    [0, 0.12, 0],
    unit.visual_layout.color,
    unit.id,
  );
  addBox(
    group,
    [sx, 0.8, 0.18],
    [0, 0.52, -sz / 2],
    unit.visual_layout.color,
    unit.id,
  );
  addBox(
    group,
    [sx, 0.8, 0.18],
    [0, 0.52, sz / 2],
    unit.visual_layout.color,
    unit.id,
  );
  const screened = unit.id === "coarse_screen" || unit.id === "fine_screen"
  if (screened) barScreen(group,unit.id,!!props.night)
  else for (let x = -sx * 0.35; x < sx * 0.4; x += 0.35) {
    const bar = addBox(
      group,
      [0.06, 1, sz * 0.75],
      [x, 0.68, 0],
      "#90a9b5",
      unit.id,
    );
    bar.rotation.z = -0.16;
  }
  const water = tagged(
    new THREE.Mesh(
      new THREE.BoxGeometry(sx * 0.94, 0.1, sz * (screened ? .93 : .72)),
      new THREE.MeshStandardMaterial({
        color: 0x2f9fbd,
        transparent: true,
        opacity: 0.72,
      }),
    ),
    unit.id,
  );
  water.position.y = 0.38;
  if (screened) (water as THREE.Mesh<THREE.BoxGeometry, THREE.MeshStandardMaterial>).material.normalMap = normalMap;
  group.add(water);
  waterSurfaces.set(unit.id, water as THREE.Mesh);
  return floor;
}
function createBuilding(
  group: THREE.Group,
  unit: UnitConfig,
  equipmentHall = false,
) {
  const [sx, sy, sz] = unit.visual_layout.size;
  const body = addBox(
    group,
    [sx, sy, sz],
    [0, sy / 2, 0],
    unit.visual_layout.color,
    unit.id,
  );
  addGrain(body.material as THREE.MeshStandardMaterial)
  const parts: Part[] = [
    [sx+0.22,0.16,sz+0.22,0,sy+0.08,0,"#425d6c"],
    [sx-0.16,0.07,sz-0.16,0,sy+0.18,0,"#afbec5"],
    [sx+0.05,0.18,sz+0.05,0,sy*0.86,0,"#077a83"],
    [sx+0.08,0.24,sz+0.08,0,0.14,0,"#425d6c"],
    [sx*0.31,sy*0.55,0.09,0,sy*0.275,sz/2+0.05,"#384c59"],
    [sx*0.42,0.06,0.48,0,sy*0.56,sz/2+0.17,"#b4c7cc"],
  ];
  for(let i=0;i<22;i++)parts.push([.04,.06,sz-.16,sx*(i/22-.48),sy+.24,0,"#8195a0"]);
  for(let i=1;i<9;i++) parts.push([sx*0.29,0.025,0.04,0,sy*i*0.058,sz/2+0.11,"#a5b7bf"]);
  for(const sign of [-1,1]) {
    for (let i=0;i<4;i++) {
      const z=(i-1.5)*sz*0.225;
      parts.push([0.08,sy*0.27,sz*0.18,sign*(sx/2+0.02),sy*0.58,z,"#213d51"],
        [0.1,sy*0.19,sz*0.16,sign*(sx/2+0.03),sy*0.58,z,"#5fa0b2"]);
    }
    parts.push([0.1,sy,0.1,sign*(sx/2-0.08),sy/2,sz/2+0.03,"#b3c8ce"]);
    if (!equipmentHall) parts.push([sx*0.19,0.52,0.08,sign*sx*0.32,sy*0.65,sz/2+0.01,"#21475a"]);
    const x=sign*sx*0.29;
    parts.push([0.82,0.48,0.84,x,sy+0.45,-sz*0.31,"#556e7c"]);
    for(let i=0;i<6;i++) parts.push([0.72,0.04,0.055,x,sy+0.71,-sz*0.31+(i-2.5)*0.12,"#b6c7cc"]);
  }
  addDetails(group,unit.id,parts);
  if(props.night){
    const lights:Part[]=[]
    for(const side of [-1,1]){
      for(let i=0;i<4;i++)for(let j=0;j<3;j++){
        lights.push([.035,sy*.154,sz*.043,side*(sx/2+.096),sy*.58,sz*((i-1.5)*.225+(j-1)*.052),"#ffd389"])
      }
      if(!equipmentHall)for(let j=0;j<3;j++)
        lights.push([sx*.049,.37,.032,side*sx*.32+(j-1)*sx*.058,sy*.65,sz/2+.064,"#ffd389"])
    }
    const panes=addDetails(group,unit.id,lights)
    Object.assign(panes.material,{emissive:new THREE.Color(0xffc580),emissiveIntensity:1.25})
  }
  if (equipmentHall) {
    for (let x = -sx * 0.25; x <= sx * 0.25; x += sx * 0.25) {
      const fan = tagged(
        new THREE.Mesh(
          new THREE.CylinderGeometry(0.38, 0.38, 0.18, 20),
          material("#80a7b2", 0.7),
        ),
        unit.id,
      );
      fan.rotation.x = Math.PI / 2;
      fan.position.set(x, sy * 0.68, sz / 2 + 0.14);
      group.add(fan);

    }
  }
  return body;
}
function createOutlet(group: THREE.Group, unit: UnitConfig) {
  const [sx, , sz] = unit.visual_layout.size;
  const body = createChannel(group, unit);
  const gate = addBox(
    group,
    [0.18, 1.6, sz * 0.85],
    [sx / 2 - 0.15, 0.8, 0],
    "#b7c4ca",
    unit.id,
  );
  gate.rotation.z = 0.05;
  return body;
}
function createEquipment(group: THREE.Group, unit: UnitConfig) {
  unit.equipment.forEach((item, index) => {
    const isMixer = item.type === "mixer";
    const mesh = tagged(
      new THREE.Mesh(
        isMixer
          ? new THREE.CylinderGeometry(0.2, 0.2, 0.6, 16)
          : new THREE.BoxGeometry(0.55, 0.45, 0.55),
        material("#d3a14f", 0.65),
      ),
      unit.id,
      "equipment",
      item.id,
    ) as THREE.Mesh;
    mesh.position.set(
      -unit.visual_layout.size[0] * 0.28 + index * 0.8,
      unit.visual_layout.size[1] + 0.5,
      0,
    );
    // Support the drive independently of the rotating part.
    const [x,y,z]=mesh.position.toArray();
    addDetails(group,unit.id,[
      [.74,.1,.72,x,y-.34,z,"#455461"],
      [.14,.54,.16,x-.26,y-.54,z,"#718591"],
      [.14,.54,.16,x+.26,y-.54,z,"#718591"]
    ]);
    mesh.castShadow = true;
    group.add(mesh);
    equipmentMeshes.set(item.id, mesh);
    const fins:Part[]=[]
    if(isMixer){
      for(let i=0;i<8;i++)fins.push([.425,.018,.22,x,y-.18+i*.05,z,"#436577"])
      fins.push([.24,.18,.15,x,y,z+.2,"#314d60"],[.18,.085,.014,x,y,z+.28,"#bdcfd1"])
    }else{
      for(let i=0;i<7;i++)fins.push([.47,.044,.025,x,y+.24,z-.21+i*.07,"#476478"])
      fins.push([.63,.08,.58,x,y-.25,z,"#284459"])
    }
    tagged(addDetails(group,unit.id,fins),unit.id,"equipment",item.id)
    const rotor=new THREE.Mesh(new THREE.CylinderGeometry(.167,.167,.04,24),material("#304756"))
    const blade=new THREE.Mesh(new THREE.BoxGeometry(.28,.012,.047),material("#a9c7cc"))
    blade.position.y=.024
    rotor.add(tagged(blade,unit.id,"equipment",item.id))
    if(isMixer)rotor.position.y=.312
    else {rotor.position.z=.292;rotor.rotation.x=Math.PI/2}
    mesh.add(tagged(rotor,unit.id,"equipment",item.id))
    rotors.push({drive:mesh,rotor})
  });
}
function createSensors(group: THREE.Group, unit: UnitConfig) {
  const points = store.state?.units.find(item => item.unit_id === unit.id)?.sensors || [];
  const columns = Math.max(1, Math.ceil(Math.sqrt(points.length)));
  points.forEach((sensor, index) => {
    const beacon = tagged(
      new THREE.Mesh(
        new THREE.BoxGeometry(.175,.106,.066),
        new THREE.MeshStandardMaterial({
          color: 0x7de4d6,
          emissive: 0x28685f,
          emissiveIntensity: 1.2,
        }),
      ),
      unit.id,
      "sensor",
      sensor.id,
    ) as THREE.Mesh;
    beacon.position.set(
      unit.visual_layout.size[0] * ((index % columns + 0.5) / columns - 0.5) * 0.72,
      unit.visual_layout.size[1] + 0.82,
      Math.floor(index / columns)%2===0 ? -.5*unit.visual_layout.size[2]+.24 : .5*unit.visual_layout.size[2]-.1,
    );
    const screen = unit.id === "coarse_screen" || unit.id === "fine_screen"
    if(screen) beacon.position.z = Math.sign(beacon.position.z)*unit.visual_layout.size[2]/2+.08
    const {x,y,z}=beacon.position;
    const mount=addDetails(group,unit.id,[
      [.036,screen?y-1.01:.78,.036,x,screen?(y+.83)/2:y-.48,z-.08,"#526476"],
      [.26,.19,.13,x,y,z-.08,"#354754"],
      [.29,.021,.18,x,y+.1,z-.08,"#dfe7eb"]
    ]);
    tagged(mount,unit.id,"sensor",sensor.id);
    group.add(beacon);
    sensorMeshes.set(sensor.id, beacon);
  });
}
function buildUnit(unit: UnitConfig) {
  const group = new THREE.Group();
  group.position.set(
    unit.visual_layout.position[0],
    0,
    unit.visual_layout.position[2],
  );
  group.name = unit.id;
  scene.add(group);
  unitGroups.set(unit.id, group);
  let body: THREE.Mesh;
  switch (unit.visual_layout.structure) {
    case "channel":
      body = createChannel(group, unit);
      break;
    case "rectangular_tank":
      body = createTank(group, unit);
      break;
    case "circular_tank":
      body = createTank(group, unit, true);
      break;
    case "equipment_hall":
      body = createBuilding(group, unit, true);
      break;
    case "outlet":
      body = createOutlet(group, unit);
      break;
    default:
      body = createBuilding(group, unit);
  }
  if(unit.id==="odor_system")gasSkid(group,unit.visual_layout.size[1],!!props.night)
  unitBodies.set(unit.id, body);
  if (props.gateway) return;
  createEquipment(group, unit);
  createSensors(group, unit);
}
function curveFor(connection: ConnectionConfig) {
  const source = store.config!.units.find(
    (unit) => unit.id === connection.source_unit_id,
  )!;
  const target = store.config!.units.find(
    (unit) => unit.id === connection.target_unit_id,
  )!;
  const a = new THREE.Vector3(
    source.visual_layout.position[0],
    0.55,
    source.visual_layout.position[2],
  );
  const b = new THREE.Vector3(
    target.visual_layout.position[0],
    0.55,
    target.visual_layout.position[2],
  );
  const lift =
    connection.medium === "air"
      ? 3.2
      : connection.medium === "sludge"
        ? 0.2
        : 0.65;
  const mid = a.clone().lerp(b, 0.5);
  mid.y = lift;
  return new THREE.CatmullRomCurve3([a, mid, b]);
}
function buildConnection(connection: ConnectionConfig) {
  const colors = { water: 0x2d9ac0, sludge: 0x8c6845, air: 0x65d5ce };
  const tube = new THREE.Mesh(
    new THREE.TubeGeometry(
      curveFor(connection),
      32,
      connection.medium === "water" ? 0.11 : 0.08,
      8,
      false,
    ),
    new THREE.MeshStandardMaterial({
      color: colors[connection.medium],
      transparent: true,
      opacity: 0.78,
      emissive: colors[connection.medium],
      emissiveIntensity: 0.15,
    }),
  );
  tube.userData = { medium: connection.medium };
  scene.add(tube);
  pipeObjects.push(tube);
  for (let i = 1; i <= 3; i++) {
    const marker = new THREE.Mesh(
      new THREE.SphereGeometry(0.11, 10, 10),
      new THREE.MeshBasicMaterial({ color: colors[connection.medium] }),
    );
    marker.userData = {
      source: connection.source_unit_id,
      curve: curveFor(connection),
      offset: i / 3,
      medium: connection.medium,
    };
    scene.add(marker);
    pipeObjects.push(marker);
  }
}
function buildBubbles() {
  const positions: number[] = [];
  for (const unitId of ["aerobic_tank", "mbr_tank"]) {
    const unit = store.config!.units.find((item) => item.id === unitId)!;
    for (let i = 0; i < 70; i++) {
      const xRatio = ((i * 37) % 101) / 100 - 0.5,
        yRatio = ((i * 53) % 97) / 96,
        zRatio = ((i * 71) % 103) / 102 - 0.5;
      positions.push(
        unit.visual_layout.position[0] +
          xRatio * unit.visual_layout.size[0] * 0.75,
        0.2 + yRatio * 2.2,
        unit.visual_layout.position[2] +
          zRatio * unit.visual_layout.size[2] * 0.7,
      );
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute(
    "position",
    new THREE.Float32BufferAttribute(positions, 3),
  );
  bubblePoints = new THREE.Points(
    geometry,
    new THREE.PointsMaterial({
      color: 0xb9f7ff,
      size: 0.045,
      transparent: true,
      opacity: 0.75,
    }),
  );
  scene.add(bubblePoints);
}
function buildScene() {
  store.config!.units.forEach(buildUnit);
  if (!props.gateway) {
    store.config!.connections.forEach(buildConnection);
    buildBubbles();
  } else {
    waterSurfaces.forEach(w=>w.visible=false);
  }
  labels.value = store.config!.units.map((unit) => ({
    id: unit.id,
    name: unit.name,
    x: 0,
    y: 0,
    visible: true,
    risk: "normal",
  }));
}
function usableSample(sensors: SensorState[], metric: string, frame?: string | null) {
  const points = sensors.filter(s => s.metric === metric);
  return points.length === 1 && points[0].quality_code?.trim().toUpperCase() === "GOOD"
    && !!frame && !!points[0].sampled_at && Date.parse(points[0].sampled_at) === Date.parse(frame);
}
function updateVisualState() {
  if (props.gateway) {
    unitBodies.forEach((body,id)=>{
      const mat = body.material as THREE.MeshStandardMaterial;
      mat.emissive.setHex(props.gateway!.labels[id]?.issue ? 0xe17e24 : 0x00a9aa)
      mat.emissiveIntensity = id === selectedId.value ? .48 : 0;
    })
    return;
  }
  const state = store.state;
  if (!state) return;
  state.units.forEach((unit) => {
    for (const sensor of unit.sensors) {
      const marker = sensorMeshes.get(sensor.id);
      if (!marker) continue;
      const selected = store.selectedSensorId === sensor.id;
      const invalid = ["FAULT", "BAD", "INVALID"].includes(sensor.quality_code?.trim().toUpperCase() || "");
      const color = selected ? 0xffb333 : invalid ? 0xd9475d : sensor.value == null ? 0x748693 : 0x068e91;
      marker.scale.setScalar(selected ? 1.75 : 0.82);
      const material = marker.material as THREE.MeshStandardMaterial;
      material.color.setHex(color);
      material.emissive.setHex(color);
      material.emissiveIntensity = selected ? 0.85 : 0.28;
    }
    const body = unitBodies.get(unit.unit_id);
    const group = unitGroups.get(unit.unit_id);
    if (body) {
      const mat = body.material as THREE.MeshStandardMaterial;
      const risk = riskColors[props.layer==="ch4_concentration"?"unknown":unit.methane_risk];
      mat.emissive.setHex(risk);
      mat.emissiveIntensity =
        unit.unit_id === selectedId.value
          ? 0.34
          : props.layer==="ch4_concentration" || unit.methane_risk === "normal"
            ? 0.06
            : 0.22;
    }
    if (group) group.userData.hasAlarm = unit.alarms.length > 0 ||
      state.alarms.some(alarm => alarm.unit_id === unit.unit_id);
    const water = waterSurfaces.get(unit.unit_id);
    const cfg = store.config?.units.find((item) => item.id === unit.unit_id);
    if (water && cfg) {
      water.visible = unit.level_pct != null &&
        (state.data_mode === "DEMO" || usableSample(unit.sensors, "level", state.timestamp));
      if (water.visible) {
        const base =
          ["channel","outlet"].includes(cfg.visual_layout.structure) ? 0.3 : 0.15;
        const top = base === 0.3 ? 0.85 : cfg.visual_layout.size[1] - 0.04;
        water.visible = unit.level_pct! > 0;
        water.position.y = base + (top-base) * Math.min(1, Math.max(0, unit.level_pct! / 100));
      }
    }
  });
  const running = (item: {status: string; status_sampled_at?: string | null}) =>
    item.status === "on" && (state.data_mode === "DEMO" || (!!state.timestamp && !!item.status_sampled_at
      && Date.parse(item.status_sampled_at) === Date.parse(state.timestamp)));
  state.units
    .flatMap((unit) => unit.equipment)
    .forEach((item) => {
      const mesh = equipmentMeshes.get(item.id);
      if (mesh) {
        const mat = mesh.material as THREE.MeshStandardMaterial;
        mesh.userData.operating = running(item);
        mat.color.set(
          running(item)
            ? 0x56d0a8
            : item.status === "fault"
              ? 0xef5061
              : item.status === "maintenance"
                ? 0xe0b45a
                : 0x60717c,
        );
      }
    });
  const blower = state.units
    .flatMap((unit) => unit.equipment)
    .find((item) => item.id === "blower_main");
  if (bubblePoints) bubblePoints.visible = !!blower && running(blower);
  pipeObjects.forEach(item => {
    const source = state.units.find(unit => unit.unit_id === item.userData.source);
    const observedFlow = source?.outflow_m3_d;
    const observable = item.userData.medium === "water" && observedFlow != null && observedFlow > 0
      && !!source && usableSample(source.sensors, "flow", state.timestamp);
    item.visible = store.showPipelines && (!item.userData.curve || state.data_mode === "DEMO" || observable);
  });
}
function updateLabels() {
  if (!host.value || !store.config) return;
  const width = host.value.clientWidth,
    height = host.value.clientHeight;
  const byId = new Map(props.gateway ? [] : store.state?.units.map((unit) => [unit.unit_id, unit]));
  const projected = labels.value.map((label) => {
    const group = unitGroups.get(label.id);
    if (!group) return label;
    const v = group.position.clone();
    v.y = store.config!.units.find(unit => unit.id === label.id)!.visual_layout.size[1]
      + (!props.gateway && label.id === selectedId.value && store.selectedSensorId ? 1.65 : 1.08);
    v.project(camera);
    return {
      ...label,
      x: (v.x * 0.5 + 0.5) * width,
      y: (-0.5 * v.y + 0.5) * height,
      visible: !(props.gateway && gasDetail.value) && (props.gateway ? Boolean(props.gateway.labels[label.id]) : props.showcase ? props.pins && (["coarse_screen","aerobic_tank","mbr_tank","sludge_workshop"].includes(label.id) || label.id===selectedId.value) : store.showLabels) && Math.abs(v.x) < 1 && Math.abs(v.y) < 1 && Math.abs(v.z) <= 1,
      risk: props.gateway ? (props.gateway.labels[label.id]?.issue ? "attention" : "unknown") : props.layer==="ch4_concentration" ? "unknown" : byId.get(label.id)?.methane_risk || "unknown",
    };
  });
  const h = readings.value.size ? 23 : 14;
  const reserved = [{ x:154, y:height-28, half:154, h:28 }, { x:width-136, y:height-18, half:136, h:18 }];
  // Keep the selected unit nearest its projection, then clear nearby labels.
  for (const label of [...projected].sort((a,b) =>
      Number(b.id === selectedId.value) - Number(a.id === selectedId.value))) {
    if (!label.visible) continue;
    label.anchorX = label.x;
    label.anchorY = label.y + 10;
    const half = Math.max(15 + label.name.length * 6.5, (readings.value.get(label.id)?.length || 0) * 4 + 14);
    let placed = false;
    for (let ring=0; ring<=10 && !placed; ring++) {
      const steps = Math.max(1,ring*8);
      for (let i=0; i<steps; i++) {
        const angle = i / steps * Math.PI * 2;
        const x = Math.round(label.anchorX + Math.sin(angle)*ring*18);
        const y = Math.round(label.anchorY - 10 - h - Math.cos(angle)*ring*16);
        if (x < half || x+half > width || y < h || y+h > height) continue;
        if (reserved.some(box => Math.abs(box.x-x)<box.half+half && Math.abs(box.y-y)<box.h+h)) continue;
        reserved.push({x,y,half,h});
        label.x = x;
        label.y = y+h;
        placed = true;
        break;
      }
    }
  }
  labels.value = projected;
}
let closeUp = false
function resize() {
  if (!host.value) return;
  const width = Math.max(host.value.clientWidth, 1),
    height = Math.max(host.value.clientHeight, 1);
  camera.aspect = width / height;
  if (props.showcase) camera.zoom = closeUp ? 1 : Math.min(1, camera.aspect * .91);
  camera.updateProjectionMatrix();
  renderer.setSize(width, height, false);
}
let pointerStart: {x:number;y:number} | null = null;
function beginPick(event: PointerEvent) {
  pointerStart = event.button === 0 ? {x:event.clientX, y:event.clientY} : null;
}
function pick(event: PointerEvent) {
  if (!canvas.value || !pointerStart || Math.hypot(event.clientX-pointerStart.x, event.clientY-pointerStart.y) > 5) return;
  pointerStart = null;
  const rect = canvas.value.getBoundingClientRect();
  const pointer = new THREE.Vector2(
    ((event.clientX - rect.left) / rect.width) * 2 - 1,
    -((event.clientY - rect.top) / rect.height) * 2 + 1,
  );
  const raycaster = new THREE.Raycaster();
  raycaster.setFromCamera(pointer, camera);
  const hit = raycaster
    .intersectObjects([...unitGroups.values()], true)
    .find((item) => item.object.userData.unitId);
  if (!hit) return;
  const data = hit.object.userData;
  if(gasDetail.value && hit.object.name==="gas-skid"){
    const local=hit.object.worldToLocal(hit.point.clone())
    if(Math.abs(local.x)<.18 && local.y>.72 && local.z>.92)inspectGas(true)
    else inspectGas()
    return
  }
  if (props.gateway) return chooseUnit(data.unitId);
  if(props.showcase)emit("locate",data.unitId);
  if (data.objectType === "equipment")
    store.selectEquipment(data.unitId, data.objectId);
  else if (data.objectType === "sensor")
    store.selectSensor(data.unitId, data.objectId);
  else void store.selectUnit(data.unitId);
}
const gasDetail=ref(false)
const atProbe=ref(false)
watch(selectedId,()=>{gasDetail.value=false;atProbe.value=false},{flush:"sync"})
function inspectGas(probe=false){
  const cfg=selectedLayout()
  if(!cfg || selectedId.value!=="odor_system" || !controls)return
  if(!props.gateway)store.autoCruise=false
  const [x,,z]=cfg.position, h=cfg.size[1]
  controls.target.set(x,h+1.36,z+(probe?1.1:.32))
  const eye=probe?new THREE.Vector3(.56,.37,1.65):new THREE.Vector3(-2.28,2.15,5.15)
  camera.position.copy(controls.target).addScaledVector(eye,Math.max(1,(probe ? .85 : 1.19)/camera.aspect))
  controls.update()
  atProbe.value=probe
  gasDetail.value=true
  updateLabels()
}
const driveView=ref(false)
function inspectScreen(drive=false){
  const cfg=selectedLayout()
  if(!cfg || !["coarse_screen","fine_screen"].includes(selectedId.value) || !controls)return
  const [x,,z]=cfg.position
  driveView.value=drive
  controls.target.set(x+(drive ? 0.31:.1),drive?2.01:1.26,z+(drive?1.66:0))
  const eye=drive?new THREE.Vector3(-1.37,.68,.98):new THREE.Vector3(-3.65,2.25,3.13)
  camera.position.copy(controls.target).addScaledVector(eye,Math.max(1,(drive ? 0.79:.93)/camera.aspect))
  controls.update()
}
function inspect() {
  if(props.showcase){closeUp=true;resize()}
  const cfg=selectedLayout();
  if(!cfg) return;
  if (!props.gateway) store.autoCruise=false;
  if(selectedId.value==="odor_system")return inspectGas()
  if(["coarse_screen","fine_screen"].includes(selectedId.value))return inspectScreen()
  const [x,,z]=cfg.position, [w,h,d]=cfg.size;
  controls.target.set(x,h*.86,z);
  const tank=cfg.structure.includes("tank");
  camera.position.set(x+w*.34,h+(tank?1.38:1.12),z+d*.5+(tank ? .94 : 3.8));
  controls.update();
}
function inspectHeader(){
  const cfg=selectedLayout()
  if(!cfg || !["aerobic_tank","mbr_tank"].includes(selectedId.value))return
  store.autoCruise=false
  const [x,,z]=cfg.position, [w,h]=cfg.size
  controls.target.set(x+w*.38-.45,h+.31,z)
  camera.position.copy(controls.target).add(new THREE.Vector3(-1.55,1.08,1.95))
  controls.update()
}
function resetView() {
  gasDetail.value=false
  atProbe.value=false
  if (!props.gateway) store.autoCruise=false;
  camera.position.set(12, 27, 34);
  if(props.showcase){camera.position.set(17,21,33);closeUp=false;resize()}
  controls.target.set(0, 0, -2);
  controls.update();
}
function topView() {
  if (!props.gateway) store.autoCruise=false;
  camera.position.set(0, 42, 0.1);
  controls.target.set(0, 0, 0);
  controls.update();
}
function birdView() {
  if (!props.gateway) store.autoCruise=false;
  camera.position.set(26, 24, 30);
  controls.target.set(0, 0, -2);
  controls.update();
}
function focusUnit() {
  gasDetail.value=false
  atProbe.value=false
  const group = unitGroups.get(selectedId.value);
  const layout = selectedLayout();
  if (!group || !layout || !controls) return;
  if (!props.gateway) store.autoCruise = false;
  const center = group.position.clone();
  center.y = layout.size[1] / 2;
  const distance = Math.max(13, Math.max(...layout.size) * 2.15);
  controls.target.copy(center);
  camera.position.copy(center).addScaledVector(new THREE.Vector3(0.48,0.82,0.92).normalize(), distance);
  controls.update();
  updateLabels();
}
watch(() => store.focusRequest, count => { if (!props.gateway && count) focusUnit(); });
defineExpose({ driveView, inspectScreen, atProbe, inspectGas, inspectHeader, inspect, resetView, topView, birdView, focusUnit });

let glow:THREE.CanvasTexture|undefined
function lightCampus(){
  const sheet=document.createElement('canvas')
  sheet.width=sheet.height=128
  const ctx=sheet.getContext('2d')!
  const gradient=ctx.createRadialGradient(64,64,0,64,64,64)
  for(const [radius,alpha] of [[0,1],[.09,.79],[.25,.36],[.58,.11],[1,0]])
    gradient.addColorStop(radius,'rgba(255,255,255,'+alpha+')')
  ctx.fillStyle=gradient
  ctx.fillRect(0,0,128,128)
  glow=new THREE.CanvasTexture(sheet)
  const common={map:glow,transparent:true,depthWrite:false,blending:THREE.AdditiveBlending}
  const lamps=new THREE.SpriteMaterial({...common,color:0xffe7b8})
  const pools=new THREE.MeshBasicMaterial({...common,color:0xffbf79,opacity:.72})
  const ground=new THREE.PlaneGeometry(9,5)
  for(const sign of [-1,1])for(let x=-24;x<=24;x+=8){
    const z=-3+sign*15.26
    const lamp=new THREE.Sprite(lamps)
    lamp.position.set(x,2.94,z)
    lamp.scale.set(2.4,2.4,1)
    scene.add(lamp)
    const pool=new THREE.Mesh(ground,pools)
    pool.position.set(x,-.06,z-sign*.7)
    pool.rotation.x=-Math.PI/2
    scene.add(pool)
  }
  const wash=new THREE.MeshBasicMaterial({...common,color:0x5bdace,opacity:.32})
  for(const unit of store.config!.units){
    const [x,,z]=unit.visual_layout.position
    const [w,,d]=unit.visual_layout.size
    const pool=new THREE.Mesh(new THREE.PlaneGeometry(w*2,d*1.6),wash)
    pool.rotation.x=-Math.PI/2
    pool.position.set(x,.016,z+d*.4)
    scene.add(pool)
  }
}
function initializeScene() {
  if (!host.value || !canvas.value || !store.config) { sceneError.value = "水厂配置尚未就绪，请返回后重试。"; return; }
  scene = new THREE.Scene();
  scene.background = new THREE.Color(0xc8e5f9);
  scene.fog = new THREE.FogExp2(0xc8e5f9, 0.010);
  camera = new THREE.PerspectiveCamera(42, 1, 0.1, 160);
  renderer = new THREE.WebGLRenderer({
    canvas: canvas.value,
    antialias: true,
    powerPreference: "high-performance",
  });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.minDistance = 1.5;
  controls.maxDistance = 70;
  controls.maxPolarAngle = Math.PI * 0.48;
  resetView();
  if(props.night){
    lightCampus()
    scene.background=new THREE.Color(0x10182c)
    scene.fog=new THREE.FogExp2(0x10182c,.013)
    scene.add(new THREE.HemisphereLight(0x91b2f5,0x414675,.69))
    const rim=new THREE.DirectionalLight(0x9ebfff,1.15)
    rim.position.set(4,8,-24)
    scene.add(rim)
  }else scene.add(new THREE.HemisphereLight(0xe3f3ff, 0x465763, 1.95));
  const sun = new THREE.DirectionalLight(0xfff2da, 2.65);
  sun.position.set(-15, 24, 12);
  if(props.night){sun.position.set(-24,14,8);sun.intensity=.78;sun.color.setHex(0xffcf9a)}
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  Object.assign(sun.shadow.camera, { left:-26, right:26, top:24, bottom:-24, far:75 });
  sun.shadow.camera.updateProjectionMatrix();
  sun.shadow.normalBias = 0.025;
  scene.add(sun);
  campus(scene);
  buildScene();
  updateVisualState();
  resizeObserver = new ResizeObserver(resize);
  resizeObserver.observe(host.value);
  resize();
  canvas.value.addEventListener("pointerdown", beginPick);
  canvas.value.addEventListener("pointerup", pick);
  let lastFrame = performance.now();
  const animate = () => {
    frame = requestAnimationFrame(animate);
    const frameTime = performance.now();
    const dt = Math.min(0.1, (frameTime - lastFrame) / 1000);
    lastFrame = frameTime;
    if(props.suspended)return;
    if (!props.gateway && store.animationEnabled) {
      waterTime+=dt;
      normalMap.offset.set(waterTime*.031,waterTime*.019);
      rotors.forEach(({drive,rotor})=>{ if(drive.userData.operating) rotor.rotateY(dt*2) })
      pipeObjects.forEach((item) => {
        if (item.visible && item.userData.curve) {
          item.userData.offset =
            (item.userData.offset + dt * 0.08 * (store.waterFlowSpeed / 10000) * (store.state?.speed || 1)) % 1;
          item.position.copy(
            item.userData.curve.getPoint(item.userData.offset),
          );
        }
      });
      if (bubblePoints) {
        const position = bubblePoints.geometry.attributes
          .position as THREE.BufferAttribute;
        for (let i = 0; i < position.count; i++) {
          let y = position.getY(i) + dt * 0.45;
          const surface=waterSurfaces.get(i<70?"aerobic_tank":"mbr_tank");
          if(!surface?.visible)y=-1;
          else if(y<0 || y>surface.position.y+.02)y=Math.min(.2,surface.position.y);
          position.setY(i, y);
        }
        position.needsUpdate = true;
      }
    }
    if (!props.gateway && store.autoCruise) {
      cruiseAngle += dt * 0.08;
      camera.position.x = Math.cos(cruiseAngle) * 35;
      camera.position.z = Math.sin(cruiseAngle) * 35;
      camera.lookAt(controls.target);
    }
    controls.update();
    const now = performance.now();
    if (now - lastLabelUpdate > 80) {
      updateLabels();
      lastLabelUpdate = now;
    }
    unitGroups.forEach((group) => {
      if (group.userData.hasAlarm) {
        const s = 1 + Math.sin(now * 0.008) * 0.018;
        group.scale.setScalar(s);
      } else group.scale.setScalar(1);
    });
    const id=selectedId.value
    const surface=waterSurfaces.get(id)
    const near=!props.gateway && surface?.visible && selectedLayout()?.structure==="rectangular_tank" &&
      camera.position.distanceTo(unitGroups.get(id)!.position)<9
    if(near && !reflection) reflection=inspectionWater(normalMap)
    reflection?.update(surface,!!near,!!bubblePoints?.visible && ["aerobic_tank","mbr_tank"].includes(id),waterTime)
    renderer.render(scene, camera);
  };
  animate();
  sceneReady.value = true;
  if (!props.gateway && store.focusRequest) focusUnit();
}
function retryScene() {
  cancelAnimationFrame(frame);
  renderer?.dispose();
  sceneError.value = "";
  sceneReady.value = false;
  try { initializeScene(); }
  catch { sceneError.value = "三维渲染初始化失败。请启用浏览器硬件加速，或使用页面右侧工艺区列表查看和编辑参数。"; }
}
onMounted(retryScene);
watch(() => props.gateway || store.state, updateVisualState);
watch(() => [selectedId.value, store.selectedSensorId, store.showPipelines], updateVisualState);
watch(() => store.showLabels, updateLabels);
watch(() => props.layer,()=>{updateVisualState();updateLabels()});
onUnmounted(() => {
  cancelAnimationFrame(frame);
  resizeObserver?.disconnect();
  canvas.value?.removeEventListener("pointerdown", beginPick);
  canvas.value?.removeEventListener("pointerup", pick);
  reflection?.dispose();
  glow?.dispose()
  normalMap.dispose();
  controls?.dispose();
  scene?.traverse((object) => {
    const mesh = object as THREE.Mesh;
    if (mesh instanceof THREE.InstancedMesh) mesh.dispose();
    if (mesh.geometry) mesh.geometry.dispose();
    const mats = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
    mats.filter(Boolean).forEach((item) => (item as THREE.Material).dispose());
  });
  renderer?.dispose();
});
</script>

<template>
  <div ref="host" class="vp-scene-host" data-testid="virtual-plant-scene">
    <canvas ref="canvas" aria-label="虚拟水厂三维场景" :class="{ ready: sceneReady }" />
    <div v-if="!sceneReady" class="vp-scene-placeholder"><strong>{{ sceneError ? '三维场景未能启动' : '正在构建水厂三维场景…' }}</strong><p>{{ sceneError || '正在初始化设备、水面、工艺管线与灯光。' }}</p><button v-if="sceneError" @click="retryScene">重试三维渲染</button><div v-if="sceneError" class="vp-fallback-units"><button v-for="unit in store.config?.units || []" :key="unit.id" @click="chooseUnit(unit.id)">{{ unit.name }}</button></div></div>
    <div class="vp-scene-vignette" />
    <button v-if="gateway && gasDetail" class="gas-back" @click="focusUnit">‹ 返回单元 · {{atProbe?'采样口示意':'设备示意'}}</button>
    <svg class="vp-leaders" width="100%" height="100%" aria-hidden="true">
      <line v-for="label in labels.filter(l => l.visible)" :key="label.id"
        :x1="label.x" :y1="label.y-8" :x2="label.anchorX" :y2="label.anchorY"
        :stroke="label.id === selectedId ? '#0a645b' : '#486e79'" />
    </svg>
    <button
      v-for="label in labels"
      v-show="label.visible"
      :key="label.id"
      class="vp-unit-label"
      :class="[
        `risk-${label.risk}`,
        { selected: selectedId === label.id },
      ]"
      :style="{ left: `${label.x}px`, top: `${label.y}px` }"
      @click.stop="chooseUnit(label.id)"
    >
      {{ label.name }}
      <strong v-if="readings.size" class="vp-reading">{{ readings.get(label.id) }}</strong>
    </button>
    <div v-if="!gateway && layer !== 'ch4_concentration'" class="vp-scene-legend"><span>水中甲烷 · 示范分级</span>
      <span><i class="normal" />正常</span
      ><span><i class="attention" />关注</span
      ><span><i class="high" />较高</span
      ><span><i class="critical" />严重</span>
    </div>
  </div>
</template>

<style scoped>
.gas-back{position:absolute;z-index:5;top:12px;left:12px;border-radius:22px;background:#12353bea;color:white;padding:9px 14px;font-size:13px;border:1px solid #ffffff4d;cursor:pointer}
</style>
