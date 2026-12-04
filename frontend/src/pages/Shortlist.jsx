import { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowUpRight, Check, Search } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import { Badge, Card, EmptyState } from '../components/ui';
import { api } from '../lib/api';

const decisions = { shortlisted: 'Shortlisted', hold: 'On hold', rejected: 'Rejected', hired: 'Hired' };

function matchLabel(row) {
    if (row.recommended) return 'Recommended';
    if (row.status === 'completed') return 'Reviewed';
    if (['pending', 'processing'].includes(row.status)) return 'In progress';
    if (row.status) return 'Needs review';
    return 'Not screened';
}

export default function Shortlist() {
    const queryClient = useQueryClient();
    const [params] = useSearchParams();
    const [jobId, setJobId] = useState(() => params.get('job') ?? '');
    const [query, setQuery] = useState('');
    const [filter, setFilter] = useState('all');
    const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => api('/jobs') });
    const rosterKey = ['shortlist-roster', jobId];
    const roster = useQuery({
        queryKey: rosterKey,
        queryFn: () => api(`/jobs/${jobId}/shortlist-roster`),
        enabled: Boolean(jobId),
        refetchInterval: query => query.state.data?.some(row => ['pending', 'processing'].includes(row.status)) ? 4000 : false,
    });
    const decide = useMutation({
        mutationFn: ({ candidateId, decision }) =>
            api(`/jobs/${jobId}/candidates/${candidateId}/disposition`, { method: 'PUT', body: JSON.stringify({ decision }) }),
        onSuccess: async (_, { candidateId, decision }) => {
            queryClient.setQueryData(rosterKey, rows => rows?.map(row =>
                row.candidate_id === candidateId ? { ...row, decision } : row));
            await Promise.all([
                queryClient.invalidateQueries({ queryKey: rosterKey }),
                queryClient.invalidateQueries({ queryKey: ['shortlist', jobId] }),
                queryClient.invalidateQueries({ queryKey: ['shortlisted-comparison', jobId] }),
                queryClient.invalidateQueries({ queryKey: ['screening-results'] }),
                queryClient.invalidateQueries({ queryKey: ['analytics'] }),
            ]);
        },
    });
    const rows = useMemo(() => (roster.data ?? []).filter(row =>
        row.name.toLowerCase().includes(query.trim().toLowerCase())
        && (filter === 'all' || (filter === 'recommended' ? row.recommended : row.decision === filter))
    ), [roster.data, query, filter]);

    return <div className="shortlist-page">
        <header className="page-head"><div><h1>Shortlist</h1><p>Review all candidates, see where evidence is missing, and choose who moves forward.</p></div></header>
        <Card className="workbench-context review-context">
            <label>Hiring role<select value={jobId} disabled={decide.isPending || jobs.isLoading} onChange={event => {
                setJobId(event.target.value); setQuery(''); setFilter('all'); decide.reset();
            }}>
                <option value="">Select a job</option>{jobs.data?.map(job => <option key={job.id} value={job.id}>{job.title}</option>)}
            </select></label>
            {jobs.isError && <p className="form-error" role="alert">Could not load hiring roles.</p>}
            {roster.isSuccess && <dl><div><dt>Candidates</dt><dd>{roster.data.length}</dd></div><div><dt>Recommended</dt><dd>{roster.data.filter(row => row.recommended).length}</dd></div><div><dt>Shortlisted</dt><dd>{roster.data.filter(row => row.decision === 'shortlisted').length}</dd></div><div><dt>On hold</dt><dd>{roster.data.filter(row => row.decision === 'hold').length}</dd></div></dl>}
        </Card>
        {!jobId ? <EmptyState title="Choose a hiring role" detail="Select a job to see all its candidates."/>
            : roster.isLoading ? <p className="loading" role="status">Loading candidates.</p>
            : roster.isError ? <Card><p className="form-error" role="alert">Could not load the shortlist.</p>
                <button className="text-button" onClick={() => roster.refetch()}>Try again</button></Card>
            : !roster.data?.length ? <EmptyState title="No candidates yet" detail="Upload and process resumes for this job first."/>
            : <Card className="shortlist-roster">
                <div className="review-heading">
                    <div><h2>Candidate review</h2><p>Check the evidence before recording a decision.</p></div>
                    <span className="review-count" aria-live="polite">{rows.length} of {roster.data.length} shown</span>
                </div>
                <div className="shortlist-roster-filters">
                    <label><Search size={16} aria-hidden="true"/><input aria-label="Search candidates" placeholder="Search candidates" value={query} onChange={event => setQuery(event.target.value)}/></label>
                    <select aria-label="Filter shortlist" value={filter} onChange={event => setFilter(event.target.value)}>
                        <option value="all">All candidates</option><option value="recommended">Recommended</option>
                        <option value="shortlisted">Shortlisted</option><option value="hold">On hold</option>
                        <option value="rejected">Rejected</option><option value="hired">Hired</option>
                    </select>
                </div>
                <p className="shortlist-guide">Recommendations are based on verified evidence. Nothing is shortlisted until you choose it.</p>
                {decide.isError && <p className="form-error" role="alert">The decision wasn’t saved. Try again.</p>}
                {!rows.length ? <EmptyState title="No candidates match" detail="Try another search or filter."/> :
                <><div className="shortlist-roster-columns" aria-hidden="true"><span>Candidate</span><span>Skill gaps</span><span>Decision</span></div>
                <ul className="shortlist-roster-list" aria-label="Candidates for this job">
                    {rows.map(row => <li key={row.candidate_id} className="shortlist-roster-row">
                        <div className="shortlist-roster-person"><span className="shortlist-initials" aria-hidden="true">{row.name.trim().split(/\s+/).slice(0, 2).map(word => word[0]).join('').toUpperCase() || '?'}</span><strong>{row.name}</strong>
                            <Badge tone={row.recommended ? 'good' : row.status === 'completed' ? 'neutral' : 'warn'}>{matchLabel(row)}</Badge>
                        </div>
                        <div className="shortlist-roster-gaps">
                            <span className="shortlist-gap-label">Skill gaps</span>
                            {row.gaps.length ? <ul>{row.gaps.map(gap => <li key={gap.name}>
                                {gap.name}{gap.required ? ' (required)' : ''} <small>{gap.reason === 'missing' ? 'Not shown in resume' : 'Limited evidence'}</small>
                            </li>)}</ul> : <small>{row.status === 'completed' ? 'No gaps flagged by the rubric.' : 'Available after evidence is verified.'}</small>}
                        </div>
                        <div className="shortlist-roster-decision">
                            <div className="shortlist-decision-actions" role="group" aria-label={`Decision for ${row.name}`}>
                                <button type="button" className="button shortlist-pick" aria-pressed={row.decision === 'shortlisted'}
                                    disabled={decide.isPending || row.status !== 'completed' || row.decision === 'shortlisted'} onClick={() => decide.mutate({candidateId: row.candidate_id, decision: 'shortlisted'})}>Shortlist</button>
                                <button type="button" className="button shortlist-pick" aria-pressed={row.decision === 'hold'}
                                    disabled={decide.isPending || row.decision === 'hold'} onClick={() => decide.mutate({candidateId: row.candidate_id, decision: 'hold'})}>Hold</button>
                            </div>
                            {row.decision && <div className="shortlist-decision-meta">
                                <small><Check size={14} aria-hidden="true"/> {decisions[row.decision]}</small>
                                {row.decision === 'shortlisted' && row.status === 'completed' && (
                                    <Link className="shortlist-interview-link" to={'/interviews?job=' + encodeURIComponent(jobId) + '&candidate=' + encodeURIComponent(row.candidate_id)}>
                                        Prepare interview <ArrowUpRight size={14} aria-hidden="true"/>
                                    </Link>
                                )}
                            </div>}
                            {!row.decision && row.status !== 'completed' && <small>Verify screening before shortlisting.</small>}
                        </div>
                    </li>)}
                </ul></>}
            </Card>}
    </div>;
}
