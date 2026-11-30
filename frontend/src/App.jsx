import { Component, lazy, Suspense } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { Layout } from './components/Layout';
import Login from './pages/Login';
// Load the signed-in screens only when the recruiter navigates to them.
const Dashboard = lazy(() => import('./pages/Dashboard'));
const Jobs = lazy(() => import('./pages/Jobs'));
const Uploads = lazy(() => import('./pages/Uploads'));
const Candidates = lazy(() => import('./pages/Candidates'));
const Screening = lazy(() => import('./pages/Screening'));
const Shortlist = lazy(() => import('./pages/Shortlist'));
const Compare = lazy(() => import('./pages/Compare'));
const Interviews = lazy(() => import('./pages/Interviews'));
const Analytics = lazy(() => import('./pages/Analytics'));
const Settings = lazy(() => import('./pages/Settings'));
function LoadingPage() {
    return <div className="loading" role="status">Loading workspace…</div>;
}

class ApplicationErrorBoundary extends Component {
    state = { failed: false };

    static getDerivedStateFromError() {
        return { failed: true };
    }

    render() {
        if (this.state.failed) {
            return <main className="fatal-error">
                <div>
                    <h1>The workspace could not be displayed</h1>
                    <p>Your data is unchanged. Reload the application to restore this session.</p>
                    <button className="button" onClick={() => window.location.reload()}>Reload workspace</button>
                </div>
            </main>;
        }
        return this.props.children;
    }
}
export default function App() {
    // Layout checks the session and provides the sidebar for signed-in routes.
    return <ApplicationErrorBoundary><Suspense fallback={<LoadingPage />}><Routes>
    <Route path="/login" element={<Login />}/>
    <Route element={<Layout />}>
      <Route index element={<Dashboard />}/>
      <Route path="jobs" element={<Jobs />}/>
      <Route path="uploads" element={<Uploads />}/>
      <Route path="candidates" element={<Candidates />}/>
      <Route path="screening" element={<Screening />}/>
      <Route path="shortlist" element={<Shortlist />}/>
      <Route path="compare" element={<Compare />}/>
      <Route path="interviews" element={<Interviews />}/>
      <Route path="analytics" element={<Analytics />}/>
      <Route path="settings" element={<Settings />}/>
    </Route>
    <Route path="*" element={<Navigate to="/" replace/>}/>
  </Routes></Suspense></ApplicationErrorBoundary>;
}
