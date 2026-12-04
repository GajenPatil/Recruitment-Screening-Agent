import {
    BarChart3, BriefcaseBusiness, ChevronRight, ChevronsUpDown, FileStack,
    LayoutDashboard, ListChecks, LogOut, Menu, Moon, Search, Settings, Sun, Upload, Users, X,
} from 'lucide-react';
import { useRef, useState } from 'react';
import { Navigate, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useTheme } from '../hooks/useTheme';
import { Brand } from './ui';
import Welcome from '../pages/Welcome';

const workflowLinks = [
    ['/', 'Overview', LayoutDashboard],
    ['/jobs', 'Jobs', BriefcaseBusiness],
    ['/uploads', 'Resume uploads', Upload],
    ['/candidates', 'Candidates', Users],
    ['/screening', 'Screening results', ListChecks],
    ['/shortlist', 'Shortlist', FileStack],
];
const secondaryLinks = [
    ['/compare', 'Compare', ChevronsUpDown],
    ['/interviews', 'Interviews', Search],
    ['/analytics', 'Analytics', BarChart3],
    ['/settings', 'Settings', Settings],
];

export function Layout() {
    const { theme, toggle } = useTheme();
    const navigate = useNavigate();
    const { pathname } = useLocation();
    const [menuOpen, setMenuOpen] = useState(false);
    const menuButton = useRef(null);
    const content = useRef(null);
    const section = [...workflowLinks, ...secondaryLinks].find(([to]) => to === pathname)?.[1];

    if (!localStorage.getItem('refresh_token')) {
        return pathname === '/' ? <Welcome/> : <Navigate to="/login" replace/>;
    }

    function signOut() {
        localStorage.removeItem('access_token');
        localStorage.removeItem('refresh_token');
        localStorage.removeItem('user_role');
        navigate('/', { replace: true });
    }

    function closeMenu() {
        if (menuOpen) {
            setMenuOpen(false);
            content.current?.focus();
        }
    }

    function navLink([to, label, Icon]) {
        return (
            <NavLink key={to} to={to} end={to === '/'} onClick={closeMenu}>
                <Icon size={17} aria-hidden="true"/><span>{label}</span>
            </NavLink>
        );
    }

    const nextTheme = theme === 'dark' ? 'light' : 'dark';

    return (
        <div className="shell">
            <a className="skip" href="#workspace-content">Skip to workspace content</a>
            <aside className="sidebar" onKeyDown={event => {
                if (menuOpen && event.key === 'Escape') {
                    setMenuOpen(false);
                    menuButton.current?.focus();
                }
            }}>
                <div className="sidebar-header">
                    <Brand/>
                    <button type="button" className="icon-button workspace-menu-toggle"
                        ref={menuButton} aria-controls="workspace-navigation" aria-expanded={menuOpen}
                        aria-label={menuOpen ? 'Close navigation' : 'Open navigation'}
                        onClick={() => setMenuOpen(open => !open)}>
                        {menuOpen ? <X size={20} aria-hidden="true"/> : <Menu size={20} aria-hidden="true"/>}
                    </button>
                </div>
                <nav id="workspace-navigation" aria-label="Main navigation" data-open={menuOpen}>
                    <div className="workspace-nav-group" role="group" aria-labelledby="hiring-nav-label">
                        <span id="hiring-nav-label" className="workspace-nav-label">Hiring workflow</span>
                        {workflowLinks.map(navLink)}
                    </div>
                    <div className="workspace-nav-group" role="group" aria-labelledby="tools-nav-label">
                        <span id="tools-nav-label" className="workspace-nav-label">Workspace tools</span>
                        {secondaryLinks.map(navLink)}
                    </div>
                </nav>
            </aside>
            <main id="workspace-content" ref={content} tabIndex={-1}>
                <header className="topbar">
                    <div className="workspace-breadcrumb"><span>Workspace</span><ChevronRight size={14} aria-hidden="true"/><strong>{section ?? 'Overview'}</strong></div>
                    <div className="workspace-actions">
                        <button type="button" className="icon-button" onClick={toggle}
                            aria-label={`Switch to ${nextTheme} theme`} title={`Switch to ${nextTheme} theme`}>
                            {theme === 'dark' ? <Sun size={17} aria-hidden="true"/> : <Moon size={17} aria-hidden="true"/>}
                        </button>
                        <button type="button" className="sign-out" aria-label="Sign out" onClick={signOut}>
                            <LogOut size={17} aria-hidden="true"/><span>Sign out</span>
                        </button>
                    </div>
                </header>
                <div className="content"><Outlet/></div>
            </main>
        </div>
    );
}
