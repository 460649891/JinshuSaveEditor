let resolveReady
const ready = new Promise((resolve) => {
  resolveReady = resolve
})

function markReady() {
  resolveReady()
}

if (window.pywebview && window.pywebview.api) {
  markReady()
} else {
  window.addEventListener('pywebviewready', markReady, { once: true })
}

export function apiReady() {
  return ready
}

export async function call(name, ...args) {
  await ready
  const fn = window.pywebview && window.pywebview.api && window.pywebview.api[name]
  if (!fn) throw new Error('桌面接口不可用，请通过启动器运行。')
  return fn(...args)
}
