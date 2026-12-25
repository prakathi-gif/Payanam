import { Alert, Badge, Button, Group, Paper, Progress, Skeleton, Stack, Text, Title } from '@mantine/core'
import { clock, dayName, rupees, shortDay } from './api.js'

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
    <Paper withBorder p={{ base: 'md', sm: 'lg' }} component="section" {...rest}>
      {title && <Title order={2} size="h4" mb="sm">{title}</Title>}
      {children}
    </Paper>
  )
}

export function Budget({ total, budget, reserve }) {
  const over = total > budget
  return (
    <Stack gap={6}>
      <Group justify="space-between" align="baseline">
        <Text className="num"><Text span fw={650} size="xl">{rupees(total)}</Text> of {rupees(budget)}</Text>
        <Text size="sm" className="num" c={over ? 'red.8' : 'gray.7'}>
          {over ? `${rupees(total - budget)} over` : `${rupees(budget - total)} left`}
        </Text>
      </Group>
      <Progress value={Math.min(100, (100 * total) / budget)} color={over ? 'red' : 'teal'} size="md" aria-label="Share of the budget used" />
      {reserve > 0 && <Text size="xs" c="gray.7">Aim to keep {rupees(reserve)} in reserve for surprises.</Text>}
    </Stack>
  )
}

const GONE = { dropped: 'Skipped', missed: 'Missed', cancelled: 'Cancelled', at_risk: 'At risk', delayed: 'Late' }

function describe(item) {
  if (item.type === 'transport') return `${item.from_city} to ${item.city}`
  if (item.type === 'hotel') return `Check in from ${clock(item.start)}, check out by ${clock(item.end)} on ${shortDay(item.end)}`
  return item.city
}

export function Timeline({ items, changed = [], hit = [], linked = [] }) {
  const days = Object.groupBy([...items].sort((a, b) => a.start.localeCompare(b.start)), (i) => i.start.slice(0, 10))
  return (
    <Stack gap="lg">
      {Object.entries(days).map(([day, stops]) => (
        <div key={day}>
          <Title order={3} size="h5">{dayName(day)}</Title>
          <ul className="stops">
            {stops.map((item) => {
              const gone = !['planned', 'delayed'].includes(item.status)
              const nextDay = item.end.slice(0, 10) !== item.start.slice(0, 10)
              return (
                <li key={item.id} className={`stop ${gone ? 'gone' : ''} ${changed.includes(item.id) ? 'changed' : ''} ${hit.includes(item.id) ? 'hit' : ''}`}>
                  <Text size="sm" className="num">
                    {clock(item.start)}{item.type !== 'hotel' && <><br />{clock(item.end)}{nextDay && ` (${shortDay(item.end)})`}</>}
                  </Text>
                  <div>
                    <Text className="name" fw={550}>{item.name}</Text>
                    <Text size="sm" c="gray.7">{describe(item)}</Text>
                    <Group gap={6} mt={4}>
                      {item.source === 'simulated' && <Badge size="sm" variant="default" tt="none">Simulated</Badge>}
                      {GONE[item.status] && <Badge size="sm" color="red" variant="light" tt="none">{GONE[item.status]}</Badge>}
                      {changed.includes(item.id) && <Badge size="sm" variant="light" tt="none">Changed</Badge>}
                      {hit.includes(item.id) && <Badge size="sm" color="red" variant="light" tt="none">Affected</Badge>}
                      {linked.includes(item.id) && !hit.includes(item.id) && <Badge size="sm" variant="default" tt="none">Depends on it</Badge>}
                    </Group>
                  </div>
                  <Text size="sm" className="num cost" ta="right">{item.cost ? rupees(item.cost) : ''}</Text>
                </li>
              )
            })}
          </ul>
        </div>
      ))}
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
