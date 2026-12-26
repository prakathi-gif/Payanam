import { Accordion, Alert, Button, Checkbox, Container, Group, List, Modal, NumberInput, Select, Stack, Tabs, Text, Textarea } from '@mantine/core'
import { useState } from 'react'
import { api, dayName, go, rupees, useLoad } from './api.js'
import KeepNote from './KeepNote.jsx'
import { Budget, Card, Glance, Loading, Problem, Timeline, Trust, Ways } from './parts.jsx'
import { citiesOf, Hero, usePhotos } from './photos.jsx'

export default function TripPage({ id }) {
  const { data, error, reload } = useLoad(`/trips/${id}`)
  const risk = useLoad(`/trips/${id}/risk`)
  const [open, setOpen] = useState(false)
  const [check, setCheck] = useState({})

  const cities = citiesOf(data?.trip.items ?? [])
  const photos = usePhotos(cities)

  if (!data) return <><Hero title="Your trip" back={{ label: 'Back to start' }} /><Container size="lg" className="page low">{error ? <Problem onRetry={reload}>{error}</Problem> : <Loading label="Loading your trip" />}</Container></>
  const { trip } = data
  const first = trip.items.reduce((a, i) => (i.start < a ? i.start : a), trip.items[0].start)

  const checkNow = async () => {
    setCheck({ busy: true })
    try { setCheck({ result: await api(`/trips/${id}/check`, {}) }) } catch (e) { setCheck({ error: e.message }) }
  }
  const start = async (body) => { const r = await api(`/trips/${id}/repairs`, body); go(`/repair/${r.id}`) }

  return (
    <>
    <Hero back={{ label: 'Back to start' }} title={cities.join(' and ') || 'Your trip'} photo={cities.map((c) => photos.covers[c]).find(Boolean)}>
      <p>Leaving {dayName(first)}, {trip.people} {trip.people === 1 ? 'person' : 'people'}. Version {trip.version}</p>
      <Group mt="lg">
        <Button color="marigold.5" autoContrast onClick={() => setOpen(true)}>Trigger disruption</Button>
        <Button className="plain" variant="outline" onClick={checkNow} loading={check.busy}>Check now</Button>
        <Button className="plain" variant="outline" component="a" href={`/api/trips/${id}/pdf`} download>Download PDF</Button>
      </Group>
    </Hero>
    <Container size="lg" className="page">
    <Stack>
      <div aria-live="polite">
        {check.error && <Problem onRetry={checkNow}>{check.error}</Problem>}
        {check.result && <CheckResult result={check.result} start={start} />}
      </div>
      <Tabs className="tabs" variant="pills" radius="md" defaultValue="plan" keepMounted={false}>
        <Tabs.List mb="md"><Tabs.Tab value="plan">Plan</Tabs.Tab><Tabs.Tab value="risk">Weak points</Tabs.Tab><Tabs.Tab value="history">History</Tabs.Tab></Tabs.List>
        <Tabs.Panel value="plan">
          <div className="split">
            <Stack><KeepNote check={data.check} tips={trip.tips} /><Glance overview={data.overview} /><Card><Timeline items={trip.items} free={data.overview?.free_days} photos={photos.places} /></Card></Stack>
            <Stack>
              <Card className="panel tint"><Budget total={data.total} budget={trip.rules.budget} reserve={trip.reserve} /></Card>
              <Ways ways={trip.ways} /><Trust trust={data.trust} />
            </Stack>
          </div>
        </Tabs.Panel>
        <Tabs.Panel value="risk"><Risk {...risk} /></Tabs.Panel>
        <Tabs.Panel value="history"><History trip={trip} /></Tabs.Panel>
      </Tabs>
      <Trigger opened={open} close={() => setOpen(false)} trip={trip} start={start} />
    </Stack>
    </Container>
    </>
  )
}

function CheckResult({ result, start }) {
  const [error, setError] = useState(null)
  const real = result.checked.some((c) => !['simulated', 'estimated', 'none'].includes(c.source))
  const title = result.found.length ? 'We found a problem' : real ? 'No problems found in what we could check' : 'Nothing in this trip can be checked yet'
  return (
    <Alert bg="#fff" color={result.found.length ? 'orange' : real ? 'peacock' : 'gray'} title={title}>
      <List size="sm">
        {result.checked.map((c) => <List.Item key={c.what}>{c.what}: {c.result}{c.source === 'replay' && ' (saved earlier, not live)'}{c.warning && `. Live check failed: ${c.warning}`}</List.Item>)}
      </List>
      {result.found.map((f) => (
        <Group key={f.item_id + f.kind} mt="sm">
          <Text size="sm" fw={600}>{f.text}</Text>
          <Button size="xs" onClick={() => start({ kind: f.kind, item_id: f.item_id, delay_minutes: f.delay_minutes }).catch((e) => setError(e.message))}>Find a fix</Button>
        </Group>
      ))}
      {error && <Text c="red.8" size="sm" mt="sm">{error}</Text>}
    </Alert>
  )
}

const KINDS = [
  { value: 'transport_cancelled', label: 'A ride is cancelled', type: 'transport' },
  { value: 'transport_delayed', label: 'A ride is late', type: 'transport' },
  { value: 'place_closed', label: 'A place is closed', type: 'activity' },
  { value: 'bad_weather', label: 'Bad weather', type: 'activity', outdoor: true },
]

function Trigger({ opened, close, trip, start }) {
  const active = trip.items.filter((i) => ['planned', 'delayed'].includes(i.status))
  const usable = (k) => active.filter((i) => i.type === k.type && (!k.outdoor || i.outdoor))
  const kinds = KINDS.filter((k) => usable(k).length)
  const [kind, setKind] = useState('transport_cancelled')
  const [item, setItem] = useState(null)
  const [hours, setHours] = useState(3)
  const [text, setText] = useState('')
  const [preview, setPreview] = useState(false)
  const [error, setError] = useState(null)
  const [sending, setSending] = useState(false)
  const chosen = KINDS.find((k) => k.value === kind)
  const items = usable(chosen).map((i) => ({ value: i.id, label: i.name }))
  const itemId = items.some((i) => i.value === item) ? item : items[0]?.value

  const send = async (body) => {
    setSending(true); setError(null)
    try { await start({ ...body, preview }) } catch (e) { setError(e.message); setSending(false) }
  }
  return (
    <Modal opened={opened} onClose={close} title="What went wrong?" closeButtonProps={{ 'aria-label': 'Close' }}>
      <Stack>
        <Tabs defaultValue="pick">
          <Tabs.List grow mb="md"><Tabs.Tab value="pick">Pick a problem</Tabs.Tab><Tabs.Tab value="type">Describe it</Tabs.Tab></Tabs.List>
          <Tabs.Panel value="pick">
            <Stack>
              <Select label="Problem" data={kinds} value={kind} onChange={setKind} allowDeselect={false} />
              <Select label={chosen.type === 'transport' ? 'Ride' : 'Place'} data={items} value={itemId} onChange={setItem} allowDeselect={false} />
              {kind === 'transport_delayed' && <NumberInput label="Hours late" min={0.5} max={48} step={0.5} value={hours} onChange={setHours} />}
              <Button loading={sending} onClick={() => send({ kind, item_id: itemId, delay_minutes: kind === 'transport_delayed' ? Math.round(hours * 60) : 0 })}>Find a fix</Button>
            </Stack>
          </Tabs.Panel>
          <Tabs.Panel value="type">
            <Stack>
              <Textarea label="What happened?" description="For example: our bus to Madurai is 3 hours late" maxLength={500} autosize minRows={2} value={text} onChange={(e) => setText(e.currentTarget.value)} />
              <Button loading={sending} disabled={!text.trim()} onClick={() => send({ text })}>Find a fix</Button>
            </Stack>
          </Tabs.Panel>
        </Tabs>
        <Checkbox label="What if? Only preview, do not change my trip" checked={preview} onChange={(e) => setPreview(e.currentTarget.checked)} />
        {error && <Problem>{error}</Problem>}
      </Stack>
    </Modal>
  )
}

function Risk({ data, error, reload }) {
  if (error) return <Problem onRetry={reload}>{error}</Problem>
  if (!data) return <Loading label="Working out the weak points" />
  const percent = (x) => (x < 0.01 ? 'under 1%' : `${Math.round(100 * x)}%`)
  return (
    <Card title="Where this trip could break">
      <Text>In {percent(data.chance_of_trouble)} of {data.runs.toLocaleString('en-IN')} simulated trips, at least one thing went wrong.</Text>
      <List my="sm">{data.weak_points.map((w) => <List.Item key={w.item_id}>{w.name}: {percent(w.chance)}</List.Item>)}</List>
      <Text size="sm" c="#3c5564">Delay figures: {data.assumptions.toLowerCase()}. Use this to compare parts of the trip, not as a forecast.</Text>
    </Card>
  )
}

function History({ trip }) {
  if (!trip.history.length) return <Card><Text c="#3c5564">This is the first version. Each repair you accept is listed here.</Text></Card>
  return (
    <Stack>
      <Text>You are on version {trip.version}.</Text>
      <Accordion variant="separated" styles={{ item: { background: '#fff' } }}>
        {[...trip.history].reverse().map((h) => (
          <Accordion.Item key={h.version} value={String(h.version)}>
            <Accordion.Control>Version {h.version}, {rupees(h.items.reduce((s, i) => s + i.cost, 0))}. Replaced because: {h.reason}</Accordion.Control>
            <Accordion.Panel><Timeline items={h.items} compact /></Accordion.Panel>
          </Accordion.Item>
        ))}
      </Accordion>
    </Stack>
  )
}
