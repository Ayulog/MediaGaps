/** Coalesce ordinary reads, but guarantee a read started after a completed mutation. */
export function createRefreshCoordinator(read: (silent: boolean) => Promise<void>, isDisposed: () => boolean) {
  let active: Promise<void> | null = null
  let queuedAgainst: Promise<void> | null = null
  let queuedResult: Promise<void> | null = null

  function refresh(silent = false, afterCurrent = false): Promise<void> {
    if (isDisposed()) return Promise.resolve()
    if (active) {
      if (!afterCurrent) return active
      if (queuedAgainst === active && queuedResult) return queuedResult
      const previous = active
      const queued = previous.catch(() => {}).then(() => refresh(silent))
      queuedAgainst = previous
      queuedResult = queued
      const cleanup = () => {
        if (queuedResult === queued) { queuedAgainst = null; queuedResult = null }
      }
      void queued.then(cleanup, cleanup)
      return queued
    }
    let tracked: Promise<void>
    tracked = Promise.resolve().then(() => isDisposed() ? undefined : read(silent)).finally(() => {
      if (active === tracked) active = null
    })
    active = tracked
    return tracked
  }
  return { refresh }
}
