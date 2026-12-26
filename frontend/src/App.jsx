import { Container, Group, Text } from '@mantine/core'
import { useEffect, useState } from 'react'
import { useLoad } from './api.js'
import PlanPage from './PlanPage.jsx'
import { Icon } from './photos.jsx'
import RepairPage from './RepairPage.jsx'
import RequestPage from './RequestPage.jsx'
import TripPage from './TripPage.jsx'

function usePath() {
  const read = () => window.location.hash.replace(/^#\/?/, '').split('/')
  const [path, setPath] = useState(read)
  useEffect(() => {
    const change = () => { setPath(read()); window.scrollTo(0, 0) }
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [])
  return path
}

export default function App() {
  const [page, id] = usePath()
  const { data: status } = useLoad('/status')
  return (
    <>
      <a className="skip" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById('main').focus() }}>Skip to content</a>
      <header className="topbar">
        <Container size="lg" py="sm">
          <Group justify="space-between">
            <a className="brand" href="#/"><Icon name="flight" size={26} />Payanam <span lang="ta">பயணம்</span></a>
            {status && (
              <Text size="sm">
                {status.mode === 'live' ? 'Live mode' : 'Replay mode'}, {status.model ? `model ${status.model}` : 'no AI model (plain rules)'}
              </Text>
            )}
          </Group>
        </Container>
      </header>
      <main id="main" tabIndex={-1} style={{ outline: 'none' }}>
        {page === 'plan' && <PlanPage key={id} id={id} />}
        {page === 'trip' && <TripPage key={id} id={id} />}
        {page === 'repair' && <RepairPage key={id} id={id} />}
        {!['plan', 'trip', 'repair'].includes(page) && <RequestPage />}
      </main>
      <footer className="foot">
        <Container size="lg">
            This is a plan, not a booking. Times and prices are simulated or estimated, flight links are from 2014, and opening hours are not verified.
            {' '}Photos: Wikimedia Commons, credited on each page. Places: Wikidata. Cities: <a href="https://www.geonames.org/">GeoNames</a> (CC BY 4.0). Flight links: <a href="https://openflights.org/data">OpenFlights</a> (ODbL). Roads: <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>. Price levels: World Bank (CC BY 4.0).
            {' '}<a href="https://open-meteo.com/">Weather data by Open-Meteo.com</a> (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>).
            {' '}<a href="https://aerodatabox.com/">Flight data by AeroDataBox</a>.
        </Container>
      </footer>
    </>
  )
}
