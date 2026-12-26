import { Text } from '@mantine/core'
import { rupees, useLoad } from './api.js'
import { Card } from './parts.jsx'
import { Icon } from './photos.jsx'

const FOOD = 'M11 9H9V2H7v7H5V2H3v7c0 2.12 1.66 3.84 3.75 3.97V22h2.5v-9.03C11.34 12.84 13 11.12 13 9V2h-2v7zm5-3v8h2.5v8H21V2c-2.76 0-5 2.24-5 4z'
const TITLE = { seats: 'Comfortable flights', stay: 'Luxury stay, good food', saver: 'Lowest price' }
const title = (p) => (p.id === 'seats' && !p.trip.items.some((i) => i.mode === 'flight') ? 'Comfortable ride' : TITLE[p.id])

// The first plan inside the budget, or the cheapest one.
export const firstChoice = (plans) => (plans.find((p) => !p.over) ?? plans.at(-1))?.id

export function PlanCards({ plans, value, onChange, saved }) {
  if (!plans || plans.length < 2) return null
  return (
    <fieldset className="plans">
      <legend>{saved ? 'Your plan, and the other choices' : 'Which plan do you like?'}</legend>
      <div className="plan-row">
        {plans.map((p, n) => (
          <label key={p.id} className={`plan ${p.id === value ? 'on' : ''}`}>
            <input type="radio" name="plan" checked={p.id === value} onChange={() => onChange(p.id)} />
            <span className="plan-top"><b>Plan {n + 1}</b>{saved === p.id && <em>Your plan</em>}</span>
            <strong>{title(p)}</strong>
            <span className="plan-line"><Icon name={p.trip.items.some((i) => i.mode === 'flight') ? 'flight' : p.trip.items.find((i) => i.mode)?.mode ?? 'bus'} size={20} />{p.seats}</span>
            <span className="plan-line"><Icon name="hotel" size={20} />{p.stay}</span>
            <span className="plan-line"><svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d={FOOD} /></svg>{p.food}</span>
            <span className="plan-price num">{rupees(p.total)}</span>
            <span className="plan-small">Food is extra, about {rupees(p.food_cost[0])} to {rupees(p.food_cost[1])} for everyone</span>
            {p.over > 0 && <span className="plan-over">{rupees(p.over)} over your budget. If you choose this, we raise the budget to {rupees(p.new_budget)}, with some to spare.</span>}
          </label>
        ))}
      </div>
    </fieldset>
  )
}

const usual = (x) => (x.low === x.high ? null : <>Typical range {rupees(x.low)} to {rupees(x.high)}</>)

function Stars({ n }) {
  if (!n) return <small>Stars not known</small>
  return <small className="stars" role="img" aria-label={`${n} star${n > 1 ? 's' : ''}`}>{'\u2605'.repeat(n)}</small>
}

function Hotels({ city, level }) {
  const { data, error } = useLoad(`/hotels?city=${encodeURIComponent(city)}&level=${level}`)
  if (error) return <p>We could not load hotel names just now.</p>
  if (!data) return <p role="status">Looking for hotel names</p>
  if (!data.length) return <p>We found no hotel names for this city.</p>
  return <ul className="hotel-cards">{data.map((n) => <li key={n.name}><b>{n.name}</b><Stars n={n.stars} /></li>)}</ul>
}

function Airlines({ links }) {
  // The same airline all the way needs one line, not one for each part.
  const same = new Set(links.map((l) => l.airlines.join())).size === 1
  const rows = same ? [{ label: 'Airline', airlines: links[0].airlines }] : links.map((l) => ({ label: `${l.from} to ${l.to}`, airlines: l.airlines }))
  return <dl>{rows.map((r) => <div key={r.label}><dt>{r.label}</dt><dd>{r.airlines.join(', ') || 'Not known'}</dd></div>)}</dl>
}

export function LookUp({ names }) {
  if (!names || !(names.flights.length + names.hotels.length)) return null
  return (
    <Card title={names.flights.length ? 'Flights and hotels to look up' : 'Hotels to look up'}>
      <div className="lookup">
        {names.flights.map((f) => {
          const stops = f.links.slice(1).map((l) => l.from)
          return (
            <section key={f.name} className="look">
              <header><Icon name="flight" size={22} /><div><h3>{f.links[0].from} to {f.links.at(-1).to}</h3><small>{f.seat}, {stops.length ? `change in ${stops.join(' and ')}` : 'direct'}</small></div></header>
              <p className="look-price num"><b>{rupees(f.planned)}</b> a person<small>{usual(f)}</small></p>
              <Airlines links={f.links} />
            </section>
          )
        })}
        {names.hotels.map((h) => (
          <section key={h.city + h.level} className="look wide">
            <div>
              <header><Icon name="hotel" size={22} /><div><h3>{h.city}</h3><small>{h.level} hotel</small></div></header>
              <p className="look-price num"><b>{rupees(h.planned)}</b> a room a night<small>{usual(h)}</small></p>
            </div>
            <Hotels city={h.city} level={h.number} />
          </section>
        ))}
      </div>
      <Text size="sm" mt="md" c="#3c5564">Real names, typical prices. {names.flights.length > 0 && 'The airline list is from 2014. '}Check before you book.</Text>
    </Card>
  )
}
