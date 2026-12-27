import { StrictMode } from 'react'
import { createRoot, hydrateRoot } from 'react-dom/client'
import { App, type InitialPage } from './app'

const root = document.getElementById('root')
if (!root) throw new Error('Uygulama kök öğesi bulunamadı.')

const state = document.getElementById('initial-page')
const initial: InitialPage | undefined = state ? JSON.parse(state.textContent || '') : undefined
const tree = <StrictMode><App initial={initial} /></StrictMode>
if (initial) hydrateRoot(root, tree)
else createRoot(root).render(tree)
