import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import App from './App';
beforeEach(() => localStorage.clear());
test('renders the evidence-first dashboard', () => {
    localStorage.setItem('refresh_token', 'test-refresh-token');
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><MemoryRouter><App /></MemoryRouter></QueryClientProvider>);
    expect(screen.getByText('Loading workspace…')).toBeInTheDocument();
});
test('redirects anonymous users to sign in', async () => {
    render(<MemoryRouter><App /></MemoryRouter>);
    expect(await screen.findByText('Recruiter sign in')).toBeInTheDocument();
});
import { beforeEach, expect, test } from 'vitest';
