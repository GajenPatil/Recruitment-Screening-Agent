import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, test } from 'vitest';
import { syntheticBiasAudit } from '../lib/biasAudit';
import BiasAudit from './BiasAudit';

test('summarizes both synthetic groups and includes scores of 100 in the final band', () => {
    const { groups, meanGap } = syntheticBiasAudit();
    expect(groups.map(group => group.count)).toEqual([12, 12]);
    expect(groups.map(group => group.distribution)).toEqual([[1, 3, 5, 3], [2, 4, 5, 1]]);
    expect(groups.map(group => group.median)).toEqual([80.5, 75.5]);
    expect(meanGap).toBeCloseTo(5.333333333333333);
});

test('shows a labeled, expandable demo with two accessible comparison tables', () => {
    render(<BiasAudit />);
    const summary = screen.getByText('Bias audit report');
    expect(summary.parentElement).not.toHaveAttribute('open');
    expect(within(summary).getByText('Synthetic demo')).toBeInTheDocument();
    fireEvent.click(summary);
    expect(summary.parentElement).toHaveAttribute('open');
    expect(screen.getByRole('table', { name: 'Score summary' })).toBeVisible();
    expect(screen.getByRole('table', { name: 'Profiles by score range' })).toBeVisible();
    expect(screen.getByText(/no real candidate data/i)).toBeVisible();
});