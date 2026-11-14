export function client(api: any, pluginId: string) {
  if (!pluginId || !api?.get || !api?.post) throw new Error('宿主未提供插件 API 能力')
  return async (method: string, path: string, body?: unknown, key?: string) => {
    const url = `plugin/${encodeURIComponent(pluginId)}/v1/${path}`
    const send = method === 'get' ? api.get : method === 'delete' ? api.delete :
      method === 'put' ? (api.put || api.post) : method === 'patch' ? (api.patch || api.post) : api.post
    if (!send) throw new Error(`宿主未提供 ${method.toUpperCase()} 能力`)
    const result = method === 'get' || method === 'delete' ? await send(url) :
      await send(url, body, key ? {headers:{'Idempotency-Key':key}} : undefined)
    // The injected host client may unwrap the standard envelope to its data field.
    const data = result?.data?.api_version === 1 ? result.data : result
    if (result?.success === false || !data || data.api_version !== 1 || !('result' in data))
      throw new Error(result?.message || data?.code || '响应格式不符合插件合同')
    return data.result
  }
}
