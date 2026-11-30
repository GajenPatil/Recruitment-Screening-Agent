import { useQuery } from '@tanstack/react-query';
import { BarChart, Bar, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { Card, EmptyState } from '../components/ui';
import { api } from '../lib/api';

function CountList({ items, empty }) {
    if (!items.length) return <p className="analytics-note">{empty}</p>;
    return <dl className="analytics-counts">
        {items.map(item => (
            <div key={item.name}>
                <dt>{item.name.replaceAll('_', ' ')}</dt>
                <dd>{item.value}</dd>
            </div>
        ))}
    </dl>;
}

export default function Analytics() {
    const overview = useQuery({ queryKey: ['analytics'], queryFn: () => api('/analytics/overview') });
    if (overview.isLoading) return <div className="loading" role="status">Loading analytics…</div>;
    if (!overview.data) {
        return <Card>
            <EmptyState title="Analytics unavailable" detail="Check your session and API connection."/>
            <button className="text-button" onClick={() => overview.refetch()} disabled={overview.isFetching}>Try again</button>
        </Card>;
    }

    const data = overview.data;
    const metrics = [
        ['Open roles', data.jobs, 'Jobs in the workspace'],
        ['Candidates', data.candidates, 'Profiles created from resumes'],
        ['Scored results', data.completed_screenings, 'Includes results flagged for review'],
        ['Average score', data.average_score ?? '—', 'Across scored results'],
    ];
    const hasRuns = data.run_statuses.some(item => item.value > 0);

    return (
        <div className="analytics-page">
            <header className="page-head">
                <div><h1>Recruitment analytics</h1><p>Review candidate activity, screening results, and recruiter decisions across jobs.</p></div>
                <button className="text-button" onClick={() => overview.refetch()} disabled={overview.isFetching}>
                    {overview.isFetching ? 'Refreshing…' : 'Refresh data'}
                </button>
            </header>
            {overview.isError && <p className="form-error" role="alert">Refresh failed. Showing the last loaded figures.</p>}
            <section className="metrics" aria-label="Recruitment metrics">
                {metrics.map(([label, value, detail]) => (
                    <Card key={label}><span>{label}</span><strong>{value}</strong><small>{detail}</small></Card>
                ))}
            </section>

            <div className="analytics-grid">
                <Card>
                    <h2>Pipeline activity</h2>
                    <p className="analytics-note">Counts by stage. A candidate can have more than one scored result.</p>
                    {data.pipeline.some(stage => stage.value > 0) ? (
                        <div className="chart">
                            <ResponsiveContainer>
                                <BarChart data={data.pipeline} layout="vertical">
                                    <CartesianGrid horizontal={false} strokeDasharray="3 4"/>
                                    <XAxis type="number" allowDecimals={false} axisLine={false} tickLine={false}/>
                                    <YAxis type="category" dataKey="name" width={86} axisLine={false} tickLine={false} tick={{ fontSize: 12 }}/>
                                    <Tooltip contentStyle={{ background: 'var(--surface)', color: 'var(--ink)', borderColor: 'var(--border)' }}
                                        itemStyle={{ color: 'var(--ink)' }} cursor={{ fill: 'var(--surface-2)' }}/>
                                    <Bar dataKey="value" name="Count" fill="var(--color-cool)" radius={[0, 4, 4, 0]} maxBarSize={28} isAnimationActive={false}/>
                                </BarChart>
                            </ResponsiveContainer>
                        </div>
                    ) : <p className="analytics-note">Pipeline counts appear after you upload resumes.</p>}
                    <CountList items={data.pipeline}/>
                </Card>

                <div className="analytics-side">
                    <Card>
                        <h2>Recruiter decisions</h2>
                        <p className="analytics-note">{data.human_decisions} recorded decisions</p>
                        <CountList items={data.human_decisions ? data.decisions : []} empty="No recruiter decisions recorded yet."/>
                    </Card>
                    <Card>
                        <h2>Screening runs</h2>
                        <p className="analytics-note">{data.candidates_needing_review} candidate profiles flagged for review</p>
                        <CountList items={hasRuns ? data.run_statuses : []} empty="No screening runs yet."/>
                    </Card>
                </div>
            </div>
            <details className="card analytics-retrieval">
                <summary>Search methods used in screening</summary>
                <CountList items={data.retrieval_modes} empty="No search methods recorded yet."/>
            </details>
        </div>
    );
}
