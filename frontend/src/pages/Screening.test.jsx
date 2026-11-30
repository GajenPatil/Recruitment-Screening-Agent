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
        '/jobs/job-1/rubrics': [{ id: 'rubric-1', status: 'approved', criteria: [{ id: 'skill-1', name: 'Python' }] }],
        '/candidates?job_id=job-1': [{ id: 'candidate-1', profile: { name: 'Test_User' } }],
        '/screening-runs?job_id=job-1': [{ id: 'run-1', rubric_id: 'rubric-1', candidate_count: 1, status: 'completed' }],
        '/screening-runs/run-1/results': [{
            candidate_id: 'candidate-1', rank: 1, status: 'completed', total_score: '86.00',
            criterion_scores: [{ criterion_id: 'skill-1', score: 86, rationale: 'Matched Python skills.', evidence: [] }],
        }],
    };
    api.mockImplementation(async path => routes[path]);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><Screening/></QueryClientProvider>);
    await screen.findByRole('option', { name: 'Engineer' });
    fireEvent.change(screen.getByRole('combobox', { name: 'Hiring role' }), { target: { value: 'job-1' } });
    await waitFor(() => expect(api).toHaveBeenCalledWith('/jobs/job-1/screen-unscored', { method: 'POST' }));
    fireEvent.click(await screen.findByText('Test User', { selector: 'strong' }));
    expect(await screen.findByRole('heading', { name: 'Ranked results' })).toBeInTheDocument();
    expect(await screen.findByText('86.00')).toBeInTheDocument();
    expect(await screen.findByText('Python')).toBeInTheDocument();
});
