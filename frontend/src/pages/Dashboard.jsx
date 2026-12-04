import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ArrowRight, ChevronRight, ListChecks, Plus, Upload, Users } from 'lucide-react';
import { Link } from 'react-router-dom';
import { Badge, Card } from '../components/ui';
import { api } from '../lib/api';

const stages = [
    { key: 'Documents', label: 'Resume uploads', description: 'Add PDFs and Word files', route: '/uploads' },
    { key: 'Candidates', label: 'Candidate profiles', description: 'Review the details extracted from resumes', route: '/candidates' },
    { key: 'Scored', label: 'Screening results', description: 'Inspect scores and supporting evidence', route: '/screening' },
    { key: 'Shortlisted', label: 'Shortlisted candidates', description: 'Review the candidates you selected', route: '/shortlist' },
];

export default function Dashboard() {
    const [jobId, setJobId] = useState('');
    const [reviewOnly, setReviewOnly] = useState(false);
    const filter = jobId ? `?job_id=${encodeURIComponent(jobId)}` : '';
    const analytics = useQuery({
        queryKey: jobId ? ['analytics', jobId] : ['analytics'],
        queryFn: () => api(`/analytics/overview${filter}`),
    });
    const candidates = useQuery({
        queryKey: ['candidates', jobId],
        queryFn: () => api(`/candidates${filter}`),
    });
    const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => api('/jobs') });
    const jobNames = new Map((jobs.data ?? []).map(job => [job.id, job.title]));
    const counts = new Map((analytics.data?.pipeline ?? []).map(stage => [stage.name, stage.value]));
    const maxCount = Math.max(0, ...stages.map(({ key }) => counts.get(key) ?? 0));
    const visibleCandidates = (candidates.data ?? []).filter(candidate => !reviewOnly || candidate.requires_human_review);
    const hasJobs = Boolean(jobs.data?.length);

    return (
        <div className="overview">
            <header className="page-head">
                <div>
                    <h1>Hiring overview</h1>
                    <p>{jobs.isSuccess && !hasJobs
                        ? 'Create a job to define your rubric and start screening resumes.'
                        : 'Track resumes, screening results, and shortlist decisions.'}</p>
                </div>
                {jobs.isSuccess && (
                    <Link className="button" to={hasJobs ? '/uploads' : '/jobs'}>
                        {hasJobs ? <Upload size={17} aria-hidden="true"/> : <Plus size={17} aria-hidden="true"/>}
                        {hasJobs ? 'Upload resumes' : 'Create a job'}
                    </Link>
                )}
            </header>

            {(hasJobs || jobs.isError) && <div className="dashboard-filters">
                {hasJobs && <label><span>Hiring role</span>
                    <select value={jobId} onChange={event => setJobId(event.target.value)}>
                        <option value="">All jobs</option>
                        {jobs.data?.map(job => <option value={job.id} key={job.id}>{job.title}</option>)}
                    </select>
                </label>}
                {jobs.isError && <button type="button" className="text-button" onClick={() => jobs.refetch()}>
                    Retry loading jobs
                </button>}
            </div>}

            <div className="overview-panels">
                <Card className="workflow-panel">
                    <div className="section-title">
                        <div><ListChecks size={18} aria-hidden="true"/><h2>Candidate pipeline</h2></div>
                    </div>
                    {analytics.isLoading ? <p className="overview-message" role="status">Loading pipeline.</p>
                        : analytics.isError ? (
                            <div className="overview-message">
                                <p role="alert">Could not load pipeline counts.</p>
                                <button type="button" className="text-button" onClick={() => analytics.refetch()}>
                                    Try again
                                </button>
                            </div>
                        ) : null}
                    {analytics.isSuccess && <p className="pipeline-scale" id="pipeline-chart-scale">
                        {maxCount > 0 ? `Bar scale: 0 to ${maxCount}` : 'Counts will appear as hiring activity starts.'}
                    </p>}
                    <ol className="overview-stages pipeline-chart" aria-label="Pipeline stage counts"
                        aria-describedby={analytics.isSuccess ? 'pipeline-chart-scale' : undefined}>
                        {stages.map(({ key, label, description, route }) => {
                            const count = counts.get(key);
                            const width = maxCount > 0 && count !== undefined ? (count / maxCount) * 100 : 0;
                            return (
                                <li key={key}>
                                    <Link to={route}>
                                        <span className="overview-stage-copy">
                                            <b>{label}</b><small>{description}</small>
                                            {analytics.isSuccess && <span className="pipeline-bar-track" aria-hidden="true">
                                                <span className="pipeline-bar" style={{ width: `${width}%` }}/>
                                            </span>}
                                        </span>
                                        <strong aria-label={count === undefined ? 'Count unavailable' : `Count: ${count}`}>{count ?? '–'}</strong>
                                        <ChevronRight size={16} aria-hidden="true"/>
                                    </Link>
                                </li>
                            );
                        })}
                    </ol>
                </Card>

                <Card className="workbench-recent">
                    <div className="section-title">
                        <div><Users size={18} aria-hidden="true"/><h2>Recent candidates</h2></div>
                        <Link to="/candidates">View all <ArrowRight size={15} aria-hidden="true"/></Link>
                    </div>
                    {candidates.data?.length > 0 && <label className="dashboard-review-filter">
                        <input type="checkbox" checked={reviewOnly} onChange={event => setReviewOnly(event.target.checked)}/>
                        Needs review only
                    </label>}
                    {candidates.isLoading ? <p className="overview-message" role="status">Loading candidates.</p>
                        : candidates.isError ? (
                            <div className="overview-message">
                                <p role="alert">Could not load candidates.</p>
                                <button type="button" className="text-button" onClick={() => candidates.refetch()}>
                                    Try again
                                </button>
                            </div>
                        ) : !visibleCandidates.length ? (
                            <div className="overview-message workbench-empty">
                                <h3>{reviewOnly && candidates.data?.length ? 'No candidates need review' : 'No candidates yet'}</h3>
                                <p>{reviewOnly && candidates.data?.length ? 'Clear the filter to see all recent candidates.'
                                    : hasJobs ? 'Upload and process resumes to see candidates here.' : 'Create a job to start collecting resumes.'}</p>
                            </div>
                        ) : (
                            <ul className="overview-candidates">
                                {visibleCandidates.slice(0, 5).map(candidate => (
                                    <li key={candidate.id}>
                                        <Link to={`/candidates?candidate=${encodeURIComponent(candidate.id)}`}>
                                            <span>
                                                <span className="workbench-avatar" aria-hidden="true">{String(candidate.profile.name ?? '').replaceAll('_', ' ').trim().split(/\s+/).slice(0, 2).map(word => word[0]).join('').toUpperCase() || '?'}</span>
                                                <strong>{String(candidate.profile.name ?? 'Unnamed candidate').replaceAll('_', ' ')}</strong>
                                                <small>{jobNames.get(candidate.job_id) ?? 'Hiring role'}</small>
                                            </span>
                                            {candidate.requires_human_review && <Badge tone="warn">Needs review</Badge>}
                                            <ChevronRight size={15} aria-hidden="true"/>
                                        </Link>
                                    </li>
                                ))}
                            </ul>
                        )}
                </Card>
            </div>
        </div>
    );
}
