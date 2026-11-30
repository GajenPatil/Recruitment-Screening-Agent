import { BarChart3, BriefcaseBusiness, ChevronsUpDown, FileStack, LayoutDashboard, ListChecks, LogOut, Moon, Search, Settings, Sun, Upload, Users } from 'lucide-react';
import { Navigate, NavLink, Outlet, useNavigate } from 'react-router-dom';
import { useTheme } from '../hooks/useTheme';
import { Brand, Button } from './ui';
const links = [
    ['/', 'Overview', LayoutDashboard], ['/jobs', 'Jobs', BriefcaseBusiness], ['/uploads', 'Resume uploads', Upload],
    ['/candidates', 'Candidates', Users], ['/screening', 'Screening results', ListChecks], ['/shortlist', 'Ranked shortlist', FileStack],
    ['/compare', 'Compare', ChevronsUpDown], ['/interviews', 'Interviews', Search],
    ['/analytics', 'Analytics', BarChart3], ['/settings', 'Settings', Settings],
];
export function Layout() {
    const { theme, toggle } = useTheme();
    const navigate = useNavigate();
    if (!localStorage.getItem('refresh_token'))
        return <Navigate to="/login" replace/>;
    function signOut() {
        localStorage.removeItem('access_token');
        localStorage.removeItem('refresh_token');
        localStorage.removeItem('user_role');
        navigate('/login');
    }
    return <div className="shell">
    <a className="skip" href="#workspace-content">Skip to workspace content</a>
    <aside className="sidebar">
      <Brand/>
      <nav aria-label="Main navigation">{links.map(([to, label, Icon]) => <NavLink key={to} to={to} end={to === '/'}><Icon size={18}/><span>{label}</span></NavLink>)}</nav>
      <div className="sidebar-foot"><Button aria-label={`Switch to ${theme === 'dark' ? 'light' : 'dark'} theme`} onClick={toggle}>{theme === 'dark' ? <Sun size={18}/> : <Moon size={18}/>}<span>{theme === 'dark' ? 'Light mode' : 'Dark mode'}</span></Button></div>
    </aside>
    <main id="workspace-content"><header className="topbar"><div><strong>Recruitment workspace</strong></div><button className="sign-out" aria-label="Sign out" title="Sign out" onClick={signOut}><LogOut size={17}/><span>Sign out</span></button></header><div className="content"><Outlet /></div></main>
  </div>;
}
