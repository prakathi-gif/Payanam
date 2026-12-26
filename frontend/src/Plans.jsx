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

const range = (x) => (x.low === x.high ? rupees(x.low) : `${rupees(x.low)} to ${rupees(x.high)}`)

function Hotels({ city, level }) {
  const { data, error } = useLoad(`/hotels?city=${encodeURIComponent(city)}&level=${level}`)
  if (error) return <p>We could not load hotel names just now.</p>
  if (!data) return <p role="status">Looking for hotel names</p>
  if (!data.length) return <p>We found no hotel names for this city.</p>
  return <ul className="tags">{data.map((n) => <li key={n.name}>{n.name}{n.stars ? `, ${n.stars} star${n.stars > 1 ? 's' : ''}` : ', stars not known'}</li>)}</ul>
}

export function LookUp({ names }) {
  if (!names || !(names.flights.length + names.hotels.length)) return null
  return (
    <Card title="Flights and hotels to look up">
      <div className="lookup">
        {names.flights.map((f) => (
          <div key={f.name}>
            <h3><Icon name="flight" size={20} /> {f.name}</h3>
            <p><b className="num">{range(f)}</b> a person, {f.seat.toLowerCase()}. We planned {rupees(f.planned)}.</p>
            {f.links.map((l) => <p key={l.from + l.to}>{l.from} to {l.to}: {l.airlines.length ? l.airlines.join(', ') : 'we do not know the airline'}</p>)}
          </div>
        ))}
        {names.hotels.map((h) => (
          <div key={h.city + h.level}>
            <h3><Icon name="hotel" size={20} /> {h.level} hotel in {h.city}</h3>
            <p><b className="num">{range(h)}</b> a room a night.{h.low !== h.high && ` We planned ${rupees(h.planned)}.`}</p>
            <Hotels city={h.city} level={h.number} />
          </div>
        ))}
      </div>
      <Text size="sm" mt="md" c="#3c5564">These are real names, but the prices are typical ranges, not the price of each airline or hotel. The airline list is from 2014. Check seats, rooms and prices before you book.</Text>
    </Card>
  )
}
