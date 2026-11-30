import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronDown, FileText, Play } from 'lucide-react';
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

function reviewerRationale(result, rationale) {
    if (result.status === 'needs_human_review') {
        return 'This result uses the previous scoring model. Select “Score all from resumes” to evaluate the candidate with the current professional rubric.';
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
        refetchInterval: 3000,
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
        mutationFn: ({ role, rescore }) => api(`/jobs/${role}/screen-unscored${rescore ? '?rescore=true' : ''}`, { method: 'POST' }),
        onSuccess: (run, { role }) => refreshRuns(run, role),
    });

    const queueing = automatic.isPending || manual.isPending;
    const scoring = history.some(run => inProgress(run.status));
    const roster = candidates.data ?? [];
    const names = new Map(roster.map(candidate => [candidate.id, String(candidate.profile.name ?? 'Unnamed candidate').replaceAll('_', ' ')]));
    const approved = (rubrics.data ?? []).filter(rubric => rubric.status === 'approved');
    const activeRubric = rubrics.data?.find(rubric => rubric.id === activeRun?.rubric_id);
    const criteria = new Map((activeRubric?.criteria ?? []).map(criterion => [criterion.id, criterion]));
    const selectedIds = selectedCandidates.filter(id => names.has(id));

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
                    <p>Review resume-based scores and follow the progress of screening runs.</p>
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
                    <button className="button" disabled={!jobId || !roster.length || queueing || scoring} onClick={() => automatic.mutate({ role: jobId, rescore: true })}>
                        <Play size={16} aria-hidden="true"/> Score all from resumes
                    </button>
                </div>
                <p className="screening-note">New uploads are scored automatically. Score all to recalculate existing results against the job’s rubric.</p>
                {jobs.isError && <p className="form-error" role="alert">Could not load jobs. <button className="text-button" onClick={() => jobs.refetch()}>Try again</button></p>}
                {candidates.isError && <p className="form-error" role="alert">Could not load candidates. <button className="text-button" onClick={() => candidates.refetch()}>Try again</button></p>}
                {automatic.isPending && <p className="screening-note" role="status">{automatic.variables.rescore ? 'Queueing scores…' : 'Checking for unscored resumes…'}</p>}
                {automatic.isSuccess && automatic.variables.rescore && !automatic.data && <p className="screening-note" role="status">No eligible candidates were available to score.</p>}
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
                        {runs.isLoading ? <p className="screening-note" role="status">Loading runs…</p>
                            : runs.isError ? <p role="alert">Could not load runs. <button className="text-button" onClick={() => runs.refetch()}>Try again</button></p>
                            : !history.length ? <p className="screening-note">No runs yet for this job.</p>
                            : <div className="screening-run-list">
                                {history.map(run => (
                                    <button type="button" key={run.id} aria-pressed={activeRun?.id === run.id} onClick={() => setRunId(run.id)}>
                                        <span><strong>{run.candidate_count} {run.candidate_count === 1 ? 'candidate' : 'candidates'}</strong><small>Run {run.id.slice(0, 8)}</small></span>
                                        <StatusBadge status={run.status}/>
                                    </button>
                                ))}
                            </div>}
                    </Card>
                    <Card>
                        <div className="section-title">
                            <div><h2>Ranked results</h2><p>Expand a candidate to review the score breakdown.</p></div>
                            {activeRun && <StatusBadge status={activeRun.status}/>}
                        </div>
                        {activeRun && inProgress(activeRun.status) && <p className="screening-note" role="status">Scoring resumes. Results update automatically.</p>}
                        {activeRun?.status === 'failed' && <p className="form-error" role="alert">This run failed. Use Score all from resumes to try again.</p>}
                        {activeRun?.status === 'partial' && <p className="screening-note">Some candidates could not be scored in this run.</p>}
                        {results.isError ? <p role="alert">Could not load results. <button className="text-button" onClick={() => results.refetch()}>Try again</button></p>
                            : results.isLoading ? <p className="screening-note" role="status">Loading scores…</p>
                            : results.data?.length ? <div className="screening-ranked-list">
                                {results.data.map(result => <CandidateScore key={result.candidate_id} result={result} name={names.get(result.candidate_id) ?? 'Candidate'} criteria={criteria}/>) }
                            </div> : (!activeRun || !inProgress(activeRun.status)) && <p className="screening-note">No scores are available for this run.</p>}
                    </Card>
                </div>
            </>)}
        </div>
    );
}

function CandidateScore({ result, name, criteria }) {
    return <details className="screening-candidate-score">
        <summary>
            <span className="rank">{result.rank ? `#${result.rank}` : '—'}</span>
            <span className="screening-score-name">
                <strong>{name}</strong>
                <small>{result.provisional ? 'Provisional · not ranked' : scoreAssessment(result.total_score)}</small>
            </span>
            <StatusBadge status={result.status}/>
            <strong className="table-score">{result.total_score}<small> / 100</small></strong>
            <ChevronDown size={16} aria-hidden="true"/>
        </summary>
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
    </details>;
}
