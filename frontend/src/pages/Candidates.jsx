import { useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import { FileCheck2, Search, ShieldAlert } from 'lucide-react';
import { Card, EmptyState } from '../components/ui';
import { api } from '../lib/api';
export default function Candidates() {
    const [jobId, setJobId] = useState('');
    const [search, setSearch] = useState('');
    const [params, setParams] = useSearchParams();
    const candidateId = params.get('candidate');
    const reviewOnly = params.get('review') === '1';
    const [selectedId, setSelectedId] = useState(null);
    const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => api('/jobs') });
    const candidates = useQuery({ queryKey: ['candidates', jobId], queryFn: () => api(`/candidates${jobId ? `?job_id=${jobId}` : ''}`) });
    const jobNames = new Map((jobs.data ?? []).map(job => [job.id, job.title]));
    const candidateNames = new Map((candidates.data ?? []).map(item => [item.id, item.profile.name ?? 'Unnamed candidate']));
    const selected = candidates.data?.find(candidate => candidate.id === (selectedId ?? candidateId));
    const details = useQuery({
        queryKey: ['candidate-detail', selected?.id],
        queryFn: () => api(`/candidates/${selected.id}`),
        enabled: Boolean(selected),
    });
    const closeProfile = () => {
        setSelectedId(null);
        if (candidateId) setParams(current => {
            const next = new URLSearchParams(current);
            next.delete('candidate');
            return next;
        });
    };
    const visible = useMemo(() => (candidates.data ?? []).filter(candidate => (!reviewOnly || candidate.requires_human_review) && (!candidateId || candidate.id === candidateId) && JSON.stringify(candidate.profile).toLowerCase().includes(search.toLowerCase())), [candidates.data, search, reviewOnly, candidateId]);
    return <><div className="page-head"><div><h1>Candidate directory</h1><p>Search processed resumes and inspect the source-aware profile created during ingestion.</p></div>{reviewOnly ? <button className="text-button" onClick={() => setParams({})}>Clear needs-review filter</button> : <span className="badge">{visible.length} candidates</span>}</div>{selected && <Card className="candidate-detail resume-overview">
        <div className="section-title">
            <div><h2>{String(selected.profile.name ?? 'Unnamed candidate').replaceAll('_', ' ')}</h2>
                <p>{jobNames.get(selected.job_id) ?? 'Hiring role'}</p></div>
            <button className="text-button" onClick={closeProfile}>Close</button>
        </div>
        <h3>Resume summary</h3>
        {details.isLoading ? <p role="status">Loading resume summary…</p>
            : details.isError ? <p role="alert">Could not load the resume summary.</p>
            : <p>{details.data?.resume_summary ?? 'This resume does not contain a separate summary section.'}</p>}
        {details.data?.latest_screening && <ScreeningReview screening={details.data.latest_screening}/>}
        {details.data?.resume_skills && <>
            <h3>Listed skills</h3>
            <p>{details.data.resume_skills}</p>
        </>}
        {details.data && <>
            <h3>Potential skill gaps</h3>
            {details.data.skill_gaps?.length ? <ul className="comparison-bullets">
                {details.data.skill_gaps.map(gap => <li key={gap}>{gap}</li>)}
            </ul> : <p>{details.data.has_screening ? 'The latest scored run did not flag a criterion with missing support.' : 'Screen this candidate to identify possible gaps in the resume.'}</p>}
            <h3>Similar roles</h3>
            {details.data.similar_roles?.length ? <ul className="comparison-bullets">
                {details.data.similar_roles.map(role => <li key={role.id}><strong>{role.title}</strong> · {role.matched_skills.join(', ')}</li>)}
            </ul> : <p>No matches based on listed skills and other job descriptions.</p>}
        </>}
        {details.data && <details className="job-description candidate-portfolio">
            <summary>Portfolio review</summary>
            {details.data.portfolio_links?.length ? (
                <>
                    <p>Resume links for manual review. They do not affect screening scores.</p>
                    <ul className="comparison-bullets">{details.data.portfolio_links.map(link => (
                        <li key={link}><a className="text-button" href={link} target="_blank" rel="noopener noreferrer">
                            {new URL(link).hostname} (new tab)
                        </a></li>
                    ))}</ul>
                </>
            ) : <p>No eligible HTTPS portfolio link was labeled in the resume.</p>}
        </details>}
        <EmailDraft key={selected.id} candidateId={selected.id}/>
    </Card>}<EvidenceSearch key={jobId} jobId={jobId} names={candidateNames} onSelect={id => {
        setSelectedId(id);
        if (candidateId) setParams({});
    }}/><Card><div className="toolbar"><label><Search size={17}/><input value={search} onChange={event => setSearch(event.target.value)} placeholder="Search names, skills, or summaries…" aria-label="Search candidates"/></label><select value={jobId} onChange={event => setJobId(event.target.value)} aria-label="Filter by job"><option value="">All jobs</option>{jobs.data?.map(job => <option value={job.id} key={job.id}>{job.title}</option>)}</select></div>{candidates.isLoading ? <div className="loading">Loading candidates…</div> : candidates.isError ? <EmptyState title="Could not load candidates" detail="Check your session and API connection."/> : !visible.length ? <EmptyState title="No processed candidates" detail="Upload and process resumes to populate this directory."/> : <div className="candidate-cards">{visible.map(candidate => <button className={`candidate-card ${selected?.id === candidate.id ? 'selected' : ''}`} key={candidate.id} onClick={() => setSelectedId(candidate.id)}><span className="record-icon">{candidate.requires_human_review ? <ShieldAlert size={19}/> : <FileCheck2 size={19}/>}</span><div><h3>{String(candidate.profile.name ?? 'Unnamed candidate')}</h3><p>{jobNames.get(candidate.job_id) ?? 'Unknown job'}</p><small>{String(candidate.profile.source_filename ?? candidate.document_id)}</small></div><span className={`badge ${candidate.requires_human_review ? 'badge-warn' : 'badge-good'}`}>{candidate.requires_human_review ? 'Needs review' : 'Ready'}</span></button>)}</div>}</Card></>;
}

function EvidenceSearch({ jobId, names, onSelect }) {
    const [query, setQuery] = useState('');
    const search = useMutation({
        mutationFn: ({ phrase, role }) => {
            const queryParams = new URLSearchParams({ q: phrase });
            if (role) queryParams.set('job_id', role);
            return api(`/candidates/evidence-search?${queryParams}`);
        },
    });
    const results = search.data;
    return (
        <details className="card form-card analytics-retrieval">
            <summary>Search resume evidence</summary>
            <form className="stack-form" onSubmit={event => {
                event.preventDefault();
                if (query.trim().length > 1) search.mutate({ phrase: query.trim(), role: jobId });
            }}>
                <label>Search the candidate pool
                    <input value={query} onChange={event => setQuery(event.target.value)}
                        placeholder="e.g. Python and FastAPI" minLength={2} maxLength={240} required/>
                </label>
                <button type="submit" className="button" disabled={search.isPending || query.trim().length < 2}>
                    {search.isPending ? 'Searching…' : 'Search evidence'}
                </button>
            </form>
            {search.isError && <p role="alert" className="form-error">Could not search resumes. Try again.</p>}
            {results && <>
                <p role="status" className="analytics-note">
                    {results.hits.length} matching candidates · {results.mode === 'vector_reranked' ? 'Semantic search' : 'Keyword search'}
                </p>
                <ul className="comparison-bullets">
                    {results.hits.map(hit => (
                        <li key={hit.candidate_id}>
                            <button type="button" className="text-button" onClick={() => onSelect(hit.candidate_id)}>
                                {names.get(hit.candidate_id) ?? 'Open candidate'}
                            </button>
                            <p>{hit.quote}</p>
                            {hit.page_number && <small>Resume page {hit.page_number}</small>}
                        </li>
                    ))}
                </ul>
            </>}
        </details>
    );
}

function ScreeningReview({ screening }) {
    const needsReview = screening.criteria.filter(item => item.evidence_status !== 'verified');
    return <section className="candidate-screening-review">
        <div className="section-title"><div><h3>Criterion review</h3><p>{needsReview.length ? `${needsReview.length} criterion item(s) need attention.` : 'Every scored criterion has verified evidence.'}</p></div><span className={`badge ${screening.status === 'completed' ? 'badge-good' : 'badge-warn'}`}>{screening.status.replaceAll('_', ' ')}</span></div>
        <div className="candidate-criteria">{screening.criteria.map(item => <details key={item.criterion_id}><summary><span><strong>{item.name}</strong><small>{item.weight}% weight · {item.evidence_status.replaceAll('_', ' ')}</small></span></summary><div><p>{item.rationale}</p>{item.evidence?.length ? item.evidence.map((citation, index) => <blockquote key={index}><p>“{citation.quote}”</p><small>{citation.page_number ? `Page ${citation.page_number}` : 'Text extraction'}{citation.text_location ? ` · ${citation.text_location}` : ''}</small></blockquote>) : <p className="form-error">The resume did not establish this criterion.</p>}</div></details>)}</div>
    </section>;
}

function EmailDraft({ candidateId }) {
    const [draft, setDraft] = useState(null);
    const generate = useMutation({
        mutationFn: draftType => api(`/candidates/${candidateId}/email-draft`, {
            method: 'POST', body: JSON.stringify({ draft_type: draftType }),
        }),
        onSuccess: result => setDraft({ subject: result.subject, body: result.body }),
    });

    return <div className="email-drafts">
        <h3>Candidate email drafts</h3>
        <div className="record-actions">
            <button className="text-button" disabled={generate.isPending} onClick={() => generate.mutate('interview_invite')}>Draft interview invite</button>
            <button className="text-button" disabled={generate.isPending} onClick={() => generate.mutate('rejection')}>Draft rejection</button>
        </div>
        {generate.isPending && <p role="status">Preparing an editable draft…</p>}
        {generate.isError && <p className="form-error" role="alert">The AI draft is unavailable. Check the configured provider and try again.</p>}
        {draft && <div className="stack-form">
            <label>Subject<input value={draft.subject} onChange={event => setDraft({ ...draft, subject: event.target.value })}/></label>
            <label>Message<textarea rows={8} value={draft.body} onChange={event => setDraft({ ...draft, body: event.target.value })}/></label>
            <p>This is an unsent draft. Review and copy it into your email client only when approved.</p>
        </div>}
    </div>;
}
