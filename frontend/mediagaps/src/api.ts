export class PluginApiError extends Error {
  code: string
  status?: number
  constructor(message: string, code = 'REQUEST_FAILED', status?: number) {
    super(message); this.code = code; this.status = status
  }
}

export function client(api: any, pluginId: string) {
  if (!pluginId || !api?.get || !api?.post) throw new Error('宿主未提供插件 API 能力')
  return async (method: string, path: string, body?: unknown, key?: string, timeoutMs = 15000) => {
    const url = `plugin/${encodeURIComponent(pluginId)}/v1/${path}`
    const send = method === 'get' ? api.get : method === 'delete' ? api.delete :
      method === 'put' ? (api.put || api.post) : method === 'patch' ? (api.patch || api.post) : api.post
    if (!send) throw new Error(`宿主未提供 ${method.toUpperCase()} 能力`)
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout> | undefined
    const options = { timeout: timeoutMs, signal: controller.signal,
      ...(key ? { headers: { 'Idempotency-Key': key } } : {}) }
    let result: any
    try {
      result = await Promise.race([
        method === 'get' || method === 'delete' ? send.call(api, url, options) : send.call(api, url, body, options),
        new Promise((_, reject) => { timer = setTimeout(() => {
          reject(new PluginApiError(method === 'get' ? '读取超时，请重试；已有目录仍可浏览' : '请求超时，执行结果待核对，请勿重复提交', 'REQUEST_TIMEOUT'))
          controller.abort()
        }, timeoutMs) }),
      ])
    } catch (error: any) {
      if (error instanceof PluginApiError) throw error
      throw new PluginApiError(error?.response?.data?.message || error?.message || '请求失败',
        error?.code || 'REQUEST_FAILED', error?.response?.status)
    } finally { if (timer) clearTimeout(timer) }
    // The injected host client may unwrap the standard envelope to its data field.
    const data = result?.data?.api_version === 1 ? result.data : result
    if (result?.success === false || !data || data.api_version !== 1 || !('result' in data)
        || (typeof data.code === 'string' && !['OK', 'ACCEPTED'].includes(data.code)))
      throw new PluginApiError(result?.message || data?.code || '响应格式不符合插件合同', data?.code || 'INVALID_RESPONSE')
    return data.result
  }
}
