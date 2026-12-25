import { Alert, Container, Group, Text } from '@mantine/core'
import { useEffect, useState } from 'react'
import { useLoad } from './api.js'
import PlanPage from './PlanPage.jsx'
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
        <Container size="md" py="sm">
          <Group justify="space-between">
            <a className="brand" href="#/">Payanam</a>
            {status && (
              <Text size="sm" c="gray.7">
                {status.mode === 'live' ? 'Live mode' : 'Replay mode'}, {status.model ? `model ${status.model}` : 'no AI model (plain rules)'}
              </Text>
            )}
          </Group>
        </Container>
      </header>
      <Container size="md" py="xl" component="main" id="main" tabIndex={-1} style={{ outline: 'none' }}>
        {page === 'plan' && <PlanPage key={id} id={id} />}
        {page === 'trip' && <TripPage key={id} id={id} />}
        {page === 'repair' && <RepairPage key={id} id={id} />}
        {!['plan', 'trip', 'repair'].includes(page) && <RequestPage />}
        <Alert color="gray" mt="xl" variant="transparent" p={0}>
          <Text size="xs" c="gray.7">
            Trains, buses, flights, hotels and prices are simulated. Opening hours are not verified. Payanam never books or pays for anything.
            {' '}<a href="https://open-meteo.com/">Weather data by Open-Meteo.com</a> (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>).
            {' '}<a href="https://aerodatabox.com/">Flight data by AeroDataBox</a>.
          </Text>
        </Alert>
      </Container>
    </>
  )
}
