import { ref, type Ref } from 'vue'
import { isVirtualOrigin } from './catalog-cache.ts'

export function isNativeAppHost(sdk: any) {
  const location = globalThis.window?.location
  if (location && isVirtualOrigin(location)) return true
  if (sdk?.native || globalThis.document?.documentElement.dataset.mpShellPlatform) return true
  try { return Boolean(sdk?.supports?.('native')) } catch { return false }
}

export function hostSnapshot(sdk: any) {
  try { return sdk?.environment?.getSnapshot?.() } catch { return null }
}

export function resolveHostTheme(snapshot: any, root: HTMLElement | null): 'light' | 'dark' {
  const theme = snapshot?.theme
  if (typeof theme?.dark === 'boolean') return theme.dark ? 'dark' : 'light'
  if (theme === 'dark' || theme === 'light') return theme
  const shell = document.documentElement.dataset.mpShellTheme
  if (shell === 'dark' || shell === 'light') return shell
  const ancestor = root?.closest('.v-theme--dark, .v-theme--light')
  if (ancestor) return ancestor.classList.contains('v-theme--dark') ? 'dark' : 'light'
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

export function hostEnvironment(sdk: any, root: Ref<HTMLElement | null>) {
  const isAppHost = isNativeAppHost(sdk)
  const platform = globalThis.document?.documentElement.dataset.mpShellPlatform || sdk?.native?.platform
  const theme = ref<'light' | 'dark'>('light')
  const narrow = ref(false)
  function observe() {
    const screen = window.matchMedia?.('(max-width: 760px)')
    const scheme = window.matchMedia?.('(prefers-color-scheme: dark)')
    const resize = () => { narrow.value = screen?.matches ?? window.innerWidth <= 760 }
    let snapshot = hostSnapshot(sdk)
    const update = () => { theme.value = resolveHostTheme(snapshot, root.value) }
    resize()
    update()
    screen?.addEventListener?.('change', resize)
    scheme?.addEventListener?.('change', update)
    const observer = new MutationObserver(update)
    for (let el = root.value?.parentElement; el; el = el.parentElement) {
      observer.observe(el, { attributes: true, attributeFilter: ['class', 'data-mp-shell-theme'] })
    }
    let unsubscribe: (() => void) | undefined
    try {
      unsubscribe = sdk?.environment?.subscribe?.((value: any) => { snapshot = value; update() })
    } catch { /* Older hosts expose only DOM theme tokens. */ }
    return () => {
      observer.disconnect()
      screen?.removeEventListener?.('change', resize)
      scheme?.removeEventListener?.('change', update)
      if (typeof unsubscribe === 'function') unsubscribe()
    }
  }
  return { isAppHost, platform, theme, narrow, observe }
}

export async function closeHost(sdk: any, fallback: () => void) {
  for (const target of [sdk?.navigation, sdk?.shell]) {
    if (!target?.close) continue
    try {
      const result = await target.close()
      if (result !== false && result?.success !== false) return
    } catch { /* Try the legacy close handler. */ }
  }
  fallback()
}

export async function confirmAction(
  sdk: any,
  injected: any,
  content: string,
  meta?: { title?: string; confirmText?: string; cancelText?: string; type?: 'warn' | 'info' },
) {
  const options = {
    title: meta?.title || '清理旧报告代',
    content,
    type: meta?.type || 'warn',
    confirmText: meta?.confirmText || '清理',
    cancelText: meta?.cancelText || '取消',
  }
  if (sdk?.ui?.confirm) return (await sdk.ui.confirm(options)) === true
  if (injected) return (await injected(options)) === true
  if (isNativeAppHost(sdk)) throw new Error('宿主不支持确认框，操作已取消')
  return window.confirm(content)
}

export async function triggerHaptic(sdk: any) {
  try { await sdk?.native?.device?.haptic?.('light') } catch { /* Optional device feedback. */ }
}

function encodeFile(content: string) {
  const bytes = new TextEncoder().encode(content)
  if (bytes.length >= 15 * 1024 * 1024) throw new Error('文件过大，请缩小导出范围或使用网页版（手机限 15 MiB 以内）')
  // Multiples of three avoid padding in the middle of the Base64 stream.
  const chunks = []
  for (let i = 0; i < bytes.length; i += 24576) {
    chunks.push(btoa(String.fromCharCode(...bytes.subarray(i, i + 24576))))
  }
  return chunks.join('')
}

export async function exportTextFile(sdk: any, title: string, fileName: string, mimeType: string, content: string) {
  if (!isNativeAppHost(sdk)) {
    const a = document.createElement('a')
    a.href = URL.createObjectURL(new Blob([content], { type: mimeType + ';charset=utf-8' }))
    a.download = fileName
    try { a.click() } finally { setTimeout(() => URL.revokeObjectURL(a.href), 1000) }
    return '已导出' + title
  }
  const device = sdk?.native?.device
  const base64 = encodeFile(content)
  if (device?.share) {
    try {
      const result = await device.share({ title, fileName, mimeType, base64 })
      if (result?.outcome === 'opened') return '已打开系统分享面板'
      if (result?.outcome === 'completed') return '已完成分享'
      if (result?.outcome === 'copied') return '已复制到系统剪贴板'
      if (result?.outcome === 'cancelled') return '已取消分享'
      if (result === false || result?.success === false || result?.shared === false || result?.cancelled || result?.code === 'UNSUPPORTED') {
        throw result || new Error('分享未完成')
      }
      return '已打开系统分享面板'
    } catch (error: any) {
      if (error?.cancelled || error?.code === 'CANCELLED') return '已取消分享'
      if (error !== 'UNSUPPORTED' && error?.code !== 'UNSUPPORTED' && error?.message !== 'UNSUPPORTED') throw new Error(error?.message || '分享未完成')
    }
  }
  if (!device?.copyText) throw new Error('当前设备不支持文件分享或复制，请使用网页版导出')
  const result = await device.copyText(content)
  if (result === false || result?.success === false || result?.copied === false) throw new Error('复制失败，请使用网页版导出')
  return '已复制到系统剪贴板'
}
