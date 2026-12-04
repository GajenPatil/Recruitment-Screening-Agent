import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { RefreshCw } from 'lucide-react';
import BiasAudit from '../components/BiasAudit';
import { Card } from '../components/ui';
import { api } from '../lib/api';

const decisionLabels = [
    ['hired', 'Hired'],
    ['shortlisted', 'Shortlisted'],
    ['hold', 'On hold'],
    ['rejected', 'Rejected'],
];
const number = new Intl.NumberFormat();
const formatCount = value => number.format(value ?? 0);

function CountList({ items = [], empty }) {
    if (!items.length) return <p className="analytics-note">{empty}</p>;
    return <dl className="analytics-counts">
        {items.map(item => (
            <div key={item.name}>
                <dt>{(item.label ?? item.name).replaceAll('_', ' ')}</dt>
                <dd>{formatCount(item.value)}</dd>
            </div>
        ))}
    </dl>;
}

function PercentBreakdown({ items, total, label }) {
    return <>
        <dl className="analytics-share-counts" aria-label={label}>
            {items.map(({ label: itemLabel, count, status }) => (
                <div key={status} className="analytics-share-row" data-status={status}
                    style={{ '--chart-share': `${total ? count / total * 100 : 0}%` }}>
                    <dt>{itemLabel}</dt>
                    <dd>{formatCount(count)}</dd>
                </div>
            ))}
        </dl>
        {total > 0 && <div className="analytics-share-scale" aria-hidden="true">
            {[0, 25, 50, 75, 100].map(tick => <span key={tick}>{tick}%</span>)}
        </div>}
    </>;
}

function ScreeningQuality({ verified, needsReview }) {
    if (verified == null || needsReview == null) {
        return <p className="analytics-note">Screening quality figures are unavailable.</p>;
    }
    const total = verified + needsReview;
    if (!total) return <p className="analytics-note">No screening results yet. Run a screening to see the breakdown.</p>;
    const rate = new Intl.NumberFormat(undefined, { style: 'percent' }).format(verified / total);
    const results = [
        { label: 'Verified', count: verified, status: 'verified' },
        { label: 'Needs review', count: needsReview, status: 'review' },
    ];

    return <div className="screening-quality">
        <p className="screening-quality-summary">
            <strong>{rate}</strong> verified<span aria-hidden="true">·</span>{formatCount(total)} results
        </p>
        <PercentBreakdown items={results} total={total} label="Screening result breakdown"/>
        <p className="analytics-note screening-quality-note">A rerun can add another result for the same candidate.</p>
    </div>;
}

export default function Analytics() {
    const [jobId, setJobId] = useState('');
    const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => api('/jobs') });
    const overview = useQuery({
        queryKey: jobId ? ['analytics', jobId] : ['analytics'],
        queryFn: () => api('/analytics/overview' + (jobId ? '?job_id=' + encodeURIComponent(jobId) : '')),
    });
    const data = overview.data;
    const roleName = jobId ? jobs.data?.find(job => job.id === jobId)?.title ?? 'Selected role' : 'All roles';
    const decisionCounts = new Map((data?.decisions ?? []).map(({ name, value }) => [name, value]));
    const hired = decisionCounts.get('hired') ?? 0;
    const outcomes = decisionLabels.map(([name, label]) => ({ status: name, label, count: decisionCounts.get(name) ?? 0 }));
    const outcomeTotal = outcomes.reduce((total, item) => total + item.count, 0);
    const metrics = [
        ['Jobs', data?.jobs, 'Roles in this view'],
        ['Candidates', data?.candidates, 'Candidate profiles'],
        ['Screening results', data?.completed_screenings, 'Includes unverified results'],
        ['Hired', hired, 'Confirmed by a recruiter'],
    ];

    return (
        <div className="analytics-page">
            <header className="page-head analytics-page-head">
                <div><h1>Recruitment analytics</h1><p>Track screening activity and hiring outcomes.</p></div>
                <button type="button" className="button analytics-refresh" onClick={() => overview.refetch()} disabled={overview.isFetching}>
                    <RefreshCw size={16} aria-hidden="true"/> {overview.isFetching ? 'Refreshing…' : 'Refresh data'}
                </button>
            </header>
            {overview.isError && <p className="form-error" role="alert">{data
                ? 'Refresh failed. Showing the last loaded figures.'
                : 'Could not load analytics for this role. Use Refresh data to try again.'}</p>}
            <div className="analytics-grid">
                <Card className="analytics-outcomes-card">
                    <div className="review-heading analytics-chart-heading">
                        <div><h2>Hiring outcomes</h2><p>Recruiter decisions by candidate status.</p></div>
                        <select className="analytics-role-select" aria-label="Job role" aria-describedby="analytics-role-help"
                            value={jobId} onChange={event => setJobId(event.target.value)} disabled={!jobs.data}>
                            <option value="">All roles</option>
                            {jobs.data?.map(job => <option key={job.id} value={job.id}>{job.title}</option>)}
                        </select>
                    </div>
                    <p className="analytics-note analytics-role-help" id="analytics-role-help">Role selection applies to both charts and totals.</p>
                    {jobs.isError && <p className="form-error" role="alert">Could not load job roles. <button type="button" className="text-button" onClick={() => jobs.refetch()}>Try again</button></p>}
                    {data ? <>
                        <p className="analytics-note">{outcomeTotal > 0
                            ? `Share of ${formatCount(outcomeTotal)} recorded ${outcomeTotal === 1 ? 'decision' : 'decisions'}.`
                            : 'No hiring decisions recorded yet.'}</p>
                        <PercentBreakdown items={outcomes} total={outcomeTotal} label="Hiring decision breakdown"/>
                    </> : <p className="analytics-note">{overview.isLoading ? 'Loading hiring outcomes.' : 'Hiring outcomes are unavailable.'}</p>}
                </Card>

                <Card className="analytics-screening-card">
                    <div className="review-heading">
                        <div>
                            <h2>Screening quality</h2>
                            <p className="analytics-chart-role">{roleName}</p>
                            <p>Share of results by evidence status.</p>
                        </div>
                    </div>
                    {data ? <ScreeningQuality verified={data.verified_screenings} needsReview={data.screenings_needing_review}/>
                        : <p className="analytics-note" role="status">{overview.isLoading ? 'Loading screening results.' : 'Screening quality is unavailable.'}</p>}
                </Card>
            </div>

            <dl className="card analytics-summary" aria-label="Recruitment metrics">
                {metrics.map(([label, value, detail]) => (
                    <div key={label} className={label === 'Hired' ? 'analytics-hire-metric' : undefined}><dt>{label}</dt><dd><strong>{data ? formatCount(value) : '—'}</strong><small>{detail}</small></dd></div>
                ))}
            </dl>

            {data && <section className="analytics-reports" aria-labelledby="analytics-reports-title">
                <h2 id="analytics-reports-title">Screening diagnostics</h2>
                <BiasAudit/>
                <details className="card analytics-retrieval">
                    <summary>Search methods used in screening</summary>
                    <CountList items={data.retrieval_modes} empty="No search methods recorded yet."/>
                </details>
            </section>}
        </div>
    );
}
