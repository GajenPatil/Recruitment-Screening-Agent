import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronDown, FileText, Play, RefreshCw, Trash2 } from 'lucide-react';
import { Badge, Card, EmptyState } from '../components/ui';
import { api } from '../lib/api';

function inProgress(status) {
    return status === 'created' || status === 'processing';
}

function StatusBadge({ status }) {
    const tone = status === 'completed' ? 'good' : ['failed', 'partial', 'needs_human_review', 'incomplete'].includes(status) ? 'warn' : 'neutral';
    const label = status === 'created' ? 'Queued' : status === 'needs_human_review' ? 'Incomplete evaluation' : status.replaceAll('_', ' ');
    return <Badge tone={tone}>{label.charAt(0).toUpperCase() + label.slice(1)}</Badge>;
}

function scoreAssessment(score) {
    const value = Number(score);
    if (value >= 90) return 'Exceptional match';
    if (value >= 75) return 'Strong match';
    if (value >= 60) return 'Good potential';
    if (value >= 40) return 'Partial match';
    return 'Limited match';
}

function isQuotaLimited(result) {
    return result.reviewer_findings?.some(finding => finding.code === 'provider_rate_limited');
}

function reviewerRationale(result, rationale) {
    if (result.status === 'needs_human_review') {
        return 'This score is provisional because the evidence review did not complete. Use "Retry unverified" to try again without scoring verified candidates.';
    }
    return rationale;
}

export default function Screening() {
    const queryClient = useQueryClient();
    const [jobId, setJobId] = useState('');
    const [rubricId, setRubricId] = useState('');
    const [selectedCandidates, setSelectedCandidates] = useState([]);
    const [runId, setRunId] = useState('');
    const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => api('/jobs') });
    const candidates = useQuery({
        queryKey: ['candidates', jobId],
        queryFn: () => api(`/candidates?job_id=${jobId}`),
        enabled: Boolean(jobId),
    });
    const rubrics = useQuery({
        queryKey: ['rubrics', jobId],
        queryFn: () => api(`/jobs/${jobId}/rubrics`),
        enabled: Boolean(jobId),
    });
    const runs = useQuery({
        queryKey: ['screening-runs', jobId],
        queryFn: () => api(`/screening-runs?job_id=${jobId}`),
        enabled: Boolean(jobId),
        refetchInterval: query => query.state.data?.some(run => inProgress(run.status)) ? 3000 : 12000,
    });
    const history = runs.data ?? [];
    const activeRun = history.find(run => run.id === runId) ?? history[0];
    const results = useQuery({
        queryKey: ['screening-results', activeRun?.id, activeRun?.status],
        queryFn: () => api(`/screening-runs/${activeRun.id}/results`),
        enabled: Boolean(activeRun),
        refetchInterval: inProgress(activeRun?.status) ? 3000 : false,
    });

    async function refreshRuns(run, role) {
        if (run) setRunId(run.id);
        await Promise.all([
            queryClient.invalidateQueries({ queryKey: ['screening-runs', role] }),
            queryClient.invalidateQueries({ queryKey: ['rubrics', role] }),
        ]);
    }

    const manual = useMutation({
        mutationFn: payload => api('/screening-runs', { method: 'POST', body: JSON.stringify(payload) }),
        onSuccess: (run, payload) => refreshRuns(run, payload.job_id),
    });
    const automatic = useMutation({
        mutationFn: ({ role, rescore, retry }) => api(
            `/jobs/${role}/screen-unscored${retry ? '?retry_unverified=true' : rescore ? '?rescore=true' : ''}`,
            { method: 'POST' },
        ),
        onSuccess: (run, { role }) => refreshRuns(run, role),
    });

    const deleteRun = useMutation({
        mutationFn: ({ id }) => api(`/screening-runs/${id}`, { method: 'DELETE' }),
        onSuccess: async (_, { id, role }) => {
            await queryClient.cancelQueries({ queryKey: ['screening-runs', role] });
            queryClient.setQueryData(['screening-runs', role], current => current?.filter(run => run.id !== id));
            setRunId(current => current === id ? '' : current);
            queryClient.removeQueries({ queryKey: ['screening-results', id] });
            await Promise.all([
                queryClient.invalidateQueries({ queryKey: ['screening-runs', role] }),
                queryClient.invalidateQueries({ queryKey: ['shortlist-roster', role] }),
                queryClient.invalidateQueries({ queryKey: ['shortlist', role] }),
                queryClient.invalidateQueries({ queryKey: ['shortlisted-comparison', role] }),
                queryClient.invalidateQueries({ queryKey: ['analytics'] }),
                queryClient.invalidateQueries({ queryKey: ['candidates'] }),
                queryClient.invalidateQueries({ queryKey: ['candidate-detail'] }),
            ]);
        },
    });

    const queueing = automatic.isPending || manual.isPending;
    const scoring = history.some(run => inProgress(run.status));
    const roster = candidates.data ?? [];
    const names = new Map(roster.map(candidate => [candidate.id, String(candidate.profile.name ?? 'Unnamed candidate').replaceAll('_', ' ')]));
    const approved = (rubrics.data ?? []).filter(rubric => rubric.status === 'approved');
    const activeRubric = rubrics.data?.find(rubric => rubric.id === activeRun?.rubric_id);
    const criteria = new Map((activeRubric?.criteria ?? []).map(criterion => [criterion.id, criterion]));
    const selectedIds = selectedCandidates.filter(id => names.has(id));
    const quotaBlocked = results.data?.filter(isQuotaLimited).length ?? 0;

    function selectJob(role) {
        setJobId(role);
        setRubricId('');
        setSelectedCandidates([]);
        setRunId('');
        automatic.reset();
        manual.reset();
        if (role) automatic.mutate({ role });
    }

    function toggleCandidate(id) {
        setSelectedCandidates(current => current.includes(id) ? current.filter(item => item !== id) : [...current, id]);
    }

    return (
        <div className="screening-page">
            <header className="page-head">
                <div>
                    <h1>Screening results</h1>
                    <p>Review verified scores, check resume evidence, and track screening runs.</p>
                </div>
            </header>

            <Card className="screening-workspace">
                <div className="screening-toolbar">
                    <label>Hiring role
                        <select value={jobId} disabled={jobs.isLoading || queueing} onChange={event => selectJob(event.target.value)}>
                            <option value="">{jobs.isLoading ? 'Loading jobs…' : 'Select a job'}</option>
                            {jobs.data?.map(job => <option key={job.id} value={job.id}>{job.title}</option>)}
                        </select>
                    </label>
                    <div className="screening-toolbar-actions" role="group" aria-label="Screening actions">
                        <button type="button" className="button screening-retry" disabled={!jobId || !roster.length || queueing || scoring} onClick={() => automatic.mutate({ role: jobId, retry: true })}>
                            <Play size={16} aria-hidden="true"/> Retry unverified
                        </button>
                        <button type="button" className="button screening-rescore" disabled={!jobId || !roster.length || queueing || scoring} onClick={() => automatic.mutate({ role: jobId, rescore: true })}>
                            <RefreshCw size={16} aria-hidden="true"/> Rescore all
                        </button>
                    </div>
                </div>
                <p className="screening-toolbar-help">
                    {!jobId ? 'Select a job to review results and manage screening.'
                        : 'Retry unverified skips verified results. Rescore all recalculates scores against the current rubric.'}
                </p>
                {jobs.isError && <p className="form-error" role="alert">Could not load jobs. <button className="text-button" onClick={() => jobs.refetch()}>Try again</button></p>}
                {candidates.isError && <p className="form-error" role="alert">Could not load candidates. <button className="text-button" onClick={() => candidates.refetch()}>Try again</button></p>}
                {automatic.isPending && <p className="screening-note" role="status">{automatic.variables.rescore ? 'Queueing scores…' : 'Checking for unscored resumes…'}</p>}
                {automatic.isSuccess && (automatic.variables.rescore || automatic.variables.retry) && !automatic.data && <p className="screening-note" role="status">{automatic.variables.retry ? 'No unverified resumes are ready to retry.' : 'No eligible candidates were available to score.'}</p>}
                {automatic.isError && <p className="form-error" role="alert">Could not start automatic scoring. <button className="text-button" onClick={() => automatic.mutate(automatic.variables)}>Try again</button></p>}

                {jobId && <details className="screening-manual">
                    <summary>Run screening for selected candidates</summary>
                    <form className="stack-form" onSubmit={event => {
                        event.preventDefault();
                        if (!queueing && !scoring && rubricId && selectedIds.length > 0 && selectedIds.length <= 500) {
                            manual.mutate({ job_id: jobId, rubric_id: rubricId, candidate_ids: selectedIds });
                        }
                    }}>
                        <label>Approved rubric
                            <select required value={rubricId} onChange={event => setRubricId(event.target.value)}>
                                <option value="">{rubrics.isLoading ? 'Loading rubrics…' : 'Select a rubric'}</option>
                                {approved.map(rubric => <option value={rubric.id} key={rubric.id}>Version {rubric.version}</option>)}
                            </select>
                        </label>
                        {rubrics.isError && <p role="alert">Could not load rubrics. <button type="button" className="text-button" onClick={() => rubrics.refetch()}>Try again</button></p>}
                        <div className="section-title">
                            <h3>Candidates · {selectedIds.length} selected</h3>
                            {roster.length > 0 && <button type="button" className="text-button" onClick={() =>
                                setSelectedCandidates(selectedIds.length ? [] : roster.slice(0, 500).map(candidate => candidate.id))
                            }>{selectedIds.length ? 'Clear selection' : roster.length > 500 ? 'Select first 500' : 'Select all'}</button>}
                        </div>
                        <div className="screening-candidate-list">
                            {roster.map(candidate => <label className="check-row" key={candidate.id}>
                                <input type="checkbox" checked={selectedIds.includes(candidate.id)} onChange={() => toggleCandidate(candidate.id)}/>
                                <span>{names.get(candidate.id)}</span>
                            </label>)}
                            {!roster.length && <p className="screening-note">No processed candidates for this job.</p>}
                        </div>
                        {selectedIds.length > 500 && <p role="alert">Select up to 500 candidates per manual run.</p>}
                        <button className="button" disabled={queueing || scoring || !rubricId || !selectedIds.length || selectedIds.length > 500}>
                            {manual.isPending ? 'Starting…' : 'Start manual run'}
                        </button>
                        {manual.isError && <p className="form-error" role="alert">Could not start the manual run. Check the rubric and candidate selection.</p>}
                    </form>
                </details>}
            </Card>

            {!jobId ? <EmptyState title="Choose a hiring role" detail="Select a job to see its runs and scores."/> : (<>
                {activeRun && <div className="evaluation-context" aria-label="Evaluation context"><span><small>Job</small><strong>{jobs.data?.find(job => job.id === jobId)?.title}</strong></span><span><small>Rubric</small><strong>Version {activeRubric?.version ?? '—'}</strong></span><span><small>Screening mode</small><strong>Blind</strong></span><span><small>Retrieval</small><strong>{(activeRun.retrieval_mode ?? 'pending').replaceAll('_', ' ')}</strong></span><span><small>Status</small><StatusBadge status={activeRun.status}/></span></div>}
                <div className="screening-columns">
                    <Card>
                        <h2>Run history</h2>
                        <p className="screening-note">Select a run to view its results.</p>
                        {deleteRun.variables?.role === jobId && deleteRun.isError
                            && <p className="form-error" role="alert">{deleteRun.error.message || 'Could not delete the run.'}</p>}
                        {deleteRun.variables?.role === jobId && deleteRun.isSuccess
                            && <p className="screening-note" role="status">Run deleted.</p>}
                        {runs.isLoading ? <p className="screening-note" role="status">Loading runs…</p>
                            : runs.isError ? <p role="alert">Could not load runs. <button className="text-button" onClick={() => runs.refetch()}>Try again</button></p>
                            : !history.length ? <p className="screening-note">No runs yet for this job.</p>
                            : <div className="screening-run-list">
                                {history.map(run => (
                                    <div className="screening-run-row" key={run.id}>
                                        <button className="screening-run-select" type="button" aria-pressed={activeRun?.id === run.id} onClick={() => setRunId(run.id)}>
                                            <strong>{run.candidate_count} {run.candidate_count === 1 ? 'candidate' : 'candidates'}</strong>
                                            <span className="screening-run-meta">
                                                <small>Run {run.id.slice(0, 8)}</small>
                                                <StatusBadge status={run.status}/>
                                            </span>
                                        </button>
                                        {!inProgress(run.status) && <button
                                            type="button"
                                            className="screening-run-delete"
                                            aria-label={`Delete run ${run.id.slice(0, 8)}`}
                                            title="Delete run"
                                            disabled={deleteRun.isPending}
                                            onClick={() => {
                                                if (window.confirm(`Delete run ${run.id.slice(0, 8)} and its results? This also clears Shortlist or Hold entries that lose their supporting evaluation. Resumes and candidate profiles will be kept. This cannot be undone.`)) {
                                                    deleteRun.mutate({ id: run.id, role: jobId });
                                                }
                                            }}
                                        ><Trash2 size={16} aria-hidden="true"/></button>}
                                    </div>
                                ))}
                            </div>}
                    </Card>
                    <Card>
                        <div className="section-title">
                            <div><h2>Ranked results</h2><p>Expand a candidate to review the score breakdown and shortlist manually.</p></div>
                            {activeRun && <StatusBadge status={activeRun.status}/>}
                        </div>
                        {activeRun && inProgress(activeRun.status) && <p className="screening-note" role="status">
                            {activeRun.processed_count == null
                                ? 'Scoring resumes.'
                                : `Screened ${activeRun.processed_count} of ${activeRun.candidate_count} resumes.`}
                            {' Results update automatically.'}
                        </p>}
                        {activeRun?.status === 'failed' && <p className="form-error" role="alert">This run failed. Use Retry unverified to try again.</p>}
                        {quotaBlocked > 0 && <p className="form-error" role="status">
                            AI request limit reached. No score was saved for {quotaBlocked} {quotaBlocked === 1 ? 'candidate' : 'candidates'}.
                            {' '}Use <strong>Retry unverified</strong> when AI scoring is available. No re-upload is needed.
                        </p>}
                        {activeRun?.status === 'partial' && <p className="screening-note">Some candidates could not be scored in this run.</p>}
                        {results.data?.length > 0 && <p className="screening-note">
                            {results.data.filter(result => result.status === 'completed').length} verified
                            {' · '}{results.data.filter(result => result.status === 'needs_human_review').length} needs review
                        </p>}
                        {results.isError ? <p role="alert">Could not load results. <button className="text-button" onClick={() => results.refetch()}>Try again</button></p>
                            : results.isLoading ? <p className="screening-note" role="status">Loading scores…</p>
                            : results.data?.length ? <div className="screening-ranked-list">
                                {results.data.map(result => <CandidateScore key={result.candidate_id}
                                    result={result} name={names.get(result.candidate_id) ?? 'Candidate'} criteria={criteria}/>)}
                            </div> : (!activeRun || !inProgress(activeRun.status)) && <p className="screening-note">No scores are available for this run.</p>}
                    </Card>
                </div>
            </>)}
        </div>
    );
}

function CandidateScore({ result, name, criteria }) {
    const quotaLimited = isQuotaLimited(result);
    return <details className="screening-candidate-score">
        <summary>
            <span className="rank">{result.rank ? `#${result.rank}` : '—'}</span>
            <span className="screening-score-name">
                <strong>{name}</strong>
                <small>{quotaLimited ? 'Waiting for AI scoring' : result.provisional ? 'Provisional · not ranked' : scoreAssessment(result.total_score)}</small>
            </span>
            <StatusBadge status={result.status}/>
            <strong className="table-score">{result.total_score == null ? '—' : <>{result.total_score}<small> / 100</small></>}</strong>
            <ChevronDown size={16} aria-hidden="true"/>
        </summary>
        {quotaLimited ? <p className="screening-note">The AI provider reached its request limit. No score was assigned. Use <strong>Retry unverified</strong> when the limit resets.</p> : <>
        <div className="candidate-score-summary"><span><small>Evidence coverage</small><strong>{result.evidence_coverage ?? 0}%</strong></span><span><small>Rubric</small><strong>Version {result.rubric_version ?? '—'}</strong></span><span><small>Required gaps</small><strong>{result.required_gaps?.length ?? 0}</strong></span></div>
        <div className="screening-score-breakdown">
            {result.criterion_scores.map((score, index) => (
                <section className="score-detail" key={score.criterion_id}>
                    <div className="score-detail-heading">
                        <div>
                            <strong>{criteria.get(score.criterion_id)?.name ?? `Criterion ${index + 1}`}</strong>
                            <small>{criteria.get(score.criterion_id)?.weight ?? 0}% weight · {(score.evidence_status ?? 'unverified').replaceAll('_', ' ')}</small>
                        </div>
                        <span className="criterion-score">{score.score}<small>/100</small></span>
                    </div>
                    {score.rationale && <p className="reviewer-assessment">{reviewerRationale(result, score.rationale)}</p>}
                    {score.evidence.length > 0 && <details className="criterion-evidence">
                        <summary><FileText size={15} aria-hidden="true"/> Review supporting resume evidence <span>{score.evidence.length}</span></summary>
                        <div className="evidence-list">
                            {score.evidence.map((citation, citationIndex) => (
                                <blockquote key={citationIndex}>
                                    <p>“{citation.quote}”</p>
                                    <small>{citation.page_number ? `Resume · Page ${citation.page_number}` : 'Resume · text extraction'}{citation.text_location ? ` · ${citation.text_location}` : ''}</small>
                                </blockquote>
                            ))}
                        </div>
                    </details>}
                </section>
            ))}
        </div>
        </>}
    </details>;
}
