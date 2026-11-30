import { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { RefreshCw } from 'lucide-react';
import { Card, EmptyState } from '../components/ui';
import { api } from '../lib/api';

function questionText(item) {
    if (item.category !== 'technical') return item.question;
    // Older saved questions embedded long resume excerpts or rubric descriptions.
    if (item.question.includes('explain the technical decisions behind this resume evidence:')) {
        return `Walk me through a project where you applied ${item.competency}. What did you implement, and how did you verify that it worked?`;
    }
    if (item.question.startsWith('This role requires ') && item.question.includes('a realistic task involving this requirement')) {
        return `How would you approach a task that requires ${item.competency}? Describe your first steps and how you would test the result.`;
    }
    return item.question;
}
export default function Interviews() {
    const queryClient = useQueryClient();
    const [jobId, setJobId] = useState('');
    const [candidateId, setCandidateId] = useState('');
    const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => api('/jobs') });
    const candidates = useQuery({ queryKey: ['candidates', jobId], queryFn: () => api(`/candidates?job_id=${jobId}`), enabled: Boolean(jobId) });
    const shortlisted = useQuery({ queryKey: ['shortlisted-comparison', jobId, 100], queryFn: () => api(`/jobs/${jobId}/shortlisted-comparison?limit=100`), enabled: Boolean(jobId) });
    const interviewCandidates = useMemo(() => {
        const shortlistedIds = new Set((shortlisted.data ?? []).map(item => item.candidate_id));
        return (candidates.data ?? []).filter(candidate => shortlistedIds.has(candidate.id));
    }, [candidates.data, shortlisted.data]);
    const sets = useQuery({
        queryKey: ['interview-questions', jobId, candidateId],
        queryFn: async () => {
            const history = await api(`/jobs/${jobId}/candidates/${candidateId}/interview-questions`);
            const latest = history.at(-1);
            const complete = latest
                && latest.questions.filter(item => item.category === 'behavioral').length >= 5
                && latest.questions.filter(item => item.category === 'technical').length >= 5;
            if (complete)
                return history;
            const generated = await api(`/jobs/${jobId}/candidates/${candidateId}/interview-questions`, { method: 'POST' });
            return [...history, generated];
        },
        enabled: Boolean(candidateId && interviewCandidates.some(candidate => candidate.id === candidateId)),
        retry: false,
    });
    const generate = useMutation({
        mutationFn: () => api(`/jobs/${jobId}/candidates/${candidateId}/interview-questions`, { method: 'POST' }),
        onSuccess: () => queryClient.invalidateQueries({ queryKey: ['interview-questions', jobId, candidateId] }),
    });
    useEffect(() => {
        if (jobId && !candidateId && interviewCandidates.length)
            setCandidateId(interviewCandidates[0].id);
    }, [jobId, candidateId, interviewCandidates]);
    const questions = sets.data?.at(-1)?.questions ?? [];
    const groups = [
        ['HR and behavioral', questions.filter(item => item.category === 'behavioral')],
        ['Technical', questions.filter(item => item.category === 'technical')],
    ];
    const loadingCandidates = Boolean(jobId && (candidates.isLoading || shortlisted.isLoading));
    const selectionFailed = jobs.isError || candidates.isError || shortlisted.isError;
    const generating = sets.isLoading || generate.isPending;

    return (
        <>
            <header className="page-head">
                <div>
                    <h1>Interview questions</h1>
                    <p>Prepare a structured interview pack with 5 HR and 5 technical questions.</p>
                </div>
                <button className="button" disabled={!questions.length || generating} onClick={() => generate.mutate()}>
                    <RefreshCw size={16} aria-hidden="true"/> {generate.isPending ? 'Regenerating…' : 'Regenerate questions'}
                </button>
            </header>
            <Card className="interview-controls">
                <label>Hiring role
                    <select value={jobId} disabled={generate.isPending} onChange={event => {
                        setJobId(event.target.value);
                        setCandidateId('');
                        generate.reset();
                    }}>
                        <option value="">Select a job</option>
                        {jobs.data?.map(job => <option value={job.id} key={job.id}>{job.title}</option>)}
                    </select>
                </label>
                <label>Shortlisted candidate
                    <select value={candidateId} disabled={!interviewCandidates.length || generate.isPending}
                        onChange={event => { setCandidateId(event.target.value); generate.reset(); }}>
                        <option value="" disabled>{loadingCandidates ? 'Loading candidates…' : 'Select a shortlisted candidate'}</option>
                        {interviewCandidates.map(candidate => (
                            <option value={candidate.id} key={candidate.id}>
                                {String(candidate.profile.name ?? 'Unnamed candidate').replaceAll('_', ' ')}
                            </option>
                        ))}
                    </select>
                </label>
            </Card>
            {selectionFailed ? <EmptyState title="Could not load jobs or candidates" detail="Check your connection, then refresh the page."/>
                : !jobId ? <EmptyState title="Choose a hiring role" detail="Select a job to open its shortlisted candidates."/>
                : loadingCandidates ? <div className="loading" role="status">Loading shortlisted candidates…</div>
                : !interviewCandidates.length ? <EmptyState title="No shortlisted candidates" detail="Shortlist a screened candidate before preparing interview questions."/>
                : generate.isError || sets.isError ? (
                    <div className="form-error" role="alert">
                        Questions could not be prepared. Confirm the candidate has completed screening.
                        {sets.isError && <button className="text-button" onClick={() => sets.refetch()}>Try again</button>}
                    </div>
                ) : generating ? <div className="loading" role="status">Preparing interview questions…</div>
                : sets.isSuccess && !questions.length ? <EmptyState title="No interview questions available" detail="Check this candidate’s screening results before trying again."/>
                : null}

            {groups.filter(([, items]) => items.length).map(([label, items]) => (
                <section className="interview-group" key={label}>
                    <div className="section-title"><h2>{label}</h2><span className="badge">{items.length} questions</span></div>
                    <ol className="interview-question-list">
                        {items.map((item, index) => (
                            <li key={`${item.question}-${index}`}>
                                <span className="question-number" aria-hidden="true">{index + 1}</span>
                                <div>
                                    <h3>{questionText(item)}</h3>
                                    {item.competency && <p className="interview-competency">{item.competency}</p>}
                                    {item.rationale && <details>
                                        <summary>Why ask this question?</summary>
                                        <p>{item.rationale}</p>
                                    </details>}
                                </div>
                            </li>
                        ))}
                    </ol>
                </section>
            ))}
        </>
    );
}
