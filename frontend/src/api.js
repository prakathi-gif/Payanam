import { useCallback, useEffect, useState } from 'react'

export async function api(path, body) {
  let reply
  try {
    reply = await fetch(`/api${path}`, body === undefined ? undefined : {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    })
  } catch {
    throw new Error('We could not reach the Payanam server. Check that it is running, then try again.')
  }
  const data = await reply.json().catch(() => null)
  if (!reply.ok) {
    throw new Error(typeof data?.detail === 'string' ? data.detail : 'That did not work. Please check what you entered and try again.')
  }
  return data
}

export function useLoad(path) {
  const [state, setState] = useState({ data: null, error: null })
  const load = useCallback(() => api(path)
    .then((data) => setState({ data, error: null }))
    .catch((e) => setState((s) => ({ ...s, error: e.message }))), [path])
  useEffect(() => { setState({ data: null, error: null }); load() }, [load])
  return { ...state, reload: load }
}

// Follows a run: quickly while agents work, slowly while it waits for an
// answer, because the answer may also come from Telegram.
export function useRun(id) {
  const { data, error, reload } = useLoad(`/runs/${id}`)
  useEffect(() => { remember(id, data?.state.before?.request ?? data?.state.brief?.text ?? data?.state.text) }, [id, data])
  useEffect(() => {
    if (!data || (!data.busy && !data.waiting_for)) return undefined
    const timer = setTimeout(reload, data.busy ? 500 : 5000)
    return () => clearTimeout(timer)
  }, [data, reload])
  return { run: data, error, reload }
}

// The browser remembers what was asked, because the free website forgets its trips when it restarts.
const asked = () => { try { return JSON.parse(localStorage.getItem('asked')) ?? {} } catch { return {} } }
export const askedFor = (id) => asked()[id]
export function remember(id, text) {
  if (!text || askedFor(id) === text) return
  const { [id]: _, ...rest } = asked()
  localStorage.setItem('asked', JSON.stringify(Object.fromEntries([...Object.entries(rest).slice(-29), [id, text]])))
}

export const go = (to) => { window.location.hash = to }
export const rupees = (n) => `₹${Math.round(n).toLocaleString('en-IN')}`
export const signed = (n) => (Math.round(n) === 0 ? 'no change' : `${n > 0 ? '+' : '−'}${rupees(Math.abs(n))}`)
export const clock = (iso) => iso.slice(11, 16)
export const dayName = (iso) => new Date(iso).toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long' })
export const shortDay = (iso) => new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
