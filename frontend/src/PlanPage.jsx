import { Accordion, Alert, Button, Chip, Group, List, Loader, MultiSelect, NumberInput, Select, SimpleGrid, Stack, Text, TextInput, Title } from '@mantine/core'
import { useEffect, useState } from 'react'
import { api, go, useLoad, useRun } from './api.js'
import { Budget, Card, Loading, Log, Problem, Timeline } from './parts.jsx'

const CITIES = ['Coimbatore', 'Madurai', 'Rameswaram', 'Chennai', 'Kochi']
const TYPES = ['temple', 'museum', 'nature', 'history', 'shopping', 'food']

export default function PlanPage({ id }) {
  const { run, error, reload } = useRun(id)
  const [failed, setFailed] = useState(null)
  const [sending, setSending] = useState(false)

  const state = run?.state
  useEffect(() => { if (state?.status === 'saved') go(`/trip/${run.trip_id}`) }, [state?.status, run?.trip_id])

  const reply = async (body) => {
    setSending(true); setFailed(null)
    try { await api(`/plans/${id}/reply`, body); await reload() } catch (e) { setFailed(e.message) }
    setSending(false)
  }

  if (error && !run) return <Problem onRetry={reload}>{error}</Problem>
  if (!run) return <Loading label="Loading your plan" />
  const waiting = run.waiting_for?.type
  const props = { state, reply, sending }
  return (
    <Stack>
      {(failed || state.error) && <Problem>{failed || state.error}</Problem>}
      {run.busy && (
        <Group role="status"><Loader size="sm" /><Text>{state.brief ? 'Agents are planning your trip' : 'Reading your request'}</Text></Group>
      )}
      {state.status === 'failed' && <Button component="a" href="#/" variant="default" w="fit-content">Write a new request</Button>}
      {run.stopped_midway && <Problem>This plan stopped before it finished. Restart the server to continue it.</Problem>}
      {waiting === 'questions' && <Questions key={JSON.stringify(run.waiting_for)} questions={run.waiting_for.questions} {...props} />}
      {waiting === 'impossible' && <Impossible choices={run.waiting_for.choices} {...props} />}
      {waiting === 'approve_plan' && <Review {...props} />}
    </Stack>
  )
}

function Questions({ questions, state, reply, sending }) {
  const [picked, setPicked] = useState({})
  const answer = () => {
    const patch = {}
    for (const q of questions) {
      for (const label of [picked[q.field] ?? []].flat()) {
        const p = q.options.find((o) => o.label === label).patch
        for (const [k, v] of Object.entries(p)) patch[k] = Array.isArray(v) && patch[k] ? [...patch[k], ...v] : v
      }
    }
    reply({ patch })
  }
  const needsPlace = questions.some((q) => q.field === 'destinations') && !picked.destinations
  return (
    <Stack>
      <div>
        <Title order={1}>A few quick questions</Title>
        <Text c="gray.7">“{state.brief.text}”</Text>
      </div>
      {questions.map((q) => (
        <Card key={q.field}>
          <fieldset style={{ border: 0, margin: 0, padding: 0 }}>
            <legend><Text fw={600} mb="sm">{q.text}{q.many && ' Pick as many as you like.'}</Text></legend>
            <Chip.Group multiple={!!q.many} value={picked[q.field] ?? (q.many ? [] : null)} onChange={(v) => setPicked({ ...picked, [q.field]: v })}>
              <Group gap="xs">{q.options.map((o) => <Chip key={o.label} value={o.label} size="md">{o.label}</Chip>)}</Group>
            </Chip.Group>
          </fieldset>
        </Card>
      ))}
      <Text size="sm" c="gray.7">We assume anything you skip, and show you what we assumed.</Text>
      <Group>
        <Button onClick={answer} loading={sending} disabled={needsPlace}>Make my plan</Button>
        <Button variant="default" onClick={() => reply({ just_plan: true })} disabled={sending || needsPlace}>Just plan it for me</Button>
      </Group>
    </Stack>
  )
}

function Impossible({ choices, state, reply, sending }) {
  return (
    <Stack>
      <Title order={1}>This trip does not fit yet</Title>
      <Text>{state.problem}</Text>
      {choices.length > 0 ? (
        <Card title="Changes that work">
          <Group>{choices.map((c) => <Button key={c.label} variant="default" disabled={sending} onClick={() => reply({ patch: c.patch })}>{c.label}</Button>)}</Group>
        </Card>
      ) : <Text>We tried fewer days, a cheaper hotel and a bigger budget, and none of them worked. Change the details below.</Text>}
      <Details state={state} reply={reply} sending={sending} />
    </Stack>
  )
}

function Review({ state, reply, sending }) {
  const { trip, brief, warnings } = state
  const total = trip.items.reduce((s, i) => s + i.cost, 0)
  return (
    <Stack>
      <Title order={1}>Your plan for {brief.destinations.join(' and ')}</Title>
      <Card><Budget total={total} budget={trip.rules.budget} reserve={trip.reserve} /></Card>
      <Card title="What we assumed">
        <List size="sm" mb="md">{Object.entries(brief.assumptions).map(([k, v]) => <List.Item key={k}>{v}</List.Item>)}</List>
        <Details state={state} reply={reply} sending={sending} />
      </Card>
      <Card title="Day by day"><Timeline items={trip.items} /></Card>
      <Accordion variant="contained">
        {warnings.length > 0 && (
          <Accordion.Item value="check">
            <Accordion.Control>{warnings.length} thing{warnings.length > 1 && 's'} to check before you go</Accordion.Control>
            <Accordion.Panel><List size="sm">{warnings.map((w) => <List.Item key={w}>{w}</List.Item>)}</List></Accordion.Panel>
          </Accordion.Item>
        )}
        <Accordion.Item value="how">
          <Accordion.Control>How this plan was made</Accordion.Control>
          <Accordion.Panel><Log entries={state.log} /></Accordion.Panel>
        </Accordion.Item>
      </Accordion>
      <Group><Button size="md" onClick={() => reply({ action: 'approve' })} loading={sending}>Approve this plan</Button></Group>
    </Stack>
  )
}

function Details({ state, reply, sending }) {
  const [open, setOpen] = useState(false)
  if (!open) return <Button variant="default" w="fit-content" onClick={() => setOpen(true)}>Change details</Button>
  return <DetailsForm brief={state.brief} reply={reply} sending={sending} close={() => setOpen(false)} />
}

function DetailsForm({ brief, reply, sending, close }) {
  const places = useLoad('/places')
  const [b, setB] = useState({
    origin: brief.origin, destinations: brief.destinations, start_date: brief.start_date, days: brief.days, people: brief.people, budget: brief.budget,
    likes: brief.likes ?? [], must_visit: brief.must_visit, forbidden_modes: brief.forbidden_modes, hotel_level: brief.hotel_level, pace: brief.pace,
  })
  const set = (field) => (value) => setB({ ...b, [field]: value })
  const send = (e) => {
    e.preventDefault()
    const patch = Object.fromEntries(Object.entries(b).filter(([k, v]) => JSON.stringify(v) !== JSON.stringify(brief[k] ?? (k === 'likes' ? [] : null))))
    if (Object.keys(patch).length) reply({ patch }); else close()
  }
  const options = (places.data ?? []).filter((p) => b.destinations.includes(p.city)).map((p) => ({ value: p.id, label: p.name }))
  return (
    <form onSubmit={send}>
      <Stack>
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <Select label="Start from" data={CITIES} value={b.origin} onChange={set('origin')} allowDeselect={false} />
          <MultiSelect label="Visit" data={CITIES} value={b.destinations} onChange={set('destinations')} />
          <TextInput label="First day" type="date" value={b.start_date ?? ''} onChange={(e) => set('start_date')(e.currentTarget.value)} required />
          <NumberInput label="Days" min={1} max={3} value={b.days} onChange={set('days')} required />
          <NumberInput label="People" min={1} max={20} value={b.people} onChange={set('people')} required />
          <NumberInput label="Budget for everyone" prefix="₹" thousandSeparator="," min={1} value={b.budget} onChange={set('budget')} required />
          <Select label="Hotel" data={[{ value: '1', label: 'Budget' }, { value: '2', label: 'Mid-range' }, { value: '3', label: 'Comfort' }]}
            value={String(b.hotel_level)} onChange={(v) => set('hotel_level')(Number(v))} allowDeselect={false} />
          <Select label="Pace" data={[{ value: 'relaxed', label: 'Relaxed' }, { value: 'packed', label: 'Packed' }]} value={b.pace} onChange={set('pace')} allowDeselect={false} />
          <MultiSelect label="You like" data={TYPES} value={b.likes} onChange={set('likes')} />
          <MultiSelect label="Do not travel by" data={['train', 'bus', 'flight']} value={b.forbidden_modes} onChange={set('forbidden_modes')} />
        </SimpleGrid>
        <MultiSelect label="Must visit" description="We never drop these." data={options} value={b.must_visit.filter((m) => options.some((o) => o.value === m))} onChange={set('must_visit')} />
        {places.error && <Alert color="red">{places.error}</Alert>}
        <Group><Button type="submit" loading={sending}>Update the plan</Button><Button variant="default" onClick={close}>Keep it as it was</Button></Group>
      </Stack>
    </form>
  )
}
