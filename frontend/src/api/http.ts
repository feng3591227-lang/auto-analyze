import axios from 'axios'

const http = axios.create({ baseURL: '/api', timeout: 60000 })

http.interceptors.request.use((config) => {
  const token = localStorage.getItem('token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

http.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status
    if (status === 401 && !window.location.pathname.startsWith('/login')) {
      localStorage.removeItem('token')
      localStorage.removeItem('user')
      window.location.href = '/login'
    }
    return Promise.reject(error)
  },
)

/** 浏览器 <img>/<a> 无法带 Authorization 头,文件 URL 用 query 传 token。 */
export function fileUrl(relativePath: string): string {
  const token = localStorage.getItem('token') || ''
  return `/api/files/${relativePath}?token=${encodeURIComponent(token)}`
}

export function errorMessage(error: unknown, fallback = '请求失败'): string {
  const detail = (error as any)?.response?.data?.detail
  return typeof detail === 'string' && detail ? detail : fallback
}

export default http
