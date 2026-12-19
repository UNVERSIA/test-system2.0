import {ref} from "vue"
import axios from 'axios'

const defaultBaseURL = import.meta.env.DEV || globalThis.location?.protocol==='https:' ? '/api' : 'http://localhost:8000/api'
export const api = axios.create({ baseURL: import.meta.env.VITE_API_BASE_URL || defaultBaseURL })
export const postRecords = (path: string, records: Record<string, unknown>[]) => api.post(path, { records })

type Identity={site:string;name:string;role:'admin'|'operator'|'viewer'}
export const identity=ref<Identity>()
let bearer=''
export async function signIn(name:string,password:string){
  const {data}=await api.post<Identity & {token:string}>('/access/login',{name,password})
  bearer=data.token
  identity.value={name:data.name,site:data.site,role:data.role}
}
function clearSession(){
  bearer=''
  identity.value=undefined
  window.location.reload()
}
export async function signOut(){
  try{await api.post('/access/logout')}finally{clearSession()}
}
api.interceptors.request.use(request=>{
  if(bearer)request.headers.Authorization='Bearer '+bearer
  return request
})
api.interceptors.response.use(r=>r,error=>{
  if(bearer && error.response?.status===401)clearSession()
  return Promise.reject(error)
})
