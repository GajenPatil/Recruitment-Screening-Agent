import { fireEvent, render, screen } from '@testing-library/react';
import { expect, test } from 'vitest';
import InterviewHandoff from './InterviewHandoff';

test('previews and exports only the role and reviewed question fields', () => {
    render(<InterviewHandoff jobTitle=" Software Engineer " questions={[
        { category: 'technical', question: 'How do you test an API?', rationale: 'private rationale',
            candidate_id: 'private-id', evidence_chunk_ids: ['private-evidence'] },
        { category: 'behavioral', question: 'How do you handle feedback?' },
        { category: 'unknown', question: 'Should never be included.' },
    ]}/>);
    const summary = screen.getByText('Interview handoff');
    expect(summary.parentElement).not.toHaveAttribute('open');
    fireEvent.click(summary);
    expect(screen.getByText('How do you test an API?')).toBeVisible();
    expect(screen.getByText('How do you handle feedback?')).toBeVisible();
    const link = screen.getByRole('link', { name: 'Download interview pack' });
    expect(link).toHaveAttribute('download', 'interview-handoff.json');
    expect(JSON.parse(decodeURIComponent(link.getAttribute('href').split(',')[1]))).toEqual({
        schema_version: 1,
        job_title: 'Software Engineer',
        questions: [
            { category: 'technical', question: 'How do you test an API?' },
            { category: 'behavioral', question: 'How do you handle feedback?' },
        ],
    });
});

test('does not offer an export until a role and questions are available', () => {
    const { rerender } = render(<InterviewHandoff jobTitle="Engineer" questions={[]}/>);
    expect(screen.queryByText('Interview handoff')).not.toBeInTheDocument();
    rerender(<InterviewHandoff jobTitle="" questions={[{ category: 'technical', question: 'Why?' }]}/>);
    expect(screen.queryByText('Interview handoff')).not.toBeInTheDocument();
});