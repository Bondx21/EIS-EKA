import React from 'react'
import { createRoot } from 'react-dom/client'
import App from './App'
import './styles.css'
import './shell.css'
import './chat.css'
import './motion.css'
import './knowledge-enhancements.css'

createRoot(document.getElementById('root')!).render(<React.StrictMode><App /></React.StrictMode>)
