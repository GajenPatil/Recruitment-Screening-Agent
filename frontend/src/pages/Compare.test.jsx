import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, test, vi } from 'vitest';
import { api } from '../lib/api';
import Compare from './Compare';

vi.mock('../lib/api', () => ({ api: vi.fn() }));

test('compares completed candidates by criterion in one rubric context', async () => {
    const result = id => ({
        candidate_id: id, status: 'completed', rubric_id: 'r-3', rubric_version: 3, screening_mode: 'blind',
        criterion_scores: [{ criterion_id: 'python', rationale: 'Evidence from the selected rubric.', evidence: [{quote: 'Built Python services', page_number: 2}] }],
    });
    const detail = id => ({ resume_skills: 'Python, SQL', resume_experience: ['Five years'], latest_screening: { rubric_version: 4, criteria: [{ criterion_id: 'python', name: 'Python delivery', weight: 60, score: id === 'c-1' ? 90 : 80, rationale: 'Verified delivery evidence.', evidence: [{ quote: 'Built Python services', page_number: 2 }] }] } });
    const routes = {
        '/jobs': [{ id: 'job-1', title: 'Engineer' }],
        '/jobs/job-1/rubrics': [{id:'r-3', version:3, criteria:[{id:'python',name:'Python delivery'}]}],
        '/candidates?job_id=job-1': [{ id: 'c-1', profile: { name: 'Alex' } }, { id: 'c-2', profile: { name: 'Sam' } }],
        '/jobs/job-1/shortlisted-comparison?limit=3': [result('c-1'), result('c-2')],
        '/candidates/c-1': detail('c-1'),
        '/candidates/c-2': detail('c-2'),
    };
    api.mockImplementation(async path => routes[path]);
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter><Compare/></MemoryRouter></QueryClientProvider>);
    await screen.findByRole('option', { name: 'Engineer' });
    fireEvent.change(screen.getByRole('combobox', { name: 'Hiring role' }), { target: { value: 'job-1' } });
    await waitFor(() => expect(api).toHaveBeenCalledWith('/jobs/job-1/shortlisted-comparison?limit=3'));
    expect(await screen.findByText('Rubric v3 · blind mode · 2 candidates')).toBeInTheDocument();
    expect(await screen.findByRole('rowheader', { name: /Python delivery/ })).toBeInTheDocument();
    expect(screen.getAllByText('Verified')).toHaveLength(2);
    expect(screen.getAllByText('Resume page 2')).toHaveLength(2);
    for (const citation of screen.getAllByText(/Built Python services/)) {
        expect(citation).toBeVisible();
        expect(citation.closest('details')).toBeNull();
    }
    const toggles = screen.getAllByText('View full evidence');
    expect(toggles).toHaveLength(2);
    expect(toggles[0].closest('details')).not.toHaveAttribute('open');
    expect(screen.getAllByText('Evidence from the selected rubric.')).toHaveLength(2);
    expect(screen.queryByText('Verified delivery evidence.')).not.toBeInTheDocument();
});
