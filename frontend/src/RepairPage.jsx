import { Accordion, Alert, Badge, Button, Group, Loader, SegmentedControl, SimpleGrid, Stack, Text, Title } from '@mantine/core'
import { useState } from 'react'
import { api, rupees, signed, useRun } from './api.js'
import { Card, changedIds, Loading, Log, Problem, Timeline } from './parts.jsx'

const DONE = {
  saved: ['teal', 'Your trip is updated', 'The new plan is saved, and the old one is in the history.'],
  previewed: ['teal', 'That was only a preview', 'Your real trip has not changed.'],
  stopped: ['gray', 'Repair stopped', 'Your trip has not changed.'],
  stale: ['orange', 'Your trip changed in the meantime', 'Nothing was saved. Open the trip and start the repair again.'],
  nothing_affected: ['teal', 'Nothing in your plan is affected', 'You do not need to change anything.'],
}
const CARE = { balanced: { activity: 5, hotel: 3, arrival: 4 }, visits: { activity: 10, hotel: 3, arrival: 4 },
  hotel: { activity: 5, hotel: 10, arrival: 4 }, time: { activity: 5, hotel: 3, arrival: 10 } }

export default function RepairPage({ id }) {
  const { run, error, reload } = useRun(id)
  const [failed, setFailed] = useState(null)
  const [sending, setSending] = useState(false)
  const [care, setCare] = useState(null)

  if (error && !run) return <Problem onRetry={reload}>{error}</Problem>
  if (!run) return <Loading label="Loading the repair" />
  const { state } = run
  const reply = async (body) => {
    setSending(true); setFailed(null)
    try { await api(`/repairs/${id}/reply`, body) } catch (e) { setFailed(e.message) }
    await reload(); setSending(false)
  }
  const waiting = run.waiting_for
  const weights = JSON.stringify(state.before?.weights, ['activity', 'hotel', 'arrival'])
  const style = state.before?.style ?? 'balanced'
  const cared = care ?? Object.keys(CARE).find((k) => JSON.stringify(CARE[k]) === weights) ?? 'mine'
  const option = waiting?.type === 'relax' ? null : state.valid?.[state.shown ?? 0]
  const done = !run.busy && DONE[state.status]
  const offers = Object.entries(state.offers ?? {}).flatMap(([agent, list]) => list.map((o) => ({ ...o, agent })))
  const winners = option?.offers.map((o) => o.offer_id) ?? []

  return (
    <Stack>
      <div>
        <Title order={1}>{run.kind === 'preview' ? 'What if: ' : ''}{state.event?.reason ?? 'Repairing your trip'}</Title>
        <Text component="a" href={`#/trip/${run.trip_id}`} c="teal.8">Back to the trip</Text>
      </div>
      {failed && <Problem>{failed}</Problem>}
      <div aria-live="polite">
        {run.busy && <Group><Loader size="sm" /><Text>Agents are looking for fixes</Text></Group>}
        {done && (
          <Alert color={done[0]} title={done[1]}>
            <Text size="sm">{done[2]}</Text>
            <Button component="a" href={`#/trip/${run.trip_id}`} size="xs" mt="sm">Open the trip</Button>
          </Alert>
        )}
        {run.stopped_midway && <Problem>This repair stopped before it finished. Restart the server to continue it.</Problem>}
      </div>

      {waiting?.type === 'approve_repair' && waiting.question && (
        <Card title="Which would you rather do?">
          <Text mb="sm">These two fixes are almost equally good, but each gives up something different.</Text>
          <Group>
            {waiting.question.choices.map((c) => (
              <Button key={c.option} variant="default" h="auto" py={8} styles={{ label: { whiteSpace: 'normal' } }} disabled={sending} onClick={() => reply({ action: 'choose', option: c.option })}>
                {sentence(c.gives_up)} ({rupees(c.cost)})
              </Button>
            ))}
          </Group>
        </Card>
      )}

      {waiting?.type === 'approve_repair' && option && (
        <Card title={!state.shown ? 'Best fix' : state.refused?.length ? `Next best fix (option ${state.shown + 1} of ${state.valid.length})` : 'The fix you chose'}>
          <Stack>
            <Stack gap={4}>
              {option.offers.filter((o) => o.changes.length).map((o) => <Text key={o.offer_id} fw={600}>{o.description}</Text>)}
              {!option.offers.some((o) => o.changes.length) && <Text fw={600}>Keep the plan as it is. Everything still fits.</Text>}
            </Stack>
            <Text>{why(option, state.shown === 0)}</Text>
            <Text className="num">New total {rupees(option.cost)} ({signed(option.cost_delta)})</Text>
            {option.warnings.filter((w) => w.startsWith('Uses')).map((w) => <Text key={w} size="sm" c="orange.9">{w}</Text>)}
            <Group>
              <Button onClick={() => reply({ action: 'accept', option: state.shown })} loading={sending}>{run.kind === 'preview' ? 'Finish the preview' : 'Accept this fix'}</Button>
              <Button variant="default" disabled={sending} onClick={() => reply({ action: 'reject', option: state.shown })}>Reject, show another</Button>
              <Button variant="subtle" color="dark" disabled={sending} onClick={() => reply({ action: 'stop' })}>Keep my old plan</Button>
            </Group>
            <div>
              <Text size="sm" fw={600} id="care" mb={4}>What matters most to you?</Text>
              <SegmentedControl aria-labelledby="care" value={cared} disabled={sending} orientation="horizontal" fullWidth
                onChange={(v) => { setCare(v); reply(v === 'mine' ? { action: 'weights', id: style } : { action: 'weights', weights: CARE[v] }) }}
                data={[style === 'balanced' ? { value: 'balanced', label: 'Balanced' } : { value: 'mine', label: `${style[0].toUpperCase()}${style.slice(1)}` }, { value: 'visits', label: 'Visits' }, { value: 'hotel', label: 'Hotel' }, { value: 'time', label: 'Time' }]} />
            </div>
          </Stack>
        </Card>
      )}

      {waiting?.type === 'relax' && (
        <Card title="Nothing fits your rules">
          {state.diagnosis ? <Diagnosis d={state.diagnosis} feedback={state.feedback} /> : <Text mb="sm">You have seen every option we found.</Text>}
          <Text fw={600} mb="xs">What can we loosen?</Text>
          <Group>
            {waiting.options.map((o) => <Button key={o.id} variant="default" h="auto" py={8} styles={{ label: { whiteSpace: 'normal' } }} disabled={sending} onClick={() => reply({ action: 'relax', id: o.id })}>{o.label}</Button>)}
            <Button variant="subtle" color="dark" disabled={sending} onClick={() => reply({ action: 'stop' })}>Stop here</Button>
          </Group>
        </Card>
      )}

      {offers.length > 0 && (
        <Card title="Offers from the agents">
          <ul className="stops">
            {offers.map((o) => {
              const won = winners.includes(o.offer_id)
              return (
                <li key={o.agent + o.offer_id} className={`stop ${won ? 'changed' : ''}`}>
                  <Text size="sm" tt="capitalize">{o.agent}</Text>
                  <Text size="sm">{o.description}{won && <Text span inherit fw={600}> (in this fix)</Text>}{['estimated', 'simulated'].includes(o.source) && <Badge ml={6} size="xs" variant="default" tt="capitalize">{o.source}</Badge>}</Text>
                  <Text size="sm" className="num cost" ta="right">{signed(o.cost_delta)}</Text>
                </li>
              )
            })}
          </ul>
        </Card>
      )}

      {state.before && (
        <SimpleGrid cols={{ base: 1, sm: option ? 2 : 1 }}>
          <Card title="Old plan"><Timeline items={state.before.items} hit={state.hit} linked={state.affected} /></Card>
          {option && <Card title="New plan"><Timeline items={option.trip.items} changed={changedIds(state.before.items, option.trip.items)} /></Card>}
        </SimpleGrid>
      )}
      <Accordion variant="contained">
        <Accordion.Item value="log"><Accordion.Control>What each agent did</Accordion.Control><Accordion.Panel><Log entries={state.log ?? []} /></Accordion.Panel></Accordion.Item>
      </Accordion>
    </Stack>
  )
}

const sentence = (parts) => { const s = parts.join(' and ') || 'keep everything'; return s[0].toUpperCase() + s.slice(1) }

function Diagnosis({ d, feedback }) {
  return (
    <Stack gap="xs" mb="md">
      {d.budget_gap
        ? <Text>You are <Text span fw={650}>{rupees(d.budget_gap)}</Text> short. With that much more, this fix works: {d.with.join(', ')}.</Text>
        : <Text>More money alone would not fix this. {feedback?.length > 0 && `The closest try failed because: ${feedback.map((f) => f.message).join('; ')}.`}</Text>}
      {d.broken.length > 0 && <Text size="sm" c="gray.7">We tried {d.tried} combinations. What got in the way: {d.broken.map((b) => `${b.rule.toLowerCase()} (${b.times})`).join(', ')}.</Text>}
    </Stack>
  )
}

function why({ loss }, best) {
  const parts = []
  if (loss.activity_value_lost > 0) parts.push(`gives up ${Math.round(100 * loss.activity_value_lost)}% of your visits by value`)
  if (loss.hotel_levels_dropped > 0) parts.push('moves you to a simpler hotel')
  if (loss.arrival_delay_hours > 0) parts.push(`gets you there ${loss.arrival_delay_hours.toFixed(1).replace('.0', '')} hours later`)
  return parts.length ? `${best ? 'You lose the least with this one. It' : 'This one'} ${parts.join(', and ')}.` : 'You lose nothing: every visit, your hotel and your arrival time are kept.'
}
