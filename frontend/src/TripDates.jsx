import { Alert, SimpleGrid, Text, TextInput } from '@mantine/core'
import { useState } from 'react'

const MOST = 90
const LONG = 21
const add = (iso, n) => { const d = new Date(`${iso}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10) }
const between = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 86400000) + 1
// The local date, because toISOString would give yesterday before 5:30 am in India.
const today = () => new Date().toLocaleDateString('en-CA')
// A click anywhere in the box opens the calendar, not only on the small icon.
const open = (e) => { try { e.currentTarget.showPicker() } catch { /* typing still works */ } }

export const datesOk = (start, days) => start >= today() && days >= 1 && days <= MOST

// Pick the first and the last day. We count the days.
export default function TripDates({ start, days, onChange }) {
  const [typed, setTyped] = useState(null) // a last day that does not work yet
  const last = typed ?? (start && days ? add(start, days - 1) : '')
  const count = start && last ? between(start, last) : 0
  const late = start && start < today()
  const wrong = last && start && (count < 1 ? 'The last day must be after the first day.' : count > MOST ? `A trip can be up to ${MOST} days.` : null)
  const setLast = (value) => {
    const n = start && value ? between(start, value) : 0
    const good = n >= 1 && n <= MOST
    setTyped(good ? null : value)
    onChange({ days: good ? n : '' })
  }
  const setStart = (value) => {
    const n = value && typed ? between(value, typed) : 0
    const good = n >= 1 && n <= MOST
    if (good) setTyped(null)
    onChange({ start_date: value, ...(good ? { days: n } : {}) })
  }
  return (
    <div>
      <SimpleGrid cols={{ base: 1, xs: 2 }} spacing="md">
        <TextInput type="date" size="md" label="First day" min={today()} value={start ?? ''} onClick={open} onChange={(e) => setStart(e.currentTarget.value)} error={late ? 'This day has already passed.' : null} />
        <TextInput type="date" size="md" label="Last day" min={start || today()} max={start ? add(start, MOST - 1) : undefined} value={last} onClick={open} onChange={(e) => setLast(e.currentTarget.value)} error={wrong} />
      </SimpleGrid>
      <Text mt="xs" fw={600} role="status">{start && last && !wrong ? `Your trip is ${count} ${count === 1 ? 'day' : 'days'}` : 'Pick both days and we count the days for you.'}</Text>
      {!wrong && <LongTrip days={count} />}
    </div>
  )
}

function LongTrip({ days }) {
  if (days <= LONG) return null
  return (
    <Alert mt="sm" color="marigold" title={`${days} days is a long trip`} role="status">
      <Text size="sm">You can still plan it. Check how long your visa lets you stay, keep some rest days, and keep extra money because prices can change.</Text>
    </Alert>
  )
}
