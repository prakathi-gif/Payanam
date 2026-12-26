import { Container, Stack, Text } from '@mantine/core'
import { useLoad } from './api.js'
import ideas from './ideas.json'
import { Card, Loading, Problem } from './parts.jsx'
import { Credit, Hero } from './photos.jsx'

export default function CreditsPage() {
  const { data, error, reload } = useLoad('/photo-credits')
  return (
    <>
      <Hero title="Credits" back={{ label: 'Back to start' }}><p>Thank you to the people who share the data and photos that Payanam uses.</p></Hero>
      <Container size="lg" className="page">
        <Stack className="credits">
          <Card title="Data">
            <ul>
              <li>Places: <a href="https://www.wikidata.org/">Wikidata</a> (CC0)</li>
              <li>What places are famous for: <a href="https://en.wikipedia.org/">Wikipedia</a>, one sentence each, shortened (<a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a>). Food and shopping ideas are our own list.</li>
              <li>Cities: <a href="https://www.geonames.org/">GeoNames</a> (CC BY 4.0)</li>
              <li>Flight links and airlines, from 2014: <a href="https://openflights.org/data">OpenFlights</a> (ODbL)</li>
              <li>Roads, railway stations and hotel names: <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a> (ODbL)</li>
              <li>Price levels: <a href="https://data.worldbank.org/">World Bank</a> (CC BY 4.0)</li>
              <li><a href="https://open-meteo.com/">Weather data by Open-Meteo.com</a> (<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>)</li>
              <li><a href="https://aerodatabox.com/">Flight data by AeroDataBox</a></li>
            </ul>
          </Card>
          <Card title="Start page photo"><Text size="sm">Pamban Bridge: <Credit photo={ideas.hero} />. We resize and crop the photos.</Text></Card>
          {error && <Problem onRetry={reload}>{error}</Problem>}
          {!data && !error && <Loading label="Loading the credits" />}
          {data?.map((c) => <Card key={c.city} title={c.city}><ul>{c.photos.map((p) => <li key={p.page}><Credit photo={p} /></li>)}</ul></Card>)}
        </Stack>
      </Container>
    </>
  )
}
