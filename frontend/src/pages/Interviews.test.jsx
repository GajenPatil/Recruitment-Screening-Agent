import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, test, vi } from 'vitest';
import Interviews from './Interviews';
import { api } from '../lib/api';

vi.mock('../lib/api', () => ({ api: vi.fn() }));

const packPath = '/jobs/j/candidates/b/interview-questions';
const hirePath = '/jobs/j/candidates/b/disposition';
const generated = { id: 'generated', questions: ['behavioral', 'technical'].flatMap(category =>
    Array.from({ length: 5 }, (_, index) => ({ category, question: category + ' question ' + (index + 1) }))) };

test.each([
    ['/interviews', false],
    ['/interviews?job=j&candidate=b', true],
])('prepares an interview from %s only on request', async (entry, deepLink) => {
    api.mockClear();
    api.mockImplementation(async (path, options) => {
        if (path === '/jobs') return [{ id: 'j', title: 'Engineer' }];
        if (path.startsWith('/jobs/j/shortlisted-comparison')) return [{ candidate_id: 'a' }, { candidate_id: 'b' }];
        if (path === '/candidates?job_id=j') return [{ id: 'a', profile: { name: 'Alex' } }, { id: 'b', profile: { name: 'Blair' } }, { id: 'c', profile: { name: 'Casey' } }];
        if (path === packPath) return options?.method === 'POST' ? generated : [];
        if (path === hirePath && options?.method === 'PUT') return { decision: 'hired' };
        throw new Error('Unexpected route: ' + path);
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[entry]}><Interviews/></MemoryRouter></QueryClientProvider>);
    await screen.findByRole('option', { name: 'Blair' });
    expect(screen.getByRole('combobox', { name: 'Hiring role' })).toHaveValue('j');
    const picker = screen.getByRole('combobox', { name: 'Shortlisted candidate' });
    expect(screen.queryByRole('option', { name: 'Casey' })).not.toBeInTheDocument();
    if (deepLink) expect(picker).toHaveValue('b');
    else {
        expect(picker).toHaveValue('');
        fireEvent.change(picker, { target: { value: 'b' } });
    }
    const generate = await screen.findByRole('button', { name: 'Generate questions' });
    expect(api.mock.calls.some(([, options]) => options?.method === 'POST')).toBe(false);
    fireEvent.click(generate);
    expect(await screen.findByRole('heading', { name: 'technical question 1' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'behavioral question 5' })).toBeInTheDocument();
    const guide = screen.getByRole('list', { name: 'Interview questions' });
    expect(Array.from(guide.querySelectorAll('li h3'), heading => heading.textContent))
        .toEqual(Array.from({length: 5}, (_, i) => ['behavioral question ' + (i + 1), 'technical question ' + (i + 1)]).flat());
    expect(screen.queryByRole('heading', { name: 'HR and behavioral' })).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Technical', exact: true })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Regenerate questions' })).toBeEnabled();
    expect(api.mock.calls.filter(([, options]) => options?.method === 'POST')).toHaveLength(1);
    if (deepLink) {
        fireEvent.click(screen.getByText('Interview handoff', { selector: 'summary' }));
        fireEvent.click(screen.getByRole('button', { name: 'Start interview session' }));
        expect(screen.queryByRole('button', { name: 'Mark as hired' })).not.toBeInTheDocument();
        for (let i = 0; i < 9; i++) fireEvent.click(screen.getByRole('button', { name: 'Next question' }));
        fireEvent.click(screen.getByRole('button', { name: 'Review answers' }));
        fireEvent.click(screen.getByRole('button', { name: 'Mark as hired' }));
        expect(api.mock.calls.some(([path]) => path === hirePath)).toBe(false);
        fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
        expect(screen.queryByRole('button', { name: 'Confirm hire' })).not.toBeInTheDocument();
        fireEvent.click(screen.getByRole('button', { name: 'Mark as hired' }));
        fireEvent.click(screen.getByRole('button', { name: 'Confirm hire' }));
        expect(await screen.findByText('Blair marked as hired.')).toBeVisible();
        expect(api).toHaveBeenCalledWith(hirePath, { method: 'PUT', body: '{"decision":"hired"}' });
        expect(screen.getByRole('link', { name: 'Download notes' })).toBeVisible();
    }

});
