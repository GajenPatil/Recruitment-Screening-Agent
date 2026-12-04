import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, within } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { beforeEach, expect, test, vi } from 'vitest';
import { Layout } from './components/Layout';
import { api } from './lib/api';
import Dashboard from './pages/Dashboard';

vi.mock('./lib/api', () => ({ api: vi.fn() }));

function renderWorkspace() {
    localStorage.setItem('refresh_token', 'test-refresh-token');
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return render(
        <QueryClientProvider client={queryClient}>
            <MemoryRouter>
                <Routes>
                    <Route element={<Layout/>}>
                        <Route index element={<Dashboard/>}/>
                        <Route path="analytics" element={<h1>Recruitment analytics</h1>}/>
                    </Route>
                </Routes>
            </MemoryRouter>
        </QueryClientProvider>
    );
}

beforeEach(() => {
    localStorage.clear();
    vi.resetAllMocks();
});

test('an empty workspace directs the recruiter to create a job', async () => {
    api.mockImplementation(async path => path === '/analytics/overview' ? { pipeline: [] } : []);
    renderWorkspace();
    expect(await screen.findByRole('link', { name: 'Create a job' })).toHaveAttribute('href', '/jobs');
    expect(screen.queryByRole('combobox', { name: 'Hiring role' })).not.toBeInTheDocument();
    expect(await screen.findByText('Create a job to start collecting resumes.')).toBeInTheDocument();
});

test('existing jobs expose the upload action and recent candidates can be filtered', async () => {
    api.mockImplementation(async path => {
        if (path === '/jobs') return [{ id: 'role-1', title: 'Software Engineer' }];
        if (path === '/analytics/overview') return { pipeline: [
            { name: 'Documents', value: 12 }, { name: 'Candidates', value: 6 },
        ] };
        if (path.startsWith('/analytics/overview?')) return { pipeline: [
            { name: 'Documents', value: 8 }, { name: 'Candidates', value: 2 },
        ] };
        return [
            { id: 'c1', job_id: 'role-1', profile: { name: 'Alex Rivera' }, requires_human_review: true },
            { id: 'c2', job_id: 'role-1', profile: { name: 'Jamie Chen' }, requires_human_review: false },
        ];
    });
    renderWorkspace();
    expect(await screen.findByRole('link', { name: 'Upload resumes', exact: true })).toHaveAttribute('href', '/uploads');
    expect(await screen.findByText('12')).toBeInTheDocument();
    const chart = screen.getByRole('list', { name: 'Pipeline stage counts' });
    const candidateBar = () => within(chart).getByRole('link', { name: /Candidate profiles/ }).querySelector('.pipeline-bar');
    expect(candidateBar()).toHaveStyle({ width: '50%' });
    expect(await screen.findByText('Jamie Chen')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('checkbox', { name: 'Needs review only' }));
    expect(screen.getByText('Alex Rivera')).toBeInTheDocument();
    expect(screen.queryByText('Jamie Chen')).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Hiring role'), { target: { value: 'role-1' } });
    expect(api).toHaveBeenCalledWith('/candidates?job_id=role-1');
    expect(await screen.findByText('Bar scale: 0 to 8')).toBeInTheDocument();
    expect(candidateBar()).toHaveStyle({ width: '25%' });
});

test('workspace tools are directly available from navigation', async () => {
    api.mockImplementation(async path => path === '/analytics/overview' ? { pipeline: [] } : []);
    renderWorkspace();
    const navigation = screen.getByRole('navigation', { name: 'Main navigation' });
    expect(within(navigation).getByRole('link', { name: 'Screening results' })).toBeInTheDocument();
    const tools = within(navigation).getByRole('group', { name: 'Workspace tools' });
    expect(within(tools).getByRole('link', { name: 'Compare' })).toBeInTheDocument();
    fireEvent.click(within(tools).getByRole('link', { name: 'Analytics' }));
    expect(await screen.findByRole('heading', { name: 'Recruitment analytics' })).toBeInTheDocument();
});
