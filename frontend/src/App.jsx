import { Container } from '@mantine/core'
import { useEffect, useState } from 'react'
import PlanPage from './PlanPage.jsx'
import CreditsPage from './CreditsPage.jsx'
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
  const home = !['plan', 'trip', 'repair', 'credits'].includes(page)
  return (
    <>
      <a className="skip" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById('main').focus() }}>Skip to content</a>
      <header className="topbar">
        <Container size="lg" py="sm">
          <a className={`brand ${home ? 'big' : ''}`} href="#/"><img src="/logo.webp?v=3" alt="Payanam, start page" width="960" height="419" /></a>
        </Container>
      </header>
      <main id="main" tabIndex={-1} style={{ outline: 'none' }}>
        {page === 'plan' && <PlanPage key={id} id={id} />}
        {page === 'trip' && <TripPage key={id} id={id} />}
        {page === 'repair' && <RepairPage key={id} id={id} />}
        {page === 'credits' && <CreditsPage />}
        {home && <RequestPage />}
      </main>
      <footer className="foot">
        <Container size="lg" className="foot-row">
          <span>Payanam <span lang="ta">பயணம்</span></span>
          <a href="#/credits">Credits</a>
        </Container>
      </footer>
    </>
  )
}
