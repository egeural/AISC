import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, NavLink, Route, Routes } from 'react-router'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import '@fontsource-variable/inter'
import './index.css'
import { Layers3, ArrowUpRight } from 'lucide-react'
import Employees from './pages/Employees'
import Projects from "./pages/Projects"
import Tasks from "./pages/Tasks"
import { Reviews, Settings } from './pages/Workspace'
import Dashboard from './pages/Dashboard'

const client = new QueryClient()

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <header><div className="wrap flex items-center justify-between">
          <div className="flex items-center gap-3">
            <span className="brand"><Layers3 size={22} /></span>
            <strong>AISC</strong><span className="divider" />
            <nav className="flex gap-4">
              <NavLink to="/">Overview</NavLink>
              <NavLink to="/employees">Employees</NavLink>
              <NavLink to="/projects">Projects</NavLink>
              <NavLink to="/tasks">Tasks</NavLink>
              <NavLink to="/reviews">Reviews</NavLink>
              <NavLink to="/settings">Settings</NavLink>
            </nav>
          </div>
          <a href="http://127.0.0.1:8000/docs" target="_blank" rel="noreferrer">
            API docs <ArrowUpRight size={15} />
          </a>
        </div></header>
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/employees" element={<Employees />} />
          <Route path="/projects" element={<Projects />} />
          <Route path="/tasks" element={<Tasks />} />
          <Route path="/reviews" element={<Reviews />} />
          <Route path="/settings" element={<Settings />} />
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
)
