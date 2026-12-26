import { Alert, Checkbox, NumberInput, SimpleGrid, Slider, Stack, Text, TextInput } from '@mantine/core'
import { useState } from 'react'

const USUAL = 30
const MOST = 90
const LONG = 21
const add = (iso, n) => { const d = new Date(`${iso}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10) }
const between = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 86400000) + 1

// 1 to 30 days on a slider, or up to 90 days with a number or a last day.
export default function TripDays({ start, days, onChange }) {
  const [longer, setLonger] = useState(days > USUAL)
  const count = Number(days) || 1
  const last = start && days ? add(start, count - 1) : ''
  return (
    <Stack gap="sm">
      <div>
        <Text fw={500} size="sm">{longer ? 'Longer trip' : days ? `${days} ${count === 1 ? 'day' : 'days'}` : 'How many days?'}</Text>
        {!longer && <Slider mt="xs" mb="xl" min={1} max={USUAL} value={count} onChange={onChange} thumbLabel="Days" thumbSize={24} size="lg" color="peacock"
          marks={[1, 7, 14, 21, 30].map((v) => ({ value: v, label: v }))} />}
      </div>
      {longer && (
        <SimpleGrid cols={{ base: 1, xs: 2 }}>
          <NumberInput label="Number of days" min={1} max={MOST} allowDecimal={false} value={days} onChange={onChange} />
          <TextInput type="date" label="Or choose your last day" disabled={!start} min={start || undefined} max={start ? add(start, MOST - 1) : undefined} value={last}
            onChange={(e) => { const n = e.currentTarget.value && between(start, e.currentTarget.value); if (n >= 1) onChange(Math.min(n, MOST)) }} />
        </SimpleGrid>
      )}
      <Checkbox label={`Longer than ${USUAL} days (up to ${MOST})`} checked={longer}
        onChange={(e) => { setLonger(e.currentTarget.checked); if (!e.currentTarget.checked && days > USUAL) onChange(USUAL) }} />
      <LongTrip days={count} />
    </Stack>
  )
}

export function LongTrip({ days }) {
  if (days <= LONG) return null
  return (
    <Alert color="marigold" title={`${days} days is a long trip`} role="status">
      <Text size="sm">You can still plan it. Check how long your visa lets you stay, keep some rest days, and keep extra money because prices can change.</Text>
    </Alert>
  )
}
