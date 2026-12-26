import { Alert, Badge, Button, Group, List, Paper, Progress, Skeleton, Stack, Text, Title } from '@mantine/core'
import { clock, dayName, rupees, shortDay } from './api.js'
import { Credit, Icon, Photo } from './photos.jsx'

export function Problem({ children, onRetry }) {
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

const hours = (m) => `${Math.floor(m / 60)} h ${m % 60} min`

export function Ways({ ways }) {
  if (!ways?.length) return null
  const legs = Object.entries(Object.groupBy(ways, (w) => `${w.from_city} to ${w.to_city}`))
  return (
    <Card title="Ways to get there">
      <Stack gap="md">
        {legs.map(([leg, options]) => (
          <div key={leg}>
            <Title order={3} size="h5" mb={4}>{leg}</Title>
            {options.some((o) => o.mode === 'flight') && !options.some((o) => o.mode === 'flight' && !o.via.length) && <Text size="sm" mb={4}>We know no direct flight, so these change planes.</Text>}
            <Stack gap={6}>
              {options.map((o) => (
                <Group key={o.mode + o.airports.join()} justify="space-between" gap="xs">
                  <Text size="sm"><Text span fw={600}>{o.mode === 'bus' ? 'By road' : o.via.length ? `Via ${o.via.join(' and ')}` : 'Direct flight'}</Text>{o.airports.length > 0 && ` (${o.airports.join(' to ')})`}, about {hours(o.minutes)}</Text>
                  <Text size="sm" className="num">{rupees(o.price_low)} to {rupees(o.price_high)}</Text>
                </Group>
              ))}
            </Stack>
          </div>
        ))}
        <Text size="xs" c="#3c5564">Estimated price for one person, one way. Payanam does not book anything.</Text>
      </Stack>
    </Card>
  )
}

export function Trust({ trust }) {
  if (!trust?.rows.length) return null
  return (
    <Card title="How sure is this plan?">
      <Stack gap="xs">
        {trust.rows.map((r) => (
          <div key={r.part + r.label}>
            <Group gap="xs"><Text size="sm" fw={600}>{r.part}</Text><Badge size="sm" variant="default" tt="none">{r.label}</Badge>{r.cost > 0 && <Text size="sm" className="num">{rupees(r.cost)}</Text>}</Group>
            <Text size="sm" c="#3c5564">{r.why}</Text>
          </div>
        ))}
        <Text size="sm">{trust.live_share ? `${trust.live_share}% of the travel and hotel cost is a live price.` : 'None of the prices are live, so check them before you decide.'}</Text>
      </Stack>
    </Card>
  )
}

export function Tips({ tips }) {
  if (!tips?.length) return null
  return <Card title="Before you go"><List size="sm">{tips.map((t) => <List.Item key={t}>{t}</List.Item>)}</List></Card>
}

const GONE = { dropped: 'Skipped', missed: 'Missed', cancelled: 'Cancelled', at_risk: 'At risk', delayed: 'Late' }

function describe(item) {
  if (item.type === 'hotel') return `check out by ${clock(item.end)} on ${shortDay(item.end)}${item.price_note ? `. ${item.price_note}` : ''}`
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
  const codes = item.airports ?? []
  const nextDay = item.end.slice(0, 10) !== item.start.slice(0, 10)
  const end = (code, city) => <div className={`code ${code ? '' : 'long'}`}>{code ? <>{code}<small>{city}</small></> : city}</div>
  const stops = codes.slice(1, -1)
  return (
    <li className={`stop pass ${look}`}>
      <div className="main">
        <div className="name">{item.name}</div>
        <div className="route">
          {end(codes[0], item.from_city)}
          <div className="line"><Icon name={item.mode} className={PASS_LINE[item.mode]} />{stops.length > 0 && <span>{stops.join(', ')}</span>}</div>
          {end(codes.at(-1), item.city)}
        </div>
        {item.source === 'estimated' && <Text size="sm">Door to door. Example times, local to each city</Text>}
        {marks}
      </div>
      <div className="stub">
        <span className="num"><b>{clock(item.start)}</b> leave</span>
        <span className="num"><b>{clock(item.end)}</b> arrive{nextDay && <><br />{shortDay(item.end)}</>}</span>
        {item.cost > 0 && <span className="num cost">{rupees(item.cost)}</span>}
      </div>
    </li>
  )
}

export function Timeline({ items, changed = [], hit = [], linked = [], photos = {}, compact }) {
  // A hotel opens in the afternoon, but the traveller may get there later.
  const shown = (i) => items.filter((r) => i.type === 'hotel' && i.depends_on.includes(r.id) && ['planned', 'delayed'].includes(r.status) && r.end > i.start).at(0)?.end ?? i.start
  const utc = (i) => Date.parse(`${shown(i)}Z`) - (i.start_offset ?? 330) * 60000 + (i.type === 'hotel' ? 1 : 0)
  const days = Object.groupBy([...items].sort((a, b) => utc(a) - utc(b)), (i) => shown(i).slice(0, 10))
  const first = Date.parse(Object.keys(days)[0])
  const credited = items.filter((i) => photos[i.place_id])
  return (
    <Stack gap="xl" className={compact ? 'compact' : undefined}>
      {Object.entries(days).map(([day, stops]) => (
        <div key={day}>
          <div className="day"><i>Day {Math.round((Date.parse(day) - first) / 86400000) + 1}</i><h3>{dayName(day)}</h3></div>
          <ul className="stops">
            {stops.map((item) => {
              const gone = !['planned', 'delayed'].includes(item.status)
              const look = `${gone ? 'gone' : ''} ${changed.includes(item.id) ? 'changed' : ''} ${hit.includes(item.id) ? 'hit' : ''}`
              const marks = <Marks item={item} changed={changed.includes(item.id)} hit={hit.includes(item.id)} linked={linked.includes(item.id)} />
              if (item.type === 'transport') return <Pass key={item.id} item={item} look={look} marks={marks} />
              return (
                <li key={item.id} className={`stop ${look}`}>
                  <div className={`tile ${item.type}`}><Icon name={item.type === 'hotel' ? 'hotel' : 'place'} size={28} /><Photo photo={photos[item.place_id]} /></div>
                  <div>
                    <div className="name">{item.name}</div>
                    <Text size="sm" className="num">{item.type === 'hotel' ? `Check in at ${clock(shown(item))}` : `${clock(item.start)} to ${clock(item.end)}`}, {describe(item)}</Text>
                    {marks}
                  </div>
                  <Text className="num cost" fw={500} ta="right">{item.cost ? rupees(item.cost) : ''}</Text>
                </li>
              )
            })}
          </ul>
        </div>
      ))}
      {credited.length > 0 && (
        <details className="credits">
          <summary>Photo credits</summary>
          <ul>{credited.map((i) => <li key={i.id}>{i.name}: <Credit photo={photos[i.place_id]} /></li>)}</ul>
        </details>
      )}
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
