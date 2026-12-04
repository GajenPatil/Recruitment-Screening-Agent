import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import Analytics from './Analytics';
import { api } from '../lib/api';

vi.mock('../lib/api', () => ({ api: vi.fn() }));

test('shows screening quality and all four hiring outcomes and refreshes counts by role', async () => {
    api.mockImplementation(async path => {
        if (path === '/jobs') return [{ id: 'job-a', title: 'Platform engineer' }];
        if (path.startsWith('/analytics/overview')) {
            const scoped = path.includes('?job_id=job-a');
            return {
                jobs: scoped ? 1 : 3, candidates: 20, completed_screenings: scoped ? 0 : 25,
                verified_screenings: scoped ? 0 : 18,
                screenings_needing_review: scoped ? 0 : 7,
                candidates_needing_review: 2, human_decisions: scoped ? 1 : 7,
                decisions: [
                    { name: 'hired', value: scoped ? 1 : 3 }, { name: 'shortlisted', value: scoped ? 0 : 1 },
                    { name: 'hold', value: scoped ? 0 : 2 }, { name: 'rejected', value: scoped ? 0 : 1 },
                ],
            };
        }
        throw new Error('Unexpected route: ' + path);
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><Analytics/></QueryClientProvider>);
    const count = async () => (await screen.findByLabelText('Recruitment metrics')).querySelector('.analytics-hire-metric dd strong');
    await screen.findByLabelText('Screening result breakdown');
    expect(await count()).toHaveTextContent('3');
    const charts = screen.getByRole('heading', { name: 'Hiring outcomes' }).closest('.analytics-grid');
    expect(charts.nextElementSibling).toBe(screen.getByLabelText('Recruitment metrics'));
    expect(screen.getByRole('heading', { name: 'Screening quality' })).toBeVisible();
    expect(screen.getAllByRole('heading', { name: 'Hiring outcomes' })).toHaveLength(1);
    expect(screen.queryByRole('heading', { name: 'Pipeline activity' })).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Screening runs' })).not.toBeInTheDocument();
    expect(screen.getByText('72%')).toBeVisible();
    const breakdown = screen.getByLabelText('Screening result breakdown');
    expect(within(breakdown).getByText('Verified').closest('div')).toHaveTextContent('Verified18');
    expect(within(breakdown).getByText('Needs review').closest('div')).toHaveTextContent('Needs review7');
    const fills = [...breakdown.querySelectorAll('.analytics-share-row')];
    expect(fills.map(fill => Math.round(parseFloat(fill.style.getPropertyValue('--chart-share'))))).toEqual([72, 28]);
    const outcomeRows = () => [...screen.getByLabelText('Hiring decision breakdown').querySelectorAll('dd')];
    const chartValues = () => outcomeRows().map(row => row.textContent);
    expect(chartValues()).toEqual(['3', '1', '2', '1']);
    const outcomeChart = screen.getByLabelText('Hiring decision breakdown');
    expect(within(outcomeChart).getByText('Hired')).toBeVisible();
    expect(within(outcomeChart).getByText('Shortlisted')).toBeVisible();
    expect(within(outcomeChart).getByText('On hold')).toBeVisible();
    expect(within(outcomeChart).getByText('Rejected')).toBeVisible();
    expect(outcomeRows().map(row => Math.round(parseFloat(row.parentElement.style.getPropertyValue('--chart-share')))))
        .toEqual([43, 14, 29, 14]);
    await screen.findByRole('option', { name: 'Platform engineer' });
    expect(screen.queryByText('Hiring role')).not.toBeInTheDocument();
    const picker = screen.getByRole('combobox', { name: 'Job role' });
    expect(picker.closest('.card')).toContainElement(screen.getByRole('heading', { name: 'Hiring outcomes' }));
    expect(screen.getByRole('heading', { name: 'Screening quality' }).closest('.card')).toHaveTextContent('All roles');
    fireEvent.change(picker, { target: { value: 'job-a' } });
    expect(await screen.findByText(/No screening results yet/)).toBeVisible();
    expect(screen.getByText('Share of 1 recorded decision.')).toBeVisible();
    expect(screen.getByRole('combobox', { name: 'Job role' })).toBe(picker);
    expect(screen.getByRole('heading', { name: 'Screening quality' }).closest('.card')).toHaveTextContent('Platform engineer');
    expect(await count()).toHaveTextContent('1');
    expect(chartValues()).toEqual(['1', '0', '0', '0']);
    expect(api).toHaveBeenCalledWith('/analytics/overview?job_id=job-a');
});
