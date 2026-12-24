import { BrowserRouter, Navigate, NavLink, Outlet, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { AUTH, getToken, setToken } from './api'
import { Login } from './pages/Login'
import { Templates } from './pages/Templates'
import { TemplateDetail } from './pages/TemplateDetail'
import { EventDetails } from './pages/EventDetails'
import { Review } from './pages/Review'

function Protected() {
  const go = useNavigate()
  const { pathname } = useLocation()
  const step = pathname.startsWith('/reports') ? 2 : pathname.endsWith('/event') ? 1 : 0
  if (AUTH && !getToken()) return <Navigate to="/login" replace />
  return (
    <div className="min-h-screen md:flex">
      <nav className="flex flex-wrap items-center gap-2 brand p-4 text-white md:w-56 md:flex-col md:items-stretch">
        <strong className="mr-4 font-serif text-xl md:mb-6">Template Mind</strong>
        <NavLink to="/templates" className="rounded px-3 py-2 underline">Templates</NavLink>
        {AUTH && <button className="md:mt-auto" onClick={() => { setToken(null); go('/login') }}>Sign out</button>}
      </nav>
      <main className="mx-auto w-full max-w-3xl p-5 md:p-10">
        <ol className="mb-8 flex gap-2">
          {['Template', 'Fill details', 'Review'].map((label, i) => (
            <li key={label} aria-current={i === step ? 'step' : undefined} className={`flex-1 border-t-4 pt-2 text-sm font-semibold ${i <= step ? 'border-sun' : 'border-slate-300 text-slate-400'}`}>{label}</li>
          ))}
        </ol>
        <Outlet />
      </main>
    </div>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route element={<Protected />}>
          <Route path="/templates" element={<Templates />} />
          <Route path="/templates/:id" element={<TemplateDetail />} />
          <Route path="/templates/:id/event" element={<EventDetails />} />
          <Route path="/reports/:id" element={<Review />} />
        </Route>
        <Route path="*" element={<Navigate to="/templates" replace />} />
      </Routes>
    </BrowserRouter>
  )
}
