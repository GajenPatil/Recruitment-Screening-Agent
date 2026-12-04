import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import { api } from '../lib/api';
import Screening from './Screening';

vi.mock('../lib/api', () => ({ api: vi.fn() }));

test('selecting a job queues unscored resumes and displays the ranked result', async () => {
    const routes = {
        '/jobs': [{ id: 'job-1', title: 'Engineer' }],
        '/jobs/job-1/screen-unscored': null,
        '/jobs/job-1/screen-unscored?retry_unverified=true': null,
        '/jobs/job-1/rubrics': [{ id: 'rubric-1', status: 'approved', criteria: [{ id: 'skill-1', name: 'Python' }] }],
        '/candidates?job_id=job-1': [{ id: 'candidate-1', profile: { name: 'Test_User' } }],
        '/screening-runs?job_id=job-1': [{ id: 'run-1', rubric_id: 'rubric-1', candidate_count: 1, status: 'completed' }],
        '/screening-runs/run-1/results': [{
            candidate_id: 'candidate-1', rank: 1, status: 'completed', total_score: '86.00',
            criterion_scores: [{ criterion_id: 'skill-1', score: 86, rationale: 'Matched Python skills.', evidence: [] }],
        }],
    };
    routes['/screening-runs/run-1/results'].push({
        candidate_id: 'candidate-2', rank: 0, status: 'needs_human_review',
        provisional: true, total_score: '55.00', criterion_scores: [],
    });
    routes['/candidates?job_id=job-1'].push({ id: 'candidate-2', profile: { name: 'Pending User' } });
    routes['/screening-runs/run-1/results'].push({
        candidate_id: 'candidate-3', rank: 0, status: 'needs_human_review',
        total_score: null, criterion_scores: [], reviewer_findings: [{ code: 'provider_rate_limited' }],
    });
    routes['/candidates?job_id=job-1'].push({ id: 'candidate-3', profile: { name: 'Demo Candidate' } });
    api.mockImplementation(async path => structuredClone(routes[path]));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><Screening/></QueryClientProvider>);
    await screen.findByRole('option', { name: 'Engineer' });
    fireEvent.change(screen.getByRole('combobox', { name: 'Hiring role' }), { target: { value: 'job-1' } });
    await waitFor(() => expect(api).toHaveBeenCalledWith('/jobs/job-1/screen-unscored', { method: 'POST' }));
    fireEvent.click(await screen.findByText('Test User', { selector: 'strong' }));
    expect(await screen.findByRole('heading', { name: 'Ranked results' })).toBeInTheDocument();
    expect(await screen.findByText('86.00')).toBeInTheDocument();
    expect(screen.getByText(/AI request limit reached/)).toBeVisible();
    expect(screen.getByText('Waiting for AI scoring')).toBeVisible();
    expect(await screen.findByText('Python')).toBeInTheDocument();
    fireEvent.click(await screen.findByText('Pending User', { selector: 'strong' }));
    expect(screen.queryByRole('button', { name: 'Shortlist Test User' })).not.toBeInTheDocument();
    expect(screen.getByText('55.00')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Retry unverified' }));
    await waitFor(() => expect(api).toHaveBeenCalledWith(
        '/jobs/job-1/screen-unscored?retry_unverified=true', { method: 'POST' },
    ));
    expect(api).not.toHaveBeenCalledWith('/jobs/job-1/screen-unscored?rescore=true', expect.anything());
});

test('history asks before deleting a selected run and keeps active runs', async () => {
    const routes = {
        '/jobs': [{ id: 'job-1', title: 'Engineer' }],
        '/jobs/job-1/screen-unscored': null,
        '/jobs/job-1/rubrics': [],
        '/candidates?job_id=job-1': [],
        '/screening-runs?job_id=job-1': [
            { id: 'run-old', candidate_count: 1, status: 'completed' },
            { id: 'run-live', candidate_count: 2, status: 'processing' },
        ],
        '/screening-runs/run-old/results': [],
        '/screening-runs/run-live/results': [],
    };
    api.mockClear();
    api.mockImplementation(async (path, options) => {
        if (path === '/screening-runs/run-old' && options?.method === 'DELETE') {
            routes['/screening-runs?job_id=job-1'].shift();
            return { id: 'run-old' };
        }
        return structuredClone(routes[path]);
    });
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
    try {
        const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
        render(<QueryClientProvider client={client}><Screening/></QueryClientProvider>);
        await screen.findByRole('option', { name: 'Engineer' });
        fireEvent.change(screen.getByRole('combobox', { name: 'Hiring role' }), { target: { value: 'job-1' } });
        const remove = await screen.findByRole('button', { name: 'Delete run run-old' });
        expect(screen.queryByRole('button', { name: 'Delete run run-live' })).not.toBeInTheDocument();
        fireEvent.click(remove);
        expect(api).not.toHaveBeenCalledWith('/screening-runs/run-old', { method: 'DELETE' });
        fireEvent.click(remove);
        expect(await screen.findByText('Run deleted.')).toBeVisible();
        expect(api).toHaveBeenCalledWith('/screening-runs/run-old', { method: 'DELETE' });
        expect(screen.queryByText('Run run-old')).not.toBeInTheDocument();
        expect(screen.getByRole('button', { name: /Run run-live/, pressed: true })).toBeVisible();
    } finally {
        confirm.mockRestore();
    }
});
