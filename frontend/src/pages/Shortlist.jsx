import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowUpDown, Download, Search, UserCheck } from 'lucide-react';
import { Badge, Card, EmptyState } from '../components/ui';
import { api } from '../lib/api';

export default function Shortlist() {
    const queryClient = useQueryClient();
    const [jobId, setJobId] = useState('');
    const [query, setQuery] = useState('');
    const [decisionFilter, setDecisionFilter] = useState('all');
    const [sort, setSort] = useState('rank');
    const [autoMode, setAutoMode] = useState('percentage');
    const [autoValue, setAutoValue] = useState(20);
    const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => api('/jobs') });
    const candidates = useQuery({ queryKey: ['candidates', jobId], queryFn: () => api(`/candidates?job_id=${jobId}`), enabled: Boolean(jobId) });
    const shortlist = useQuery({ queryKey: ['shortlist', jobId], queryFn: () => api(`/jobs/${jobId}/shortlist`), enabled: Boolean(jobId) });
    const names = useMemo(() => new Map((candidates.data ?? []).map(item => [item.id, String(item.profile.name ?? 'Unnamed candidate').replaceAll('_', ' ')])), [candidates.data]);
    const refresh = () => Promise.all([queryClient.invalidateQueries({ queryKey: ['shortlist', jobId] }), queryClient.invalidateQueries({ queryKey: ['shortlisted-comparison', jobId] })]);
    const decide = useMutation({ mutationFn: ({ candidateId, decision }) => api(`/jobs/${jobId}/candidates/${candidateId}/disposition`, { method: 'PUT', body: JSON.stringify({ decision }) }), onSuccess: refresh });
    const autoShortlist = useMutation({ mutationFn: () => api(`/jobs/${jobId}/auto-shortlist`, { method: 'POST', body: JSON.stringify({ mode: autoMode, value: autoValue }) }), onSuccess: refresh });
    const rows = useMemo(() => {
        const filtered = (shortlist.data ?? []).filter(item => (names.get(item.candidate_id) ?? '').toLowerCase().includes(query.toLowerCase()) && (decisionFilter === 'all' || (decisionFilter === 'unreviewed' ? !item.decision : item.decision === decisionFilter)));
        return [...filtered].sort((a, b) => sort === 'score-low' ? Number(a.total_score) - Number(b.total_score) : sort === 'name' ? (names.get(a.candidate_id) ?? '').localeCompare(names.get(b.candidate_id) ?? '') : a.rank - b.rank);
    }, [shortlist.data, names, query, decisionFilter, sort]);
    const saving = decide.isPending || autoShortlist.isPending;
    const context = shortlist.data?.[0];

    function exportCsv() {
        const values = [['Rank', 'Candidate', 'Score', 'Evidence coverage', 'Decision'], ...rows.map(item => [item.rank, names.get(item.candidate_id) ?? item.candidate_id, item.total_score, `${item.evidence_coverage}%`, item.decision ?? ''])];
        const csv = values.map(row => row.map(value => `"${String(value).replaceAll('"', '""')}"`).join(',')).join('\n');
        const link = document.createElement('a');
        link.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
        link.download = 'shortlist.csv'; link.click(); URL.revokeObjectURL(link.href);
    }

    return <div className="shortlist-page">
        <header className="page-head"><div><h1>Ranked shortlist</h1><p>Review verified evaluations and record the recruiter’s final decision.</p></div><button className="button" disabled={!rows.length} onClick={exportCsv}><Download size={16}/> Export CSV</button></header>
        <Card className="workbench-context"><label>Hiring role<select value={jobId} disabled={saving || jobs.isLoading} onChange={event => { setJobId(event.target.value); decide.reset(); }}><option value="">Select a job</option>{jobs.data?.map(job => <option key={job.id} value={job.id}>{job.title}</option>)}</select></label>{context && <dl><div><dt>Rubric</dt><dd>Version {context.rubric_version}</dd></div><div><dt>Mode</dt><dd>{context.screening_mode}</dd></div><div><dt>Retrieval</dt><dd>{context.retrieval_mode.replaceAll('_', ' ')}</dd></div><div><dt>Eligible</dt><dd>{shortlist.data.length} completed</dd></div></dl>}</Card>
        {jobId && Boolean(shortlist.data?.length) && <Card className="form-card"><div className="section-title"><div><h2>Auto-shortlist</h2><p>Apply a recruiter decision to the highest-ranked completed evaluations.</p></div>{autoShortlist.data && <Badge tone="good">{autoShortlist.data.selected_count} saved</Badge>}</div><div className="auto-shortlist-controls"><label>Selection method<select value={autoMode} onChange={event => setAutoMode(event.target.value)}><option value="percentage">Top percentage</option><option value="count">Candidate count</option></select></label><label>{autoMode === 'percentage' ? 'Top percentage' : 'Candidate count'}<input type="number" min="1" max={autoMode === 'percentage' ? 100 : shortlist.data.length} value={autoValue} onChange={event => setAutoValue(Number(event.target.value))}/></label><button className="button" disabled={saving || autoValue < 1 || (autoMode === 'percentage' && autoValue > 100)} onClick={() => autoShortlist.mutate()}>{autoShortlist.isPending ? 'Saving…' : 'Apply auto-shortlist'}</button></div>{autoShortlist.isError && <p className="form-error" role="alert">Auto-shortlist could not be saved. Retry after the completed screening run is available.</p>}</Card>}
        <Card>{!jobId ? <EmptyState title="Choose a hiring role" detail="Select a job to review one compatible set of completed evaluations."/> : shortlist.isLoading ? <p className="loading" role="status">Loading ranked candidates…</p> : shortlist.isError ? <EmptyState title="Could not load the shortlist" detail="Check the API connection and try again."/> : !shortlist.data?.length ? <EmptyState title="No comparable evaluations" detail="Complete screening with one approved rubric and screening mode first."/> : <>
            <div className="shortlist-filters"><label><Search size={16}/><input aria-label="Search candidates" placeholder="Search candidates" value={query} onChange={event => setQuery(event.target.value)}/></label><select aria-label="Filter decisions" value={decisionFilter} onChange={event => setDecisionFilter(event.target.value)}><option value="all">All decisions</option><option value="unreviewed">Unreviewed</option><option value="shortlisted">Shortlisted</option><option value="hold">On hold</option><option value="rejected">Rejected</option></select><label className="sort-control"><ArrowUpDown size={16}/><select aria-label="Sort shortlist" value={sort} onChange={event => setSort(event.target.value)}><option value="rank">Highest score</option><option value="score-low">Lowest score</option><option value="name">Candidate name</option></select></label></div>
            {decide.isError && <p className="form-error" role="alert">The decision was not saved. Try again.</p>}
            {!rows.length ? <EmptyState title="No candidates match" detail="Clear a search or filter to restore the ranked list."/> : <div className="shortlist-table"><div className="shortlist-head"><span>Rank</span><span>Candidate</span><span>Score</span><span>Evidence</span><span>Recruiter decision</span></div>{rows.map(item => <div className="shortlist-row" key={item.candidate_id}><span className="rank">#{item.rank}</span><div><strong>{names.get(item.candidate_id) ?? item.candidate_id}</strong><small>{item.required_gaps.length ? `${item.required_gaps.length} required gap(s)` : 'No required gaps'}</small></div><strong className="large-score">{item.total_score}</strong><div className="coverage-cell"><strong>{item.evidence_coverage}%</strong><small>verified</small></div><div className="decision-control"><select aria-label={`Decision for ${names.get(item.candidate_id) ?? item.candidate_id}`} disabled={saving} value={item.decision ?? ''} onChange={event => decide.mutate({ candidateId: item.candidate_id, decision: event.target.value })}><option value="" disabled>Record decision</option><option value="shortlisted">Shortlist</option><option value="hold">Hold</option><option value="rejected">Reject</option></select>{item.decision && <span className="decision-saved"><UserCheck size={14}/> Saved</span>}</div></div>)}</div>}
        </>}</Card>
    </div>;
}
