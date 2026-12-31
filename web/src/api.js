import axios from 'axios'
import { ElMessage } from 'element-plus'

const http = axios.create({ baseURL: '/api/v1', timeout: 15000 })

http.interceptors.request.use((cfg) => {
  const token = localStorage.getItem('tcm_token')
  if (token) cfg.headers.Authorization = `Bearer ${token}`
  return cfg
})

http.interceptors.response.use(
  (resp) => {
    const body = resp.data
    if (body && body.code !== 0) {
      ElMessage.error(body.message || '请求失败')
      return Promise.reject(new Error(body.message))
    }
    return body.data
  },
  (err) => {
    const body = err.response?.data
    const msg = body?.message || err.message || '网络异常'
    if (err.response?.status === 401) {
      localStorage.removeItem('tcm_token')
      localStorage.removeItem('tcm_doctor')
      window.dispatchEvent(new CustomEvent('tcm-unauthorized'))
    }
    ElMessage.error(msg)
    return Promise.reject(err)
  }
)

export const api = {
  login: (name, password) => http.post('/doctor/login', { name, password }),
  preconsults: (status) => http.get('/doctor/preconsults', { params: status ? { status } : {} }),
  preconsultDetail: (id) => http.get(`/doctor/preconsult/${id}`),
  adopt: (id, items) => http.post(`/doctor/preconsult/${id}/adopt`, { items }),
  saveEmr: (payload) => http.post('/doctor/emr', payload),
  getEmr: (id) => http.get(`/doctor/emr/${id}`),
  herbs: () => http.get('/doctor/herbs'),
  orders: (params) => http.get('/doctor/orders', { params: params || {} }),
  byCode: (code) => http.get(`/preconsult/${code}`)
}
