import '@mantine/core/styles.css'
import './app.css'
import { createTheme, MantineProvider } from '@mantine/core'
import { createRoot } from 'react-dom/client'
import App from './App.jsx'

const theme = createTheme({
  primaryColor: 'teal',
  primaryShade: 8,
  defaultRadius: 'md',
  fontFamily: 'Segoe UI, system-ui, sans-serif',
  headings: { fontWeight: '650' },
  respectReducedMotion: true,
})

createRoot(document.getElementById('root')).render(
  <MantineProvider theme={theme} defaultColorScheme="light"><App /></MantineProvider>,
)
