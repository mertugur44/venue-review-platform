import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'

function App() {
  return (
    <main>
      <h1>Mekan Değerlendirme Platformu</h1>
    </main>
  )
}

const root = document.getElementById('root')
if (root === null) {
  throw new Error('Uygulama kök öğesi bulunamadı.')
}

createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
