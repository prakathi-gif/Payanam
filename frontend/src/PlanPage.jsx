import { Alert, Autocomplete, Button, Chip, Container, Group, MultiSelect, NumberInput, Select, SimpleGrid, Stack, TagsInput, Text, TextInput } from '@mantine/core'
import { useEffect, useState } from 'react'
import { api, dayName, go, useLoad, useRun } from './api.js'
import { firstChoice, LookUp, PlanCards } from './Plans.jsx'
import KeepNote from './KeepNote.jsx'
import { Budget, Card, Days, Glance, Loading, Problem, Timeline, Trust, Ways } from './parts.jsx'
import { Flying, Hero, usePhotos } from './photos.jsx'
import TripDays from './TripDays.jsx'

const TYPES = ['temple', 'museum', 'nature', 'history', 'shopping', 'food', 'landmark']

// The local date, because toISOString would give yesterday before 5:30 am in India.
const today = () => new Date().toLocaleDateString('en-CA')

export default function PlanPage({ id }) {
  const { run, error, reload } = useRun(id)
  const [failed, setFailed] = useState(null)
  const [sending, setSending] = useState(false)
  const [picked, setPicked] = useState(null)

  const state = run?.state
  const cities = state?.brief?.destinations ?? []
  const photos = usePhotos(cities)
  useEffect(() => { if (state?.status === 'saved') go(`/trip/${run.trip_id}`) }, [state?.status, run?.trip_id])

  const reply = async (body) => {
    setSending(true); setFailed(null)
    try { await api(`/plans/${id}/reply`, body); await reload() } catch (e) { setFailed(e.message) }
    setSending(false)
  }

  if (!run) return <><Hero title="Your plan" back={{ label: 'Back to start' }} /><Container size="lg" className="page low">{error ? <Problem onRetry={reload}>{error}</Problem> : <Loading label="Loading your plan" />}</Container></>
  const waiting = run.waiting_for?.type
  // The sentence is put back in the box, so a wrong word can be corrected.
  const keepText = () => { const text = state.brief?.text || state.text; if (text) localStorage.setItem('draft', text) }
  const plans = state.plans ?? []
  const plan = plans.find((p) => p.id === picked) ?? plans.find((p) => p.id === firstChoice(plans))
  const props = { state, reply, sending, photos, plans, plan, setPicked }
  const title = { questions: 'A few quick questions', impossible: 'This trip does not fit yet', approve_plan: `Your plan for ${cities.join(' and ')}` }[waiting]
    ?? (cities.length ? cities.join(' and ') : 'Your trip')
  return (
    <>
    <Hero title={title} back={{ label: 'Back, change my request', onClick: keepText }} photo={cities.map((c) => photos.covers[c]).find(Boolean)}>
      {waiting === 'questions' && <p>“{state.brief.text}”</p>}
      {waiting === 'impossible' && <p>{state.problem}</p>}
      {waiting === 'approve_plan' && <>
        <p>{dayName(state.brief.start_date)}, {state.brief.days} {state.brief.days === 1 ? 'day' : 'days'}, {state.brief.people} {state.brief.people === 1 ? 'person' : 'people'}</p>
        <Group mt="lg"><Button size="md" color="marigold.5" autoContrast onClick={() => reply({ action: 'approve', plan: plan?.id })} loading={sending}>Approve this plan</Button></Group>
      </>}
    </Hero>
    <Container size="lg" className="page">
    <Stack>
      {(failed || state.error) && <Problem>{failed || state.error}</Problem>}
      {run.busy && (
        <Flying>{state.brief ? 'Agents are planning your trip' : 'Reading your request'}</Flying>
      )}
      {state.status === 'failed' && <Button component="a" href="#/" variant="default" w="fit-content">Write a new request</Button>}
      {run.stopped_midway && <Problem>This plan stopped before it finished. Restart the server to continue it.</Problem>}
      {waiting === 'questions' && <Questions key={JSON.stringify(run.waiting_for)} questions={run.waiting_for.questions} {...props} />}
      {waiting === 'impossible' && <Impossible choices={run.waiting_for.choices} {...props} />}
      {waiting === 'approve_plan' && <Review {...props} />}
    </Stack>
    </Container>
    </>
  )
}

function Questions({ questions, state, reply, sending }) {
  const [picked, setPicked] = useState({})
  const [typed, setTyped] = useState('')
  const [own, setOwn] = useState({ start_date: '', days: state.brief.days ?? '', people: '', sure: false })
  const cities = useLoad('/cities')
  const answer = () => {
    const patch = {}
    for (const q of questions) {
      for (const label of [picked[q.field] ?? []].flat()) {
        const p = q.options.find((o) => o.label === label).patch
        for (const [k, v] of Object.entries(p)) patch[k] = Array.isArray(v) && patch[k] ? [...patch[k], ...v] : v
      }
    }
    if (typed.trim()) patch.destinations = [typed.trim()]
    if (own.start_date) { patch.start_date = own.start_date; delete patch.days }
    if (own.days && (own.start_date || own.sure)) patch.days = own.days
    if (own.people) { patch.people = own.people; delete patch.children; delete patch.elderly }
    reply({ patch })
  }
  const needsPlace = questions.some((q) => q.field === 'destinations') && !picked.destinations && !typed.trim()
  return (
    <Stack>
      {questions.map((q) => (
        <Card key={q.field}>
          <fieldset style={{ border: 0, margin: 0, padding: 0 }}>
            <legend><Text fw={600} size="lg" mb="sm">{q.text}{q.many && ' Pick as many as you like.'}</Text></legend>
            <Chip.Group multiple={!!q.many} value={picked[q.field] ?? (q.many ? [] : null)} onChange={(v) => {
              setPicked({ ...picked, [q.field]: v })
              if (q.field === 'dates') setOwn({ ...own, start_date: '', sure: false })
              if (q.field === 'people') setOwn({ ...own, people: '' })
            }}>
              <Group gap="xs">{q.options.map((o) => <Chip key={o.label} value={o.label} size="md">{o.label}</Chip>)}</Group>
            </Chip.Group>
            {q.field === 'dates' && (
              <SimpleGrid cols={{ base: 1, sm: 2 }} spacing="xl" mt="lg">
                <TextInput type="date" label="Or choose your own first day" min={today()} value={own.start_date}
                  onChange={(e) => { setOwn({ ...own, start_date: e.currentTarget.value }); setPicked({ ...picked, dates: null }) }} />
                <TripDays start={own.start_date} days={own.days} onChange={(v) => { setOwn({ ...own, days: v, sure: true }); setPicked({ ...picked, dates: null }) }} />
              </SimpleGrid>
            )}
            {q.field === 'people' && <NumberInput mt="md" maw={220} label="Or type the number of people" min={1} max={20} allowDecimal={false} value={own.people}
              onChange={(v) => { setOwn({ ...own, people: v }); setPicked({ ...picked, people: null }) }} />}
            {q.any_city && <Autocomplete mt="md" label="Or type any city or country" data={cities.data ?? []} limit={8} value={typed} onChange={setTyped} />}
          </fieldset>
        </Card>
      ))}
      <Text size="sm">We assume anything you skip, and show you what we assumed.</Text>
      <Group>
        <Button size="md" color="marigold.5" autoContrast onClick={answer} loading={sending} disabled={needsPlace}>Make my plan</Button>
        <Button size="md" variant="default" onClick={() => reply({ just_plan: true })} disabled={sending || needsPlace}>Just plan it for me</Button>
      </Group>
    </Stack>
  )
}

function Impossible({ choices, state, reply, sending }) {
  return (
    <Stack>
      {choices.length > 0 ? (
        <Card title="Changes that work">
          <Group>{choices.map((c) => <Button key={c.label} variant="default" disabled={sending} onClick={() => reply({ patch: c.patch })}>{c.label}</Button>)}</Group>
        </Card>
      ) : <Card><Text>We tried fewer days, a cheaper hotel and a bigger budget, and none of them worked. Change the details below.</Text></Card>}
      <Card title="Your details"><Details state={state} reply={reply} sending={sending} /></Card>
    </Stack>
  )
}

function Review({ state, reply, sending, photos, plans, plan, setPicked }) {
  const { brief } = state
  const trip = plan?.trip ?? state.trip
  const total = trip.items.reduce((s, i) => s + i.cost, 0)
  return (
    <Stack>
      <KeepNote key={JSON.stringify(state.check)} check={state.check} tips={trip.tips} popup />
      <PlanCards plans={plans} value={plan?.id} onChange={setPicked} />
      <LookUp names={plan?.names} />
      <Card title="What we assumed">
        <ul className="tags assumed">{Object.entries(brief.assumptions).map(([k, v]) => <li key={k}>{v}</li>)}</ul>
        <Details state={state} reply={reply} sending={sending} />
      </Card>
      <Glance overview={state.overview} />
      <div className="split">
        <Card title="Day by day"><Timeline items={trip.items} free={state.overview?.free_days} photos={photos.places} /></Card>
        <Stack className="side">
          <Card className="panel tint"><Budget total={total} budget={trip.rules.budget} reserve={trip.reserve} /></Card>
          <Ways ways={trip.ways} />
          <Trust trust={plan?.trust ?? state.trust} />
          <Days items={trip.items} free={state.overview?.free_days} photos={photos.places} />
        </Stack>
      </div>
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
  const cities = useLoad('/cities')
  const [b, setB] = useState({
    origin: brief.origin, destinations: brief.destinations, start_date: brief.start_date, days: brief.days, people: brief.people, budget: brief.budget,
    likes: brief.likes ?? [], must_visit: brief.must_visit, forbidden_modes: brief.forbidden_modes, hotel_level: brief.hotel_level, pace: brief.pace, style: brief.style,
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
          <Autocomplete label="Start from" data={cities.data ?? []} limit={8} value={b.origin ?? ''} onChange={set('origin')} required />
          <TagsInput label="Visit" description="Any city in the world. Press Enter after each one." data={cities.data ?? []} limit={8} maxTags={5} acceptValueOnBlur
            value={b.destinations} onChange={set('destinations')} />
          <TextInput label="First day" type="date" value={b.start_date ?? ''} onChange={(e) => set('start_date')(e.currentTarget.value)} required />
          <NumberInput label="People" min={1} max={20} value={b.people} onChange={set('people')} required />
          <NumberInput label="Budget for everyone" prefix="₹" thousandSeparator="," min={1} value={b.budget} onChange={set('budget')} required />
          <Select label="Hotel" data={[{ value: '1', label: 'Budget' }, { value: '2', label: 'Mid-range' }, { value: '3', label: 'Luxury' }]}
            value={String(b.hotel_level)} onChange={(v) => set('hotel_level')(Number(v))} allowDeselect={false} />
          <Select label="Pace" data={[{ value: 'relaxed', label: 'Relaxed' }, { value: 'packed', label: 'Packed' }]} value={b.pace} onChange={set('pace')} allowDeselect={false} />
          <Select label="Travel style" description="Decides what we protect first if something goes wrong." value={b.style} onChange={set('style')} allowDeselect={false}
            data={[{ value: 'balanced', label: 'Balanced' }, { value: 'business', label: 'Business: arrive on time' }, { value: 'budget', label: 'Budget: keep the sights' }, { value: 'family', label: 'Family: good hotel, no late nights' }]} />
          <MultiSelect label="You like" data={TYPES} value={b.likes} onChange={set('likes')} />
          <MultiSelect label="Do not travel by" data={['train', 'bus', 'flight']} value={b.forbidden_modes} onChange={set('forbidden_modes')} />
        </SimpleGrid>
        <TripDays start={b.start_date} days={b.days} onChange={set('days')} />
        <MultiSelect label="Must visit" description="We never drop these." data={options} value={b.must_visit.filter((m) => options.some((o) => o.value === m))} onChange={set('must_visit')} />
        {places.error && <Alert color="red">{places.error}</Alert>}
        <Group><Button type="submit" loading={sending}>Update the plan</Button><Button variant="default" onClick={close}>Keep it as it was</Button></Group>
      </Stack>
    </form>
  )
}
