import { Alert, Badge, Button, Group, Paper, Progress, Skeleton, Stack, Text, Title } from '@mantine/core'
import { useState } from 'react'
import { api, askedFor, clock, dayName, go, rupees, shortDay } from './api.js'
import { citiesOf, Icon, Photo, useFamous } from './photos.jsx'

// The trip is gone from the server. Say why, and offer the way back.
function Lost() {
  const text = askedFor(window.location.hash.split('/')[2])
  const [state, setState] = useState({})
  const again = async () => {
    setState({ busy: true })
    try { go(`/plan/${(await api('/plans', { text })).id}`) } catch (e) { setState({ error: e.message }) }
  }
  return (
    <Alert color="marigold" role="alert" title="This trip is no longer saved">
      <Text>{'You did nothing wrong. This free website clears its trips when it restarts or gets an update. '}{text ? 'We still have your request, so you can plan it again.' : 'Please plan it again from the start page.'}</Text>
      {text && <Text mt="xs" fw={600}>“{text}”</Text>}
      <Group mt="md">
        {text ? <Button color="marigold.5" autoContrast loading={state.busy} onClick={again}>Plan this trip again</Button>
          : <Button color="marigold.5" autoContrast component="a" href="#/">Go to the start page</Button>}
      </Group>
      {state.error && <Text mt="sm" size="sm">{state.error}</Text>}
    </Alert>
  )
}

export function Problem({ children, onRetry }) {
  if (/could not find that (trip|run)/.test(children)) return <Lost />
  return (
    <Alert color="red" role="alert" title="Something needs your attention">
      <Text size="sm">{children}</Text>
      {onRetry && <Button mt="sm" size="xs" variant="default" onClick={onRetry}>Try again</Button>}
    </Alert>
  )
}

export function Loading({ label = 'Loading' }) {
  return (
    <Stack role="status" aria-label={label}>
      <Skeleton height={28} width="50%" /><Skeleton height={120} /><Skeleton height={120} />
    </Stack>
  )
}

export function Card({ title, children, ...rest }) {
  return (
    <Paper className="panel" p={{ base: 'md', sm: 'lg' }} component="section" {...rest}>
      {title && <Title order={2} size="h3" mb="sm">{title}</Title>}
      {children}
    </Paper>
  )
}

export function Budget({ total, budget, reserve }) {
  const over = total > budget
  return (
    <Stack gap={6}>
      <Group justify="space-between" align="baseline">
        <Text className="num"><Text span fz={30} fw={800} ff="heading" lh={1.1}>{rupees(total)}</Text> of {rupees(budget)}</Text>
        <Text size="sm" className="num" fw={600} c={over ? 'red.2' : 'marigold.3'}>
          {over ? `${rupees(total - budget)} over` : `${rupees(budget - total)} left`}
        </Text>
      </Group>
      <Progress value={Math.min(100, (100 * total) / budget)} color={over ? 'red.5' : 'marigold.5'} size="lg" radius="xl" bg="rgb(255 255 255 / .2)" aria-label="Share of the budget used" />
      {reserve > 0 && <Text size="sm">Aim to keep {rupees(reserve)} in reserve for surprises.</Text>}
    </Stack>
  )
}

const hours = (m) => [[Math.floor(m / 60), 'hour'], [m % 60, 'minute']].filter(([n]) => n).map(([n, w]) => plural(n, w)).join(' ')

export function Ways({ ways }) {
  if (!ways?.length) return null
  const legs = Object.entries(Object.groupBy(ways, (w) => `${w.from_city} to ${w.to_city}`))
  return (
    <Card title="Ways to get there">
      <Stack gap="md">
        {legs.map(([leg, options]) => (
          <div key={leg}>
            <Title order={3} size="h5" mb={4}>{leg}</Title>
            <ul className="ways">
              {options.map((o) => (
                <li key={o.mode + o.airports.join()}>
                  <span><b>{o.mode === 'bus' ? 'By road' : o.mode === 'train' ? 'By train' : o.via.length ? `Via ${o.via.join(' and ')}` : 'Direct flight'}</b>{hours(o.minutes)}</span>
                  <span className="num"><b>{rupees(o.price_low)}</b>to {rupees(o.price_high)}</span>
                </li>
              ))}
            </ul>
          </div>
        ))}
        <Text size="xs" c="#3c5564">Estimates for one person, one way.</Text>
      </Stack>
    </Card>
  )
}

export function Trust({ trust }) {
  if (!trust?.rows.length) return null
  return (
    <Card title="How sure is this plan?">
      <Stack gap="xs">
        <ul className="ways">
          {trust.rows.map((r) => (
            <li key={r.part + r.label}><span><b>{r.part}</b>{r.label}</span>{r.cost > 0 && <span className="num"><b>{rupees(r.cost)}</b></span>}</li>
          ))}
        </ul>
        {[...new Set(trust.rows.map((r) => r.why))].map((w) => <Text key={w} size="sm" c="#3c5564">{w}.</Text>)}
        <Text size="sm">{trust.live_share ? `${trust.live_share}% of the travel and hotel cost is a live price.` : 'None of the prices are live, so check them before you decide.'}</Text>
      </Stack>
    </Card>
  )
}

const GONE = { dropped: 'Skipped', missed: 'Missed', cancelled: 'Cancelled', at_risk: 'At risk', delayed: 'Late' }

function describe(item) {
  if (item.type === 'hotel') return `Check out by ${clock(item.end)} on ${shortDay(item.end)}${item.price_note ? `. ${item.price_note}` : ''}`
  return item.city
}

const PASS_LINE = { flight: '', train: 'flat', bus: 'flat' }

function Marks({ item, changed, hit, linked }) {
  return (
    <Group gap={6} mt={4}>
      {item.source === 'simulated' && <Badge size="sm" variant="default" tt="none">Simulated</Badge>}
      {item.source === 'estimated' && <Badge size="sm" variant="default" tt="none">Estimated</Badge>}
      {GONE[item.status] && <Badge size="sm" color="red" variant="white" tt="none">{GONE[item.status]}</Badge>}
      {changed && <Badge size="sm" color="marigold.5" autoContrast tt="none">Changed</Badge>}
      {hit && <Badge size="sm" color="red" variant="white" tt="none">Affected</Badge>}
      {linked && !hit && <Badge size="sm" variant="default" tt="none">Depends on it</Badge>}
    </Group>
  )
}

function Pass({ item, look, marks }) {
  const nextDay = item.end.slice(0, 10) !== item.start.slice(0, 10)
  const end = (city, time, word) => <div className="end"><strong>{city}</strong><span className="num"><b>{clock(time)}</b> {word}</span></div>
  return (
    <li className={`stop pass ${look}`}>
      <div className="main">
        <div className="name">{item.name}</div>
        <div className="route">
          {end(item.from_city, item.start, 'leave')}
          <div className="line"><Icon name={item.mode} className={PASS_LINE[item.mode]} /></div>
          {end(item.city, item.end, nextDay ? `arrive, ${shortDay(item.end)}` : 'arrive')}
        </div>
        {item.via?.length > 0 && <Text size="sm" fw={600}>Change planes in {item.via.join(' and ')}</Text>}
        {item.cabin && <Text size="sm" fw={600}>{item.cabin}</Text>}
        {item.source === 'estimated' && <Text size="sm">Door to door. Example times, local to each city</Text>}
        {marks}
      </div>
      {item.cost > 0 && <div className="stub"><b className="num cost">{rupees(item.cost)}</b></div>}
    </li>
  )
}

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`

export function Glance({ overview }) {
  if (!overview?.stops.length) return null
  const free = overview.free_days.length
  return (
    <Card title="Your route">
      <ol className="route-list">
        {overview.stops.map((s) => (
          <li key={s.city + s.arrive}><b>{s.city}</b><span className="num">{plural(s.nights, 'night')}</span><span>{shortDay(s.arrive)} to {shortDay(s.leave)}</span></li>
        ))}
      </ol>
      <Text mt="sm">{plural(overview.travel_days, 'travel day')} and {plural(overview.stay_days, 'full day')} to explore.{free > 0 && ` ${free} of them ${free === 1 ? 'has' : 'have'} nothing planned, so you can rest or add your own ideas.`}</Text>
    </Card>
  )
}

const FOOD = 'M18.06 22.99h1.66c.84 0 1.53-.64 1.63-1.46L23 5.05h-5V1h-1.97v4.05h-4.97l.3 2.34c1.71.47 3.31 1.32 4.27 2.26 1.44 1.42 2.43 2.89 2.43 5.29v8.05zM1 21.99V21h15.03v.99c0 .55-.45 1-1.01 1H2.01c-.56 0-1.01-.45-1.01-1zm15.03-7c0-8-15.03-8-15.03 0h15.03zM1.02 17h15v2h-15z'
const BAG = 'M18 6h-2c0-2.21-1.79-4-4-4S8 3.79 8 6H6c-1.1 0-2 .9-2 2v12c0 1.1.9 2 2 2h12c1.1 0 2-.9 2-2V8c0-1.1-.9-2-2-2zm-6-2c1.1 0 2 .9 2 2h-4c0-1.1.9-2 2-2z'
const Small = ({ d }) => <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d={d} /></svg>

// One short line beside a visit: what makes the place special, or else something to eat or buy in its city.
const SPECIAL = /\b(largest|oldest|tallest|longest|only|famous for|best known|World Heritage)\b/
const special = (fact) => fact && fact.text.length <= 65 && SPECIAL.test(fact.text)

function Famous({ fact, idea, n }) {
  // When a long stay has used up the list, the place still gets its fact or a simple tip.
  if (special(fact) || (!idea && fact)) return <p className="famous"><span><i>{fact.text}</i> <a href={fact.page} target="_blank" rel="noreferrer">Wikipedia</a></span></p>
  const tip = idea ?? (n % 2 ? { buy: 'a small souvenir' } : { eat: 'a local dish nearby' })
  return <p className="famous"><Small d={tip.buy ? BAG : FOOD} /><span>{tip.buy ? 'Buy' : 'Try'} <b>{tip.buy ?? tip.eat}</b></span></p>
}

// Food and shopping take turns.
const ideasOf = ({ eat, buy }) => eat.flatMap((e, i) => [{ eat: e }, ...(buy[i] ? [{ buy: buy[i] }] : [])])

// The trip as a list of [day, stops], with the day number of each date.
function byDay(items, free = []) {
  // A hotel opens in the afternoon, but the traveller may get there later.
  const shown = (i) => items.filter((r) => i.type === 'hotel' && i.depends_on.includes(r.id) && ['planned', 'delayed'].includes(r.status) && r.end > i.start).at(0)?.end ?? i.start
  const utc = (i) => Date.parse(`${shown(i)}Z`) - (i.start_offset ?? 330) * 60000 + (i.type === 'hotel' ? 1 : 0)
  const days = Object.groupBy([...items].sort((a, b) => utc(a) - utc(b)), (i) => shown(i).slice(0, 10))
  for (const day of free) days[day] ??= []
  const all = Object.entries(days).sort(([a], [b]) => a.localeCompare(b))
  const first = Date.parse(all[0][0])
  const number = (day) => Math.round((Date.parse(day) - first) / 86400000) + 1
  return { all, number, shown, utc }
}

const goTo = (day) => {
  const to = document.getElementById(`day-${day}`)
  const week = to.closest('details')
  if (week) week.open = true
  to.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' })
}

// Fills the side of the page with one photo a day. It stays in view, and a click goes to that day.
export function Days({ items, free, photos = {} }) {
  const { all, number } = byDay(items.filter((i) => ['planned', 'delayed'].includes(i.status)), free)
  return (
    <section className="days panel" style={{ '--n': all.length }}>
      <h2>Your days</h2>
      <ul>
        {all.map(([day, stops]) => {
          const visits = stops.filter((i) => i.type === 'activity')
          const ride = stops.find((i) => i.type === 'transport')
          return (
            <li key={day}>
              <button type="button" onClick={() => goTo(day)}>
                <Photo photo={visits.map((i) => photos[i.place_id]).find(Boolean)} width={500} />
                <span><b>Day {number(day)}</b> {shortDay(day)}</span>
                <span className="what">{visits.length ? `${visits[0].name}${visits.length > 1 ? ` and ${visits.length - 1} more` : ''}` : ride?.name ?? (stops.length ? stops[0].name : 'Free day')}</span>
              </button>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

export function Timeline({ items, changed = [], hit = [], linked = [], free = [], photos = {}, compact, skip }) {
  const { all, number, shown, utc } = byDay(items, free)
  const facts = useFamous(compact ? [] : citiesOf(items))
  // Each visit gets the next idea of its city, and no idea is shown twice.
  const turn = {}
  const seen = {}
  for (const i of [...items].sort((a, b) => utc(a) - utc(b))) if (i.type === 'activity' && ['planned', 'delayed'].includes(i.status) && !special(facts[i.city]?.places[i.place_id])) turn[i.id] = seen[i.city] = (seen[i.city] ?? -1) + 1
  const show = ([day, stops]) => (
        <div key={day} id={compact ? undefined : `day-${day}`} className="one-day">
          <div className="day"><i>Day {number(day)}</i><h3>{dayName(day)}</h3></div>
          {stops.length === 0 && <Text c="#3c5564">Free day to rest, shop or explore on your own.</Text>}
          <ul className="stops">
            {stops.map((item) => {
              const removed = skip?.has(item.place_id)
              const gone = removed || !['planned', 'delayed'].includes(item.status)
              const look = `${gone ? 'gone' : ''} ${changed.includes(item.id) ? 'changed' : ''} ${hit.includes(item.id) ? 'hit' : ''}`
              const marks = <Marks item={item} changed={changed.includes(item.id)} hit={hit.includes(item.id)} linked={linked.includes(item.id)} />
              if (item.type === 'transport') return <Pass key={item.id} item={item} look={look} marks={marks} />
              return (
                <li key={item.id} className={`stop ${look}`}>
                  <div className={`tile ${item.type}`}><Icon name={item.type === 'hotel' ? 'hotel' : 'place'} size={28} /><Photo photo={photos[item.place_id]} /></div>
                  <div>
                    <div className="name">{item.name}</div>
                    <div className="when num">{item.type === 'hotel' ? `Check in at ${clock(shown(item))}` : `${clock(item.start)} to ${clock(item.end)}`}</div>
                    <Text size="sm" className="num">{describe(item)}</Text>
                    {marks}
                    {skip && item.type === 'activity' && <button type="button" className="swap" aria-label={`${removed ? 'Keep' : 'Remove'} ${item.name}`} onClick={() => skip.toggle(item.place_id)}>{removed ? 'Keep it' : 'Remove'}</button>}
                  </div>
                  {item.type === 'activity' && !compact && !gone && facts[item.city] && <Famous fact={facts[item.city].places[item.place_id]} idea={ideasOf(facts[item.city])[turn[item.id]]} n={turn[item.id]} />}
                  <Text className="num cost" fw={500} ta="right">{item.cost ? rupees(item.cost) : ''}</Text>
                </li>
              )
            })}
          </ul>
        </div>
  )
  const look = compact ? 'compact' : undefined
  if (number(all.at(-1)[0]) <= 16) return <Stack gap="xl" className={look}>{all.map(show)}</Stack>

  // A long trip opens one week at a time.
  const weeks = Object.entries(Object.groupBy(all, ([day]) => Math.ceil(number(day) / 7)))
  const marked = (week) => week.some(([, stops]) => stops.some((i) => changed.includes(i.id) || hit.includes(i.id)))
  return (
    <Stack gap="sm" className={look}>
      {weeks.map(([n, week], i) => {
        const cities = [...new Set(week.flatMap(([, stops]) => stops.filter((x) => x.type === 'activity').map((x) => x.city)))]
        return (
          <details key={n} className="week" open={weeks.some(([, w]) => marked(w)) ? marked(week) : i === 0}>
            <summary><b>Week {n}</b> {shortDay(week[0][0])} to {shortDay(week.at(-1)[0])}{cities.length > 0 && `, ${cities.join(' and ')}`}</summary>
            <Stack gap="xl" pt="md">{week.map(show)}</Stack>
          </details>
        )
      })}
    </Stack>
  )
}

const WHO = { request: 'Request', transport: 'Transport agent', hotel: 'Hotel agent', itinerary: 'Itinerary agent', supervisor: 'Supervisor',
  coordinator: 'Coordinator', verifier: 'Verifier', graph: 'Dependency check', disruption: 'Disruption agent', you: 'You' }

export function Log({ entries }) {
  return (
    <ul className="log">
      {entries.map((e, i) => (
        <li key={i}><Text size="sm"><Text span fw={600}>{WHO[e.who] ?? e.who}:</Text> {e.text}</Text></li>
      ))}
    </ul>
  )
}

export function changedIds(before, after) {
  const key = (i) => [i.start, i.end, i.name, i.status, i.service_id, i.cost].join('|')
  const old = Object.fromEntries(before.map((i) => [i.id, key(i)]))
  return after.filter((i) => old[i.id] !== key(i)).map((i) => i.id)
}
