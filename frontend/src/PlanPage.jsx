import { Alert, Autocomplete, Button, Chip, Container, Group, MultiSelect, NumberInput, Select, SimpleGrid, Stack, TagsInput, Text } from '@mantine/core'
import { useEffect, useState } from 'react'
import { api, dayName, go, rupees, useLoad, useRun } from './api.js'
import { firstChoice, LookUp, PlanCards } from './Plans.jsx'
import KeepNote from './KeepNote.jsx'
import { Budget, Card, Days, Glance, Loading, Problem, Timeline, Trust, Ways } from './parts.jsx'
import { Flying, Hero, Icon, usePhotos } from './photos.jsx'
import TripDates, { datesOk } from './TripDates.jsx'

const RIDES = [['train', 'Train'], ['bus', 'Bus or car'], ['flight', 'Flight']]
const TYPES = ['temple', 'museum', 'nature', 'history', 'shopping', 'food', 'landmark']

export default function PlanPage({ id }) {
  const { run, error, reload } = useRun(id)
  const [failed, setFailed] = useState(null)
  const [sending, setSending] = useState(false)
  const [picked, setPicked] = useState(null)

  const state = run?.state
  const cities = state?.brief?.destinations ?? []
  const photos = usePhotos(cities)
  const edit = useEdit(state?.brief)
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
  const props = { edit, state, reply, sending, photos, plans, plan, setPicked }
  const title = { questions: 'A few quick questions', impossible: 'This trip does not fit yet', approve_plan: `Your plan for ${cities.join(' and ')}` }[waiting]
    ?? (cities.length ? cities.join(' and ') : 'Your trip')
  return (
    <>
    <Hero title={title} back={{ label: 'Back, change my request', onClick: keepText }} photo={cities.map((c) => photos.covers[c]).find(Boolean)}>
      {waiting === 'questions' && <p>“{state.brief.text}”</p>}
      {waiting === 'impossible' && <p>{state.problem}</p>}
      {waiting === 'approve_plan' && <>
        <p>{dayName(state.brief.start_date)}, {state.brief.days} {state.brief.days === 1 ? 'day' : 'days'}, {state.brief.people} {state.brief.people === 1 ? 'person' : 'people'}</p>
        <Group mt="lg"><Button size="md" color="marigold.5" autoContrast onClick={() => reply({ action: 'approve', plan: plan?.id })} loading={sending} disabled={edit.changed.length > 0}>Approve this plan</Button></Group>
        {edit.changed.length > 0 && <p>Update your plan first, then approve it.</p>}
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
  const [money, setMoney] = useState('')
  const { children, elderly } = state.brief
  const [dates, setDates] = useState({ start_date: state.brief.start_date ?? '', days: state.brief.days ?? '' })
  const [who, setWho] = useState({ people: 2 + children + elderly, children, elderly })
  const cities = useLoad('/cities')
  const asks = (field) => questions.some((q) => q.field === field)
  const answer = () => {
    const patch = {}
    for (const q of questions) {
      for (const label of [picked[q.field] ?? []].flat()) {
        const p = q.options.find((o) => o.label === label).patch
        for (const [k, v] of Object.entries(p)) patch[k] = Array.isArray(v) && patch[k] ? [...patch[k], ...v] : v
      }
    }
    if (typed.trim()) patch.destinations = [typed.trim()]
    if (asks('dates') && dates.start_date) Object.assign(patch, dates)
    if (asks('people')) Object.assign(patch, who)
    if (money) { patch.budget = money; delete patch.hotel_level }
    reply({ patch })
  }
  const unready = (asks('dates') && dates.start_date && !datesOk(dates.start_date, dates.days)) || (asks('people') && !peopleOk(who))
  const needsPlace = questions.some((q) => q.field === 'destinations') && !picked.destinations && !typed.trim()
  return (
    <Stack>
      {questions.map((q) => (
        <Card key={q.field}>
          <fieldset style={{ border: 0, margin: 0, padding: 0 }}>
            <legend><Text fw={600} size="lg" mb="sm">{q.text}{q.many && !q.help && ' Pick as many as you like.'}</Text></legend>
            {q.help && <Text size="sm" mb="sm" c="#3c5564">{q.help}</Text>}
            <Chip.Group multiple={!!q.many} value={picked[q.field] ?? (q.many ? [] : null)} onChange={(v) => {
              setPicked({ ...picked, [q.field]: v })
              if (q.field === 'budget') setMoney('')
            }}>
              <Group gap="xs">{q.options.map((o) => <Chip key={o.label} value={o.label} size="md">{o.patch.travel_by && <Icon name={o.patch.travel_by[0]} size={18} className="chip-icon" />}{o.label}</Chip>)}</Group>
            </Chip.Group>
            {q.field === 'dates' && <TripDates start={dates.start_date} days={dates.days} onChange={(v) => setDates({ ...dates, ...v })} />}
            {q.field === 'people' && <People {...who} onChange={setWho} />}
            {q.field === 'budget' && <NumberInput mt="md" maw={280} label="Or type the total for everyone, in rupees" prefix="₹" thousandSeparator="," thousandsGroupStyle="lakh" min={1} step={1000} allowDecimal={false} value={money}
              onChange={(v) => { setMoney(v); setPicked({ ...picked, budget: null }) }} />}
            {q.any_city && <Autocomplete mt="md" label="Or type any city or country" data={cities.data ?? []} limit={8} value={typed} onChange={setTyped} />}
          </fieldset>
        </Card>
      ))}
      <Text size="sm">We assume anything you skip, and show you what we assumed.</Text>
      <Group>
        <Button size="md" color="marigold.5" autoContrast onClick={answer} loading={sending} disabled={needsPlace || unready}>Make my plan</Button>
        <Button size="md" variant="default" onClick={() => reply({ just_plan: true })} disabled={sending || needsPlace}>Just plan it for me</Button>
      </Group>
    </Stack>
  )
}

function Impossible({ choices, state, edit, reply, sending }) {
  return (
    <Stack>
      {choices.length > 0 ? (
        <Card title="Click one of these and it works">
          <Group>{choices.map((c, i) => <Button key={c.label} size="md" color={i ? undefined : 'marigold.5'} autoContrast variant={i ? 'default' : 'filled'} disabled={sending} onClick={() => reply({ patch: c.patch })}>{c.label}</Button>)}</Group>
        </Card>
      ) : <Card><Text>We tried fewer days, a cheaper hotel and a bigger budget, and none of them worked. Change your trip below.</Text></Card>}
      <ChangeTrip key={JSON.stringify(state.brief)} brief={state.brief} edit={edit} />
      <UpdateBar edit={edit} reply={reply} sending={sending} />
    </Stack>
  )
}

function Review({ state, edit, reply, sending, photos, plans, plan, setPicked }) {
  const { brief } = state
  const trip = plan?.trip ?? state.trip
  const total = trip.items.reduce((s, i) => s + i.cost, 0)
  return (
    <Stack>
      <KeepNote key={JSON.stringify(state.check)} check={state.check} tips={trip.tips} popup />
      <ChangeTrip key={JSON.stringify(brief)} brief={brief} edit={edit} total={total} />
      <PlanCards plans={plans} value={plan?.id} onChange={setPicked} />
      <LookUp names={plan?.names} />
      <Card title="What we assumed">
        <ul className="tags assumed">{Object.entries(brief.assumptions).map(([k, v]) => <li key={k}>{v}</li>)}</ul>
      </Card>
      <Glance overview={state.overview} />
      <div className="split">
        <Card title="Day by day"><Timeline items={trip.items} free={state.overview?.free_days} photos={photos.places} skip={{ has: (p) => edit.get('skip').includes(p), toggle: (p) => edit.flip('skip', p) }} /></Card>
        <Stack className="side">
          <Card className="panel tint"><Budget total={total} budget={trip.rules.budget} reserve={trip.reserve} /></Card>
          <Ways ways={trip.ways} />
          <Trust trust={plan?.trust ?? state.trust} />
          <Days items={trip.items} free={state.overview?.free_days} photos={photos.places} />
        </Stack>
      </div>
      <UpdateBar edit={edit} reply={reply} sending={sending} />
    </Stack>
  )
}

const HOTELS = [['1', 'Budget'], ['2', 'Mid-range'], ['3', 'Luxury']]
const PACES = [['relaxed', 'Relaxed'], ['packed', 'Packed']]
const NAMES = { travel_by: 'travel', hotel_level: 'hotel', days: 'days', people: 'people', children: 'children', elderly: 'elders', adults: 'at least one adult or elder', budget: 'budget', likes: 'what you like', pace: 'speed',
  origin: 'starting city', destinations: 'cities', start_date: 'first day', style: 'travel style', must_visit: 'must-see places', skip: 'removed places' }
const NEEDED = ['days', 'budget', 'origin', 'destinations', 'start_date']
const same = (a, b) => JSON.stringify([a].flat().toSorted()) === JSON.stringify([b].flat().toSorted())

// Every change waits here until "Update my plan". A new plan starts with no changes.
function useEdit(brief) {
  const key = JSON.stringify(brief)
  const [box, setBox] = useState({})
  const changes = (box.key === key && box.changes) || {}
  const banned = brief?.forbidden_modes ?? []
  const now = brief && { ...brief, likes: brief.likes ?? [], skip: brief.skip ?? [], travel_by: banned.length ? RIDES.map(([m]) => m).filter((m) => !banned.includes(m)) : [] }
  const get = (field) => (field in changes ? changes[field] : now[field])
  const set = (field, value) => {
    const { [field]: _, ...rest } = changes
    const kept = field === 'destinations' ? JSON.stringify(value) === JSON.stringify(now[field]) : same(value, now[field])
    setBox({ key, changes: kept ? rest : { ...rest, [field]: value } })
  }
  const flip = (field, item) => set(field, get(field).includes(item) ? get(field).filter((x) => x !== item) : [...get(field), item])
  const changed = Object.keys(changes)
  // Fields that belong together, such as people and children, change in one go.
  const setMany = (values) => setBox({ key, changes: Object.fromEntries(Object.entries({ ...changes, ...values }).filter(([f, v]) => !same(v, now[f]))) })
  return { get, set, setMany, flip, changes, changed, clear: () => setBox({}), missing: NEEDED.filter((f) => f in changes && !(Array.isArray(changes[f]) ? changes[f].length : changes[f]))
    .concat(now && !peopleOk({ people: get('people'), children: get('children'), elderly: get('elderly') }) ? ['adults'] : []) }
}

function Pick({ label, field, options, edit }) {
  return (
    <fieldset>
      <legend>{label}</legend>
      <Chip.Group value={String(edit.get(field))} onChange={(v) => edit.set(field, field === 'hotel_level' ? Number(v) : v)}>
        <Group gap="xs">{options.map(([v, text]) => <Chip key={v} value={v} size="md">{text}</Chip>)}</Group>
      </Chip.Group>
    </fieldset>
  )
}

function Stepper({ label, id, value, onChange, step = 1, min = 1, max, money, children }) {
  const words = money ? rupees(step) : step
  return (
    <div>
      <label htmlFor={id}>{label}</label>
      <Group gap="xs" wrap="nowrap">
        <Button variant="default" size="md" px="md" aria-label={`${label}: ${words} less`} disabled={!(value - step >= min)} onClick={() => onChange(value - step)}>−</Button>
        <NumberInput id={id} size="md" w={money ? 140 : 72} hideControls min={min} max={max} clampBehavior={money ? 'blur' : 'strict'} allowDecimal={false} allowNegative={false} allowLeadingZeros={false} value={value ?? ''} onFocus={(e) => e.currentTarget.select()} onChange={onChange}
          {...(money ? { prefix: '₹', thousandSeparator: ',', thousandsGroupStyle: 'lakh' } : { styles: { input: { textAlign: 'center' } } })} />
        <Button variant="default" size="md" px="md" aria-label={`${label}: ${words} more`} disabled={value >= max} onClick={() => onChange((value || 0) + step)}>+</Button>
      </Group>
      {children}
    </div>
  )
}

const MOST_PEOPLE = 20
const peopleOk = ({ people, children }) => people - children >= 1 && people <= MOST_PEOPLE

// Adults, children and elders each have a box. We add them up.
function People({ people, children, elderly, onChange }) {
  const count = { adults: people - children - elderly, children, elderly }
  const change = (kind) => (v) => { const c = { ...count, [kind]: Number(v) || 0 }; onChange({ people: c.adults + c.children + c.elderly, children: c.children, elderly: c.elderly }) }
  const box = (kind, label) => <Stepper id={kind} label={label} min={0} max={MOST_PEOPLE - people + count[kind]} value={count[kind]} onChange={change(kind)} />
  return (
    <div>
      <div className="steps">{box('adults', 'Adults')}{box('children', 'Children')}{box('elderly', 'Elders')}</div>
      <Text mt="xs" fw={600} role="status">{peopleOk({ people, children }) ? `Total: ${people} ${people === 1 ? 'person' : 'people'}` : 'Add at least one adult or elder.'}</Text>
    </div>
  )
}

// Everything a traveller may want to change, in one place, one tap each.
function ChangeTrip({ brief, edit, total }) {
  const places = useLoad('/places')
  const cities = useLoad('/cities')
  const ride = edit.get('travel_by')
  const setRide = (m) => { const next = ride.includes(m) ? ride.filter((x) => x !== m) : [...ride, m]; edit.set('travel_by', next.length === 3 ? [] : next) }
  const options = (places.data ?? []).filter((p) => edit.get('destinations').includes(p.city)).map((p) => ({ value: p.id, label: p.name }))
  const removed = edit.get('skip')
  const nameOf = (id) => places.data?.find((p) => p.id === id)?.name ?? 'this place'
  return (
    <Card title="Change your trip" className="panel change">
      <div className="choices">
        <fieldset>
          <legend>Travel by</legend>
          <Group gap="xs">
            <Chip size="md" checked={!ride.length} onChange={() => edit.set('travel_by', [])}>Best for me</Chip>
            {RIDES.map(([m, label]) => (
              <Chip key={m} size="md" checked={ride.includes(m)} onChange={() => setRide(m)}><Icon name={m} size={18} className="chip-icon" />{label}</Chip>
            ))}
          </Group>
        </fieldset>
        <Pick label="Hotel" field="hotel_level" options={HOTELS} edit={edit} />
        <TripDates start={edit.get('start_date')} days={edit.get('days')} onChange={edit.setMany} />
        <Stepper label="Budget for everyone" id="budget" money step={brief.budget >= 50000 ? 5000 : 1000} value={edit.get('budget')} onChange={(v) => edit.set('budget', v)}>
          {total > 0 && <Text size="sm" mt={4} className="num">This plan costs {rupees(total)}</Text>}
        </Stepper>
        <People people={edit.get('people')} children={edit.get('children')} elderly={edit.get('elderly')} onChange={edit.setMany} />
        <Pick label="Speed" field="pace" options={PACES} edit={edit} />
        <fieldset className="wide">
          <legend>You like</legend>
          <Group gap="xs">{TYPES.map((t) => <Chip key={t} size="md" checked={edit.get('likes').includes(t)} onChange={() => edit.flip('likes', t)}>{t[0].toUpperCase() + t.slice(1)}</Chip>)}</Group>
        </fieldset>
      </div>
      {removed.length > 0 && (
        <fieldset>
          <legend>Places you removed</legend>
          <Group gap="xs">{removed.map((id) => <Button key={id} variant="default" size="sm" onClick={() => edit.flip('skip', id)}>Put back {nameOf(id)}</Button>)}</Group>
        </fieldset>
      )}
      <details className="more">
        <summary>Change cities or must-see places</summary>
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          <Autocomplete label="Start from" data={cities.data ?? []} limit={8} value={edit.get('origin') ?? ''} onChange={(v) => edit.set('origin', v)} />
          <TagsInput label="Visit" description="Any city in the world. Press Enter after each one." data={cities.data ?? []} limit={8} maxTags={5} acceptValueOnBlur
            value={edit.get('destinations')} onChange={(v) => edit.set('destinations', v)} />
          <MultiSelect label="Must visit" searchable data={options} value={edit.get('must_visit').filter((m) => options.some((o) => o.value === m))} onChange={(v) => edit.set('must_visit', v)} />
          <Select label="If something goes wrong, protect" value={edit.get('style')} onChange={(v) => edit.set('style', v)} allowDeselect={false}
            data={[{ value: 'balanced', label: 'A bit of everything' }, { value: 'business', label: 'Arriving on time' }, { value: 'budget', label: 'The sights' }, { value: 'family', label: 'A good hotel, no late nights' }]} />
        </SimpleGrid>
        {places.error && <Alert color="red" mt="md">{places.error}</Alert>}
      </details>
    </Card>
  )
}

function UpdateBar({ edit, reply, sending }) {
  if (!edit.changed.length) return null
  const list = (fields) => new Intl.ListFormat('en').format(fields.map((f) => NAMES[f]))
  return (
    <div className="update" role="status">
      <p>{edit.missing.length ? `Please fill in: ${list(edit.missing)}` : `You changed: ${list(edit.changed)}`}</p>
      <Group gap="xs" wrap="nowrap">
        <Button size="md" variant="white" color="dark" disabled={sending} onClick={edit.clear}>Undo</Button>
        <Button size="md" color="marigold.5" autoContrast disabled={edit.missing.length > 0} loading={sending} onClick={() => reply({ patch: edit.changes })}>Update my plan</Button>
      </Group>
    </div>
  )
}
