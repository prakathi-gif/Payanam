import { Anchor, Button, Group, Stack, Text, Textarea, Title } from '@mantine/core'
import { useState } from 'react'
import { api, go, rupees, shortDay, useLoad } from './api.js'
import { Card, Loading, Problem } from './parts.jsx'

const EXAMPLES = ['Chennai to Paris for 5 days, 2 people', 'Madurai to Singapore, 4 days, 2 people, budget 150,000', 'Coimbatore to Madurai with a budget of 15,000']

export default function RequestPage() {
  const [text, setText] = useState(() => localStorage.getItem('draft') ?? '')
  const [error, setError] = useState(null)
  const [sending, setSending] = useState(false)
  const trips = useLoad('/trips')

  const write = (value) => { setText(value); localStorage.setItem('draft', value); setError(null) }
  const plan = async (e) => {
    e.preventDefault()
    if (!text.trim()) { setError('Tell us where you want to go.'); return }
    setSending(true)
    try {
      const { id } = await api('/plans', { text })
      localStorage.removeItem('draft')
      go(`/plan/${id}`)
    } catch (e2) { setError(e2.message); setSending(false) }
  }

  return (
    <Stack gap="xl">
      <form onSubmit={plan} noValidate>
        <Stack>
          <Title order={1}>Where do you want to go?</Title>
          <Text c="gray.7" maw="60ch">Payanam plans trips of up to 10 days between cities anywhere in the world, then repairs the plan when something goes wrong. It never books anything.</Text>
          <Textarea label="Your trip" description="Say it in your own words. We ask about anything important you leave out."
            autosize minRows={3} maxLength={1000} value={text} error={error} onChange={(e) => write(e.currentTarget.value)} />
          <Group>
            <Button type="submit" loading={sending}>Plan my trip</Button>
          </Group>
          <Group gap="xs">
            <Text size="sm" c="gray.7">Try:</Text>
            {EXAMPLES.map((x) => <Button key={x} size="xs" variant="default" h="auto" py={6} styles={{ label: { whiteSpace: 'normal' } }} onClick={() => write(x)}>{x}</Button>)}
          </Group>
        </Stack>
      </form>

      <Card title="Your trips">
        {trips.error && <Problem onRetry={trips.reload}>{trips.error}</Problem>}
        {!trips.data && !trips.error && <Loading label="Loading your trips" />}
        {trips.data?.length === 0 && <Text c="gray.7">No trips yet. Trips you approve appear here.</Text>}
        <Stack gap="xs">
          {trips.data?.map((t) => (
            <Group key={t.id} justify="space-between" wrap="nowrap">
              <div>
                <Anchor href={`#/trip/${t.id}`} fw={550}>{t.cities.join(', ') || t.request}</Anchor>
                <Text size="sm" c="gray.7">{shortDay(t.start)}{t.version > 1 && `, repaired ${t.version - 1} time${t.version > 2 ? 's' : ''}`}</Text>
              </div>
              <Text className="num" size="sm">{rupees(t.total)}</Text>
            </Group>
          ))}
        </Stack>
      </Card>
    </Stack>
  )
}
