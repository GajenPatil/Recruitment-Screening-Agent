import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { expect, test, vi } from 'vitest';
import Shortlist from './Shortlist';
import { api } from '../lib/api';

vi.mock('../lib/api', () => ({ api: vi.fn() }));

test('lists every candidate, shows gaps without scores, and saves only the decision the recruiter picks', async () => {
    const rows = [
        {candidate_id:'a', name:'Alex', recommended:true, status:'completed', gaps:[], decision:null},
        {candidate_id:'b', name:'Blair', recommended:false, status:'completed',
            gaps:[{name:'Automated testing', required:true, reason:'missing'}], decision:null},
        {candidate_id:'c', name:'Casey', recommended:false, status:null, gaps:[], decision:null},
    ];
    api.mockImplementation(async (path, options) => {
        if (path === '/jobs') return [{id:'job-1', title:'Engineer'}];
        if (path.endsWith('/shortlist-roster')) return structuredClone(rows);
        if (options?.method === 'PUT') {
            const target = rows.find(row => path.includes('/'+row.candidate_id+'/disposition'));
            target.decision = JSON.parse(options.body).decision;
            return {decision:target.decision};
        }
    });
    const client = new QueryClient({defaultOptions:{queries:{retry:false}}});
    render(<QueryClientProvider client={client}><MemoryRouter><Shortlist/></MemoryRouter></QueryClientProvider>);
    await screen.findByRole('option', {name:'Engineer'});
    fireEvent.change(screen.getByRole('combobox', {name:'Hiring role'}), {target:{value:'job-1'}});
    expect(await screen.findByText('Alex')).toBeInTheDocument();
    expect(screen.getByText('Blair')).toBeInTheDocument();
    expect(screen.getByText('Casey')).toBeInTheDocument();
    expect(screen.getByText('Automated testing (required)')).toBeInTheDocument();
    expect(screen.queryByText('Score', {exact:true})).not.toBeInTheDocument();
    expect(api.mock.calls.some(([, options]) => options?.method === 'PUT')).toBe(false);
    const hold = screen.getByRole('group',{name:'Decision for Alex'}).querySelector('button:last-child');
    fireEvent.click(hold);
    await waitFor(() => expect(hold).toHaveAttribute('aria-pressed','true'));
    expect(api).toHaveBeenCalledWith('/jobs/job-1/candidates/a/disposition', {method:'PUT', body:'{"decision":"hold"}'});
    expect(screen.getByRole('group',{name:'Decision for Casey'}).querySelector('button')).toBeDisabled();
});
