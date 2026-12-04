import { fireEvent, render, screen } from '@testing-library/react';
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
test('protects direct workspace links for anonymous users', async () => {
    render(<MemoryRouter initialEntries={['/screening']}><App /></MemoryRouter>);
    expect(await screen.findByRole('heading', { name: 'Sign in', level: 1 })).toBeInTheDocument();
});
test('account creation replaces the homepage copy without replacing the illustration', async () => {
    render(<MemoryRouter><App /></MemoryRouter>);
    expect(screen.getAllByRole('link')).toHaveLength(2);
    expect(screen.queryByText('Screening results')).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Sign in' })).toHaveAttribute('href', '/?account=signin');
    const illustration = document.querySelector('.welcome-illustration');
    fireEvent.click(screen.getByRole('link', { name: 'Create account' }));
    expect(await screen.findByRole('heading', { name: 'Create an account', level: 1 })).toHaveFocus();
    expect(document.querySelector('.welcome-intro')).not.toBeInTheDocument();
    expect(document.querySelector('.welcome-illustration')).toBe(illustration);
    expect(screen.getByLabelText('Password')).toHaveAttribute('autocomplete', 'new-password');
    fireEvent.click(screen.getByRole('button', { name: 'Close account form' }));
    expect(await screen.findByRole('link', { name: 'Create account' })).toHaveFocus();
});

import { beforeEach, expect, test } from 'vitest';
