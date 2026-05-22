import axios from 'axios'

const baseURL =
  import.meta.env.VITE_API_BASE ||
  (import.meta.env.DEV ? '' : 'http://127.0.0.1:8765')

const api = axios.create({
  baseURL: baseURL ? `${baseURL}/api` : '/api',
  timeout: 300000,
})

export default api
