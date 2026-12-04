import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, Check, Download } from 'lucide-react';
import { Button, Card } from './ui';

export default function InterviewSession({ pack, onExit, candidateName, onHire, hireStatus = "idle" }) {
    const [step, setStep] = useState(0);
    const [answers, setAnswers] = useState(() => pack.questions.map(() => ''));
    const [review, setReview] = useState(false);
    const [confirmHire, setConfirmHire] = useState(false);
    const heading = useRef(null);
    const hirePending = hireStatus === 'pending';
    const count = pack.questions.length;
    const current = pack.questions[step];
    const answered = answers.filter(answer => answer.trim()).length;
    const notes = {
        ...pack,
        questions: pack.questions.map((item, index) => ({ ...item, answer: answers[index].trim() })),
    };
    const download = 'data:application/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(notes, null, 2));

    useEffect(() => { heading.current?.focus(); }, [step, review]);

    useEffect(() => {
        if (!answered) return;
        function warn(event) {
            event.preventDefault();
            event.returnValue = true;
        }
        window.addEventListener('beforeunload', warn);
        return () => window.removeEventListener('beforeunload', warn);
    }, [answered]);

    function exit() {
        if (!answered || window.confirm('Close this session? Notes not downloaded will be lost.')) onExit();
    }

    return (
        <section className="interview-session">
            <header className="page-head">
                <div><h1>Interview session</h1><p>{pack.job_title}{candidateName ? ' · ' + candidateName : ''}</p></div>
                <button type="button" className="button session-secondary" disabled={hirePending} onClick={exit}><ArrowLeft size={16} aria-hidden="true"/> Back to interview questions</button>
            </header>
            <Card className="session-panel">
                {review ? (
                    <>
                        <h2 className="session-question" tabIndex={-1} ref={heading}>Review interview notes</h2>
                        <p role="status" className="analytics-note">{answered} of {count} questions answered</p>
                        <div className="handoff-preview">
                            <ol>{notes.questions.map(({ question, answer }, index) => (
                                <li key={index}>
                                    <strong>{question}</strong>
                                    <p className="session-answer">{answer || 'Not answered'}</p>
                                </li>
                            ))}</ol>
                        </div>
                        <div className="session-actions">
                            <button type="button" className="button session-secondary" disabled={hirePending} onClick={() => setReview(false)}>
                                Edit answers
                            </button>
                            <a href={download} download="interview-notes.json" className="button"><Download size={16} aria-hidden="true"/> Download notes</a>
                        </div>
                        {onHire && <section className="session-decision" aria-labelledby="session-decision-title">
                            <h3 id="session-decision-title">Hiring decision</h3>
                            {hireStatus === 'success'
                                ? <p role="status" className="session-hired"><Check size={16} aria-hidden="true"/> {candidateName || 'Candidate'} marked as hired.</p>
                                : confirmHire
                                    ? <>
                                        <p>Mark {candidateName || 'this candidate'} as hired? This updates RecruitAI only. No offer or message is sent.</p>
                                        {hireStatus === 'error' && <p role="alert" className="form-error">Could not save the hiring decision. Please try again.</p>}
                                        <div className="session-decision-actions">
                                            <button type="button" className="button" disabled={hirePending} onClick={onHire}>{hirePending ? 'Saving…' : 'Confirm hire'}</button>
                                            <button type="button" className="button session-secondary" disabled={hirePending} onClick={() => setConfirmHire(false)}>Cancel</button>
                                        </div>
                                    </>
                                    : <>
                                        <p>Record your decision after reviewing the interview.</p>
                                        <button type="button" className="button session-secondary" onClick={() => setConfirmHire(true)}>Mark as hired</button>
                                    </>}
                        </section>}
                    </>
                ) : (
                    <>
                        <div className="session-progress">
                            <span role="status">Question {step + 1} of {count}</span>
                            <span className="badge">{current.category === 'technical' ? 'Technical' : 'HR and behavioral'}</span>
                        </div>
                        <progress className="session-progress-bar" aria-label="Interview progress" value={step + 1} max={count}/>
                        <h2 className="session-question" tabIndex={-1} ref={heading}>{current.question}</h2>
                        <div className="stack-form">
                            <label>Answer or notes
                                <textarea value={answers[step]} maxLength={4000} aria-describedby="session-notes-hint" onChange={event => {
                                    const value = event.target.value;
                                    setAnswers(existing => existing.map((item, index) => index === step ? value : item));
                                }}/>
                            </label>
                        </div>
                        <p id="session-notes-hint" className="session-notes-hint">Download your notes before leaving. They aren’t saved or scored automatically.</p>
                        <div className="session-actions">
                            <button type="button" className="button session-secondary" disabled={step === 0}
                                onClick={() => setStep(value => value - 1)}><ArrowLeft size={16} aria-hidden="true"/> Previous question</button>
                            <Button type="button" onClick={() => {
                                if (step === count - 1) setReview(true);
                                else setStep(value => value + 1);
                            }}>{step === count - 1 ? 'Review answers' : 'Next question'} <ArrowRight size={16} aria-hidden="true"/></Button>
                        </div>
                    </>
                )}
            </Card>
        </section>
    );
}