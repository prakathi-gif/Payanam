import { Button, Container, Text, Textarea } from '@mantine/core'
import { useRef, useState } from 'react'
import { api, go, rupees, shortDay, useLoad } from './api.js'
import ideas from './ideas.json'
import { Card, Loading, Problem } from './parts.jsx'
import { Credit, Hero, Photo, usePhotos } from './photos.jsx'

export default function RequestPage() {
  const [text, setText] = useState(() => localStorage.getItem('draft') ?? '')
  const [error, setError] = useState(null)
  const [sending, setSending] = useState(false)
  const box = useRef(null)
  const trips = useLoad('/trips')
  const { covers } = usePhotos((trips.data ?? []).flatMap((t) => t.cities.slice(0, 1)))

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
    <>
      <Hero tall title="Where do you want to go?" photo={ideas.hero}>
        <p>Payanam plans trips of up to 10 days between cities anywhere in the world, then repairs the plan when something goes wrong. It never books anything.</p>
        <form className="ask" onSubmit={plan} noValidate>
          <Textarea ref={box} label="Your trip" description="Say it in your own words. We ask about anything important you leave out."
            size="md" autosize minRows={2} maxLength={1000} value={text} error={error} onChange={(e) => write(e.currentTarget.value)} />
          <Button mt="md" size="md" type="submit" color="marigold.5" autoContrast loading={sending}>Plan my trip</Button>
        </form>
      </Hero>

      <Container size="lg" className="page low">
        <h2 className="section">Pick a place to start from</h2>
        <div className="ideas">
          {ideas.places.map((p) => (
            <button key={p.city} type="button" className="idea" onClick={() => { write(p.request); box.current.focus() }}>
              <Photo photo={p} />
              <span><b>{p.city}</b>{p.request}</span>
            </button>
          ))}
        </div>
        <p className="small-credits">Photos: {ideas.places.map((p, i) => <span key={p.city}>{i > 0 && '; '}{p.city} by <Credit photo={p} /></span>)}.</p>

        <h2 className="section" style={{ marginTop: 48 }}>Your trips</h2>
        {trips.error && <Problem onRetry={trips.reload}>{trips.error}</Problem>}
        {!trips.data && !trips.error && <Loading label="Loading your trips" />}
        {trips.data?.length === 0 && <Card><Text>No trips yet. Trips you approve appear here.</Text></Card>}
        <ul className="trips">
          {trips.data?.map((t) => (
            <li key={t.id}>
              <a className="trip-card" href={`#/trip/${t.id}`}>
                <div className="pic"><Photo photo={covers[t.cities[0]]} width={500} /></div>
                <div className="about">
                  <div>
                    <b>{t.cities.join(', ') || t.request}</b>
                    <Text size="sm">{shortDay(t.start)}{t.version > 1 && `, repaired ${t.version - 1} time${t.version > 2 ? 's' : ''}`}</Text>
                  </div>
                  <Text className="num" fw={600}>{rupees(t.total)}</Text>
                </div>
              </a>
            </li>
          ))}
        </ul>
        {Object.keys(covers).length > 0 && <p className="small-credits">Photos: {Object.entries(covers).map(([city, p], i) => <span key={city}>{i > 0 && '; '}{city} by <Credit photo={p} /></span>)}.</p>}
      </Container>
    </>
  )
}
