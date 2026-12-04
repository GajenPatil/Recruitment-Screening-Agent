import { fireEvent, render, screen } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import InterviewSession from './InterviewSession';

const pack = {
    schema_version: 1,
    job_title: 'Software Engineer',
    questions: [
        { category: 'technical', question: 'How do you test an API?' },
        { category: 'behavioral', question: 'How do you handle feedback?' },
    ],
};

test('keeps notes while navigating and exports the reviewed answers without sending them', () => {
    render(<InterviewSession pack={pack} onExit={vi.fn()}/>);
    const field = () => screen.getByRole('textbox', { name: 'Answer or notes' });
    expect(screen.getByRole('button', { name: 'Previous question' })).toBeDisabled();
    fireEvent.change(field(), { target: { value: 'I start with integration tests.' } });
    fireEvent.click(screen.getByRole('button', { name: 'Next question' }));
    expect(screen.getByRole('heading', { name: pack.questions[1].question })).toHaveFocus();
    expect(field()).toHaveValue('');
    fireEvent.click(screen.getByRole('button', { name: 'Previous question' }));
    expect(field()).toHaveValue('I start with integration tests.');
    fireEvent.click(screen.getByRole('button', { name: 'Next question' }));
    fireEvent.click(screen.getByRole('button', { name: 'Review answers' }));
    expect(screen.getByText('1 of 2 questions answered')).toBeVisible();
    expect(screen.getByText('Not answered')).toBeVisible();
    const link = screen.getByRole('link', { name: 'Download notes' });
    expect(link).toHaveAttribute('download', 'interview-notes.json');
    const exported = JSON.parse(decodeURIComponent(link.getAttribute('href').split(',')[1]));
    expect(exported.questions.map(item => item.answer)).toEqual(['I start with integration tests.', '']);
});

test('confirms before discarding notes when returning to questions', () => {
    const onExit = vi.fn();
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    try {
        render(<InterviewSession pack={pack} onExit={onExit}/>);
        fireEvent.change(screen.getByRole('textbox'), { target: { value: 'Notes' } });
        const back = screen.getByRole('button', { name: 'Back to interview questions' });
        fireEvent.click(back);
        expect(onExit).not.toHaveBeenCalled();
        confirm.mockReturnValue(true);
        fireEvent.click(back);
        expect(onExit).toHaveBeenCalledOnce();
    } finally {
        confirm.mockRestore();
    }
});