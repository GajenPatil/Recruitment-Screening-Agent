import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { RefreshCw } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import InterviewHandoff from '../components/InterviewHandoff';
import InterviewSession from '../components/InterviewSession';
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
    const [params, setParams] = useSearchParams();
    const [session, setSession] = useState(null);
    const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => api('/jobs') });
    const requestedJobId = params.get('job');
    const jobId = jobs.data?.some(job => job.id === requestedJobId)
        ? requestedJobId : jobs.data?.length === 1 ? jobs.data[0].id : '';
    const candidates = useQuery({ queryKey: ['candidates', jobId], queryFn: () => api(`/candidates?job_id=${jobId}`), enabled: Boolean(jobId) });
    const shortlisted = useQuery({ queryKey: ['shortlisted-comparison', jobId, 100], queryFn: () => api(`/jobs/${jobId}/shortlisted-comparison?limit=100`), enabled: Boolean(jobId) });
    const interviewCandidates = useMemo(() => {
        const shortlistedIds = new Set((shortlisted.data ?? []).map(item => item.candidate_id));
        return (candidates.data ?? []).filter(candidate => shortlistedIds.has(candidate.id));
    }, [candidates.data, shortlisted.data]);
    const requestedCandidateId = params.get('candidate');
    const candidateId = interviewCandidates.some(candidate => candidate.id === requestedCandidateId)
        ? requestedCandidateId : interviewCandidates.length === 1 ? interviewCandidates[0].id : '';
    const sets = useQuery({
        queryKey: ['interview-questions', jobId, candidateId],
        queryFn: () => api('/jobs/' + jobId + '/candidates/' + candidateId + '/interview-questions'),
        enabled: Boolean(jobId && candidateId),
        retry: false,
    });
    const generate = useMutation({
        mutationFn: ({ role, candidate }) =>
            api('/jobs/' + role + '/candidates/' + candidate + '/interview-questions', { method: 'POST' }),
        onSuccess: (pack, { role, candidate }) =>
            queryClient.setQueryData(['interview-questions', role, candidate], history => [...(history ?? []), pack]),
    });
    const hire = useMutation({
        mutationFn: async ({ role, candidate }) => {
            const result = await api('/jobs/' + role + '/candidates/' + candidate + '/disposition', {
                method: 'PUT', body: JSON.stringify({ decision: 'hired' }),
            });
            if (result?.decision !== 'hired') throw new Error('Hiring status was not confirmed.');
            return result;
        },
        onSuccess: (_, { role, candidate }) => {
            queryClient.setQueryData(['shortlist-roster', role], rows => rows?.map(row =>
                row.candidate_id === candidate ? { ...row, decision: 'hired' } : row));
            void Promise.all([
                queryClient.invalidateQueries({ queryKey: ['shortlist-roster', role] }),
                queryClient.invalidateQueries({ queryKey: ['shortlist', role] }),
                queryClient.invalidateQueries({ queryKey: ['shortlisted-comparison', role] }),
                queryClient.invalidateQueries({ queryKey: ['analytics'] }),
                queryClient.invalidateQueries({ queryKey: ['screening-results'] }),
            ]);
        },
    });
    const questions = sets.data?.at(-1)?.questions ?? [];
    const behavioral = questions.filter(item => item.category === 'behavioral').slice(0, 5);
    const technical = questions.filter(item => item.category === 'technical').slice(0, 5);
    const completePack = behavioral.length === 5 && technical.length === 5;
    // Open with a behavioral prompt, then alternate without changing saved content.
    const mixedQuestions = Array.from({ length: Math.max(behavioral.length, technical.length) },
        (_, index) => [behavioral[index], technical[index]].filter(Boolean)).flat();
    const candidateName = String(interviewCandidates.find(candidate => candidate.id === candidateId)?.profile.name
        ?? 'Selected candidate').replaceAll('_', ' ');
    const loadingCandidates = Boolean(jobId && (candidates.isLoading || shortlisted.isLoading));
    const selectionFailed = jobs.isError || candidates.isError || shortlisted.isError;
    const generating = generate.isPending;
    const selectionReady = Boolean(candidateId && !selectionFailed && sets.isSuccess);
    const shortlistUrl = '/shortlist?job=' + encodeURIComponent(jobId);
    const generateQuestions = () => generate.mutate({ role: jobId, candidate: candidateId });

    if (session) return <InterviewSession
        pack={session.pack}
        candidateName={session.name}
        onExit={() => setSession(null)}
        onHire={() => hire.mutate({ role: session.role, candidate: session.candidate })}
        hireStatus={hire.status}
    />;

    return (
        <div className="interviews-page">
            <header className="page-head">
                <div>
                    <h1>Interview questions</h1>
                    <p>Review candidate-specific questions and run a structured interview.</p>
                </div>

            </header>
            <Card className="interview-controls">
                <label>Hiring role
                    <select value={jobId} disabled={jobs.isPending || generate.isPending} onChange={event => {
                        setParams(event.target.value ? { job: event.target.value } : {});
                        generate.reset();
                    }}>
                        <option value="">Select a job</option>
                        {jobs.data?.map(job => <option value={job.id} key={job.id}>{job.title}</option>)}
                    </select>
                </label>
                <label>Shortlisted candidate
                    <select value={candidateId} disabled={!interviewCandidates.length || generate.isPending}
                        onChange={event => { setParams({ job: jobId, candidate: event.target.value }); generate.reset(); }}>
                        <option value="" disabled>{loadingCandidates ? 'Loading candidates…' : 'Select a shortlisted candidate'}</option>
                        {interviewCandidates.map(candidate => (
                            <option value={candidate.id} key={candidate.id}>
                                {String(candidate.profile.name ?? 'Unnamed candidate').replaceAll('_', ' ')}
                            </option>
                        ))}
                    </select>
                </label>
                {selectionReady && <button type="button" className="button interview-generate" disabled={generating} onClick={generateQuestions}>
                    <RefreshCw size={16} aria-hidden="true"/> {generating ? 'Preparing questions…' : completePack ? 'Regenerate questions' : 'Generate questions'}
                </button>}
            </Card>
            {selectionFailed ? <EmptyState title="Could not load interview setup" detail="Check your connection, then refresh the page."/>
                : jobs.isPending ? <p className="loading" role="status">Loading hiring roles…</p>
                : !jobs.data?.length ? <Card><h2>No hiring roles yet</h2><p>Create a job before preparing interviews.</p><Link className="text-button" to="/jobs">Open jobs</Link></Card>
                : !jobId ? <EmptyState title="Start with a hiring role" detail="Choose a role above to see who’s ready for an interview."/>
                : loadingCandidates ? <p className="loading" role="status">Loading shortlisted candidates…</p>
                : !interviewCandidates.length ? <Card><h2>No candidates ready for interviews</h2><p>Shortlist a candidate with a verified screening result first.</p><Link className="text-button" to={shortlistUrl}>Open shortlist</Link></Card>
                : !candidateId ? <EmptyState title="Choose a candidate" detail="Pick a shortlisted candidate to see their interview questions."/>
                : sets.isError ? <div className="form-error" role="alert">Could not load saved questions. <button className="text-button" onClick={() => sets.refetch()}>Try again</button></div>
                : generate.isError ? <div className="form-error" role="alert">Could not prepare questions. <button className="text-button" onClick={generateQuestions}>Try again</button></div>
                : generating || sets.isLoading ? <p className="loading" role="status">{generating ? 'Preparing interview questions…' : 'Loading saved questions…'}</p>
                : !completePack ? <EmptyState title="Ready to prepare questions" detail="Use Generate questions to prepare a mix of technical and behavioral prompts."/>
                : null}

            {selectionReady && completePack && !generating && (
                <InterviewHandoff
                    key={sets.data?.at(-1)?.id ?? candidateId}
                    onStart={pack => {
                        hire.reset();
                        setSession({ pack, role: jobId, candidate: candidateId, name: candidateName });
                    }}
                    jobTitle={jobs.data?.find(job => job.id === jobId)?.title}
                    questions={mixedQuestions.map(item => ({ category: item.category, question: questionText(item) }))}
                />
            )}

            {mixedQuestions.length > 0 && (
                <section className="interview-group interview-guide" aria-labelledby="interview-guide-title">
                    <div className="review-heading">
                        <div><h2 id="interview-guide-title">Interview guide</h2><p>{candidateName}</p></div>
                        <span className="review-count">{mixedQuestions.length} questions</span>
                    </div>
                    <ol className="interview-question-list" role="list" aria-label="Interview questions">
                        {mixedQuestions.map((item, index) => (
                            <li key={`${item.question}-${index}`}>
                                <span className="question-number" aria-hidden="true">{String(index + 1).padStart(2, '0')}</span>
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
            )}
        </div>
    );
}
