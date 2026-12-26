import { Button, Modal } from '@mantine/core'
import { useState } from 'react'

const Bell = () => (
  <svg className="bell" width="26" height="26" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
    <path d="M12 22c1.1 0 2-.9 2-2h-4c0 1.1.9 2 2 2zm6-6v-5c0-3.07-1.63-5.64-4.5-6.32V4c0-.83-.67-1.5-1.5-1.5s-1.5.67-1.5 1.5v.68C7.64 5.36 6 7.92 6 11v5l-2 2v1h16v-1l-2-2z" />
  </svg>
)

function Names({ title, advice, names }) {
  const first = names.slice(0, 6)
  const rest = names.slice(6)
  return (
    <div className="unknown">
      <h3>{title}</h3>
      <p>{advice}</p>
      <ul className="tags">{first.map((n) => <li key={n}>{n}</li>)}</ul>
      {rest.length > 0 && <details><summary>Show {rest.length} more</summary><ul className="tags">{rest.map((n) => <li key={n}>{n}</li>)}</ul></details>}
    </div>
  )
}

function Body({ check, tips }) {
  const { fees, hours, other } = check
  const same = fees.length > 0 && fees.join() === hours.join()
  return (
    <>
      {same && <Names title="We do not know the entry fees or opening hours" advice="Look these up before you go, and keep some extra money." names={fees} />}
      {!same && fees.length > 0 && <Names title="We do not know the entry fees" advice="Look these up, and keep some extra money." names={fees} />}
      {!same && hours.length > 0 && <Names title="Opening hours are not confirmed" advice="Check that these are open on your day." names={hours} />}
      {(other.length > 0 || tips.length > 0) && <ul className="points">{[...other, ...tips].map((t) => <li key={t}>{t}</li>)}</ul>}
    </>
  )
}

const count = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`

// A slim bar at the top of the plan that opens the full note. With popup, the note also opens once by itself.
export default function KeepNote({ check, tips = [], popup }) {
  const words = JSON.stringify([check, tips])
  const [open, setOpen] = useState(() => !!popup && sessionStorage.getItem('note-seen') !== words)
  if (!check) return null
  const places = new Set([...check.fees, ...check.hours]).size
  const more = check.other.length + tips.length
  if (!places && !more) return null
  const close = () => { if (popup) sessionStorage.setItem('note-seen', words); setOpen(false) }
  return (
    <>
      <section className="note-bar" aria-label="Check these before you go">
        <Bell />
        <p><b>Check these before you go</b><span>{[places && `${count(places, 'place')} with fees or hours to look up`, more && count(more, 'travel tip')].filter(Boolean).join(' and ')}</span></p>
        <Button variant="white" onClick={() => setOpen(true)}>Show the list</Button>
      </section>
      <Modal opened={open} onClose={close} withCloseButton={false} size={560} centered padding={0} radius="lg" aria-label="Check these before you go">
        <div className="note">
          <header><Bell /><h2>Check these before you go</h2></header>
          <div className="note-text">
            <Body check={check} tips={tips} />
            <Button mt="lg" size="md" fullWidth onClick={close} data-autofocus>Got it, show my plan</Button>
          </div>
        </div>
      </Modal>
    </>
  )
}
