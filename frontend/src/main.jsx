import '@mantine/core/styles.css'
import '@fontsource-variable/catamaran'
import '@fontsource/mukta-malar/400.css'
import '@fontsource/mukta-malar/500.css'
import '@fontsource/mukta-malar/600.css'
import './app.css'
import { createTheme, MantineProvider } from '@mantine/core'
import { createRoot } from 'react-dom/client'
import App from './App.jsx'

const theme = createTheme({
  colors: {
    peacock: ['#e8f5f8', '#d2e9ee', '#a5d3dd', '#74bbca', '#4ba5b8', '#2b8da2', '#177a90', '#0b6477', '#085062', '#063c4b'],
    marigold: ['#fff7e6', '#ffecc7', '#fed98f', '#fcc55a', '#f9b43a', '#f5a524', '#dd8d0c', '#b56f05', '#8c5503', '#683e00'],
  },
  primaryColor: 'peacock',
  primaryShade: 7,
  black: '#12283a',
  defaultRadius: 'md',
  fontFamily: "'Mukta Malar', 'Nirmala UI', system-ui, sans-serif",
  headings: { fontFamily: "'Catamaran Variable', 'Nirmala UI', system-ui, sans-serif", fontWeight: '750' },
  respectReducedMotion: true,
})

createRoot(document.getElementById('root')).render(
  <MantineProvider theme={theme} defaultColorScheme="light"><App /></MantineProvider>,
)
