import axios from 'axios'

const defaultBaseURL = import.meta.env.DEV ? '/api' : 'http://localhost:8000/api'
export const api = axios.create({ baseURL: import.meta.env.VITE_API_BASE_URL || defaultBaseURL })
export const postRecords = (path: string, records: Record<string, unknown>[]) => api.post(path, { records })
