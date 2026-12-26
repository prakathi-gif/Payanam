import { Container } from '@mantine/core'
import { useEffect, useState } from 'react'
import { api } from './api.js'

const NONE = { covers: {}, places: {} }
const kept = new Map()

// Photos are decoration: if they cannot be loaded, the page works without them.
export function usePhotos(cities) {
  const key = [...new Set(cities)].sort().slice(0, 12).map((c) => `city=${encodeURIComponent(c)}`).join('&')
  const [photos, setPhotos] = useState(kept.get(key) ?? NONE)
  useEffect(() => {
    if (!key) return undefined
    let here = true
    if (!kept.has(key)) kept.set(key, api(`/photos?${key}`).catch(() => { kept.delete(key); return NONE }))
    Promise.resolve(kept.get(key)).then((p) => here && setPhotos(p))
    return () => { here = false }
  }, [key])
  return photos instanceof Promise ? NONE : photos
}

const keptFacts = new Map()

// What places are famous for. Also a nice extra: without it the plan looks the same as before.
export function useFamous(cities) {
  const key = [...new Set(cities)].sort().slice(0, 12).map((c) => `city=${encodeURIComponent(c)}`).join('&')
  const [facts, setFacts] = useState({})
  useEffect(() => {
    if (!key) return undefined
    let here = true
    if (!keptFacts.has(key)) keptFacts.set(key, api(`/famous?${key}`).catch(() => { keptFacts.delete(key); return {} }))
    keptFacts.get(key).then((f) => here && setFacts(f))
    return () => { here = false }
  }, [key])
  return facts
}

export const citiesOf = (items) => [...new Set(items.filter((i) => i.type === 'activity').map((i) => i.city))]

const sized = (url, width) => url.replace('/960px-', `/${width}px-`)

export function Photo({ photo, width = 330, className = '' }) {
  const [broken, setBroken] = useState(null)
  if (!photo || broken === photo.url) return null
  return <img className={className} src={sized(photo.url, width)} alt="" loading="lazy" onError={() => setBroken(photo.url)} />
}

export function Credit({ photo }) {
  return <a href={photo.page} target="_blank" rel="noreferrer">{photo.by}, {photo.license}</a>
}

const still = () => matchMedia('(prefers-reduced-motion: reduce)').matches

// The start page: the photo changes every few seconds, a small plane crosses the sky, and the next places wait as cards.
function Slides({ photos, onPick }) {
  const [at, setAt] = useState(0)
  const [busy, setBusy] = useState(false) // nothing moves away while you point at a card
  const n = photos.length
  useEffect(() => {
    if (busy || still()) return undefined
    const timer = setInterval(() => { if (!document.hidden) setAt((i) => (i + 1) % n) }, 6000)
    return () => clearInterval(timer)
  }, [busy, n, at])
  const now = photos[at]
  return (
    <>
      <div className="slides">
        {/* Only the photos near this one are loaded, so the page opens fast. */}
        {photos.map((p, i) => [n - 1, 0, 1].includes((i - at + n) % n) && <img key={p.url} className={`hero-photo ${i === at ? 'on' : ''}`} src={p.url} alt="" />)}
        <svg className="sky" viewBox="0 0 600 240" aria-hidden="true">
          <path className="trail" d="M10 220 C 150 40, 380 10, 590 70" />
          <g className="sky-plane"><path transform="rotate(90) translate(-18 -18) scale(1.5)" d={ICONS.flight} /></g>
        </svg>
      </div>
      <div className="next" onMouseEnter={() => setBusy(true)} onMouseLeave={() => setBusy(false)} onFocus={() => setBusy(true)} onBlur={() => setBusy(false)}>
        <div key={now.city} className="now"><strong>{now.city}</strong><span>{now.request}</span></div>
        <div className="cards">
          {photos.map((p, i) => {
            const place = (i - at + n) % n
            const seen = place >= 1 && place <= 3
            return (
              <button key={p.city} type="button" className="card" tabIndex={seen ? 0 : -1} aria-hidden={!seen} aria-label={`Plan ${p.request}`}
                style={{ '--place': place === 0 || place === n - 1 ? 1 : Math.min(place, 4), opacity: seen ? 1 : 0, pointerEvents: seen ? 'auto' : 'none' }}
                onClick={() => { setAt(i); onPick(p.request) }}>
                <img src={p.small ?? p.url} alt="" loading="lazy" /><b>{p.city}</b>
              </button>
            )
          })}
        </div>
      </div>
    </>
  )
}

export function Hero({ photo, slides, onPick, title, children, tall, back }) {
  return (
    <div className={`hero ${tall ? 'tall' : ''}`}>
      {slides ? <Slides photos={slides} onPick={onPick} /> : photo && <Photo photo={photo} width={1280} className="hero-photo settle" />}
      <Container size="lg" className="hero-text">
        {back && (
          <a className="back" href={back.href ?? '#/'} onClick={back.onClick}>
            <svg width="22" height="22" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M20 11H7.83l5.59-5.59L12 4l-8 8 8 8 1.41-1.41L7.83 13H20v-2z" /></svg>
            {back.label}
          </a>
        )}
        <h1>{title}</h1>
        {children}
      </Container>
    </div>
  )
}

const ICONS = { // Google Material Icons, Apache 2.0
  flight: 'M21 16v-2l-8-5V3.5c0-.83-.67-1.5-1.5-1.5S10 2.67 10 3.5V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5l8 2.5z',
  train: 'M12 2c-4 0-8 .5-8 4v9.5C4 17.43 5.57 19 7.5 19L6 20.5v.5h2.23l2-2H14l2 2h2v-.5L16.5 19c1.93 0 3.5-1.57 3.5-3.5V6c0-3.5-3.58-4-8-4zM7.5 17c-.83 0-1.5-.67-1.5-1.5S6.67 14 7.5 14s1.5.67 1.5 1.5S8.33 17 7.5 17zm3.5-7H6V6h5v4zm2 0V6h5v4h-5zm3.5 7c-.83 0-1.5-.67-1.5-1.5s.67-1.5 1.5-1.5 1.5.67 1.5 1.5-.67 1.5-1.5 1.5z',
  bus: 'M4 16c0 .88.39 1.67 1 2.22V20c0 .55.45 1 1 1h1c.55 0 1-.45 1-1v-1h8v1c0 .55.45 1 1 1h1c.55 0 1-.45 1-1v-1.78c.61-.55 1-1.34 1-2.22V6c0-3.5-3.58-4-8-4s-8 .5-8 4v10zm3.5 1c-.83 0-1.5-.67-1.5-1.5S6.67 14 7.5 14s1.5.67 1.5 1.5S8.33 17 7.5 17zm9 0c-.83 0-1.5-.67-1.5-1.5s.67-1.5 1.5-1.5 1.5.67 1.5 1.5-.67 1.5-1.5 1.5zm1.5-6H6V6h12v5z',
  hotel: 'M7 13c1.66 0 3-1.34 3-3S8.66 7 7 7s-3 1.34-3 3 1.34 3 3 3zm12-6h-8v7H3V5H1v15h2v-3h18v3h2v-9c0-2.21-1.79-4-4-4z',
  place: 'M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7zm0 9.5c-1.38 0-2.5-1.12-2.5-2.5s1.12-2.5 2.5-2.5 2.5 1.12 2.5 2.5-1.12 2.5-2.5 2.5z',
}
export const Icon = ({ name, size = 22, ...rest }) => <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" {...rest}><path d={ICONS[name]} /></svg>

export function Flying({ children }) {
  return (
    <div className="flying" role="status">
      <svg viewBox="0 0 600 120" aria-hidden="true">
        <path className="trail" d="M20 95 C 160 10, 400 10, 580 85" />
        <circle cx="20" cy="95" r="6" /><circle cx="580" cy="85" r="6" />
        <g className="plane"><path transform="rotate(90) translate(-15 -15) scale(1.25)" d={ICONS.flight} /></g>
      </svg>
      <p>{children}</p>
    </div>
  )
}
