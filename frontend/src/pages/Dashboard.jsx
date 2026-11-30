import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ArrowUpRight, ChevronRight, Plus } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Link } from 'react-router-dom';
import { Badge, Card, EmptyState } from '../components/ui';
import { api } from '../lib/api';

const stageRoutes = {
    Documents: '/uploads',
    Candidates: '/candidates',
    Scored: '/screening',
    Shortlisted: '/shortlist',
};

export default function Dashboard() {
    const [jobId, setJobId] = useState('');
    const [reviewOnly, setReviewOnly] = useState(false);
    const filter = jobId ? `?job_id=${encodeURIComponent(jobId)}` : '';
    const analytics = useQuery({
        queryKey: jobId ? ['analytics', jobId] : ['analytics'],
        queryFn: () => api(`/analytics/overview${filter}`),
    });
    const candidates = useQuery({ queryKey: ['candidates', jobId], queryFn: () => api(`/candidates${filter}`) });
    const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => api('/jobs') });
    const jobNames = new Map((jobs.data ?? []).map(job => [job.id, job.title]));
    const data = analytics.data;

    const visibleCandidates = (candidates.data ?? []).filter(candidate => !reviewOnly || candidate.requires_human_review);
    const metrics = data ? [
        ['Open roles', data.jobs, `${data.documents} source documents`, '/jobs'],
        ['Screened', data.completed_screenings, `${data.candidates} processed candidates`, '/screening'],
        ['Needs review', data.candidates_needing_review, 'Candidate review flags', '/candidates?review=1'],
        ['Average score', data.average_score ?? '—', `${data.human_decisions} recruiter decisions`, '/analytics'],
    ] : [];

    return (
        <div className="overview">
            <header className="page-head dashboard-head">
                <div>
                    <h1>Recruitment overview</h1>
                    <p>Track screening progress and find candidates who need review.</p>
                </div>
                <Link className="button" to="/jobs"><Plus size={16} aria-hidden="true"/>Manage jobs</Link>
            </header>
            <Card className="dashboard-filters">
                <label>Hiring role
                    <select value={jobId} onChange={event => setJobId(event.target.value)}>
                        <option value="">All jobs</option>
                        {jobs.data?.map(job => <option value={job.id} key={job.id}>{job.title}</option>)}
                    </select>
                </label>
                <label className="dashboard-review-filter">
                    <input type="checkbox" checked={reviewOnly} onChange={event => setReviewOnly(event.target.checked)}/>
                    Show only flagged candidates in the recent list
                </label>
            </Card>
            {analytics.isLoading ? <div className="loading" role="status">Loading overview…</div>
                : !data || analytics.isError ? <EmptyState title="Dashboard unavailable" detail="Check the API connection and your session."/>
                : <>

            <section className="metrics" aria-label="Recruitment metrics">
                {metrics.map(([label, value, detail, route]) => (
                    <Link className="card overview-metric" key={label} to={route}>
                        <span>{label}</span>
                        <ArrowUpRight size={16} aria-hidden="true"/>
                        <strong>{value}</strong>
                        <small>{detail}</small>
                    </Link>
                ))}
            </section>

            <div className="grid-two overview-panels">
                <Card className="pipeline-card">
                    <div className="section-title">
                        <div><h2>Candidate pipeline</h2><p>Open a stage to continue your work.</p></div>
                        <Link to="/analytics">Analytics <ChevronRight size={15} aria-hidden="true"/></Link>
                    </div>
                    <div className="chart">
                        <ResponsiveContainer>
                            <BarChart data={data.pipeline} barCategoryGap="32%">
                                <CartesianGrid strokeDasharray="2 4" vertical={false}/>
                                <XAxis dataKey="name" axisLine={false} tickLine={false} tick={{ fontSize: 12 }} tickMargin={8}/>
                                <YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={{ fontSize: 12 }} width={32}/>
                                <Tooltip contentStyle={{ background: 'var(--surface)', color: 'var(--ink)', borderColor: 'var(--border)' }}
                                    itemStyle={{ color: 'var(--ink)' }} cursor={{ fill: 'var(--surface-2)' }}/>
                                <Bar dataKey="value" name="Count" fill="var(--color-cool)" maxBarSize={60} radius={[4, 4, 0, 0]} isAnimationActive={false}/>
                            </BarChart>
                        </ResponsiveContainer>
                    </div>
                    <nav className="overview-stages" aria-label="Pipeline stages">
                        {data.pipeline.map(stage => (
                            <Link key={stage.name} to={stageRoutes[stage.name] ?? '/analytics'}>
                                <span>{stage.name}</span><strong>{stage.value}</strong><ChevronRight size={14} aria-hidden="true"/>
                            </Link>
                        ))}
                    </nav>
                </Card>

                <Card>
                    <div className="section-title">
                        <h2>Recent candidates</h2>
                        <Link to="/candidates">View all <ChevronRight size={15} aria-hidden="true"/></Link>
                    </div>
                    {candidates.isLoading ? <p className="loading" role="status">Loading candidates…</p>
                        : candidates.isError ? <EmptyState title="Could not load candidates" detail="Check your connection and try again."/>
                        : !visibleCandidates.length ? <EmptyState title={reviewOnly ? 'No flagged candidates' : 'No candidates yet'} detail={reviewOnly ? 'Clear the review filter to see all candidates for this selection.' : 'Process a resume batch to populate this list.'}/>
                        : <ul className="overview-candidates">
                            {visibleCandidates.slice(0, 5).map(candidate => (
                                <li key={candidate.id}>
                                    <Link to={`/candidates?candidate=${encodeURIComponent(candidate.id)}`}>
                                        <span>
                                            <strong>{String(candidate.profile.name ?? 'Unnamed candidate').replaceAll('_', ' ')}</strong>
                                            <small>{jobNames.get(candidate.job_id) ?? 'Hiring role'}</small>
                                        </span>
                                        <Badge tone={candidate.requires_human_review ? 'warn' : 'neutral'}>
                                            {candidate.requires_human_review ? 'Needs review' : candidate.document_status.replaceAll('_', ' ')}
                                        </Badge>
                                        <ChevronRight size={15} aria-hidden="true"/>
                                    </Link>
                                </li>
                            ))}
                        </ul>}
                </Card>
            </div>
            </>}
        </div>
    );
}
