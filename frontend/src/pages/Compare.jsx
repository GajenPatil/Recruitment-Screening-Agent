import { useState } from 'react';
import { useQueries, useQuery } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Card, EmptyState } from '../components/ui';
import { api } from '../lib/api';
export default function Compare() {
    const [jobId, setJobId] = useState('');
    const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => api('/jobs') });
    const candidates = useQuery({ queryKey: ['candidates', jobId], queryFn: () => api(`/candidates?job_id=${jobId}`), enabled: Boolean(jobId) });
    const results = useQuery({ queryKey: ['shortlisted-comparison', jobId], queryFn: () => api(`/jobs/${jobId}/shortlisted-comparison?limit=3`), enabled: Boolean(jobId) });
    const names = new Map((candidates.data ?? []).map(candidate => [candidate.id, String(candidate.profile.name ?? 'Unnamed candidate')]));
    const compared = results.data ?? [];
    const rubrics = useQuery({
        queryKey: ['rubrics', jobId],
        queryFn: () => api(`/jobs/${jobId}/rubrics`),
        enabled: Boolean(jobId && compared.length >= 2),
    });
    const rubricCriteria = rubrics.data?.find(item => item.id === compared[0]?.rubric_id)?.criteria ?? [];
    const resumeDetails = useQueries({
        queries: compared.map(candidate => ({
            queryKey: ['candidate-detail', candidate.candidate_id],
            queryFn: () => api(`/candidates/${candidate.candidate_id}`),
        })),
    });
    const loading = results.isLoading || candidates.isLoading;
    const failed = jobs.isError || results.isError || candidates.isError;

    return (
        <div className="compare-page">
            <header className="page-head">
                <div>
                    <h1>Compare candidates</h1>
                    <p>Review shortlisted candidates side by side.</p>
                </div>
                <Link className="text-button" to="/shortlist">Open shortlist</Link>
            </header>

            <Card className="compare-controls">
                <label>Hiring role
                    <select value={jobId} disabled={jobs.isLoading} onChange={event => setJobId(event.target.value)}>
                        <option value="">Select a job</option>
                        {jobs.data?.map(job => <option key={job.id} value={job.id}>{job.title}</option>)}
                    </select>
                </label>
                {compared.length >= 2 && <p className="compare-meta">Rubric v{compared[0].rubric_version} · {compared[0].screening_mode} mode · {compared.length} candidates</p>}
            </Card>

            {failed ? <EmptyState title="Could not load comparison" detail="Check your connection and refresh the page."/>
                : !jobId ? <EmptyState title="Choose a hiring role" detail="Select a job to compare its shortlisted candidates."/>
                : loading ? <div className="loading" role="status">Loading comparison…</div>
                : compared.length < 2 ? <EmptyState title="Shortlist at least two candidates" detail="Record a Shortlist decision for two or more screened candidates."/>
                : (
                    <Card className="comparison-table-card">
                        <div className="review-heading"><div><h2>Evidence comparison</h2><p>Compare shortlisted candidates against the same rubric.</p></div><span className="review-count">{compared.length} candidates</span></div>
                        <div className="comparison-scroll-note">Scroll sideways to see all candidates</div>
                        <div className="comparison-table-wrap" role="region" aria-label="Candidate comparison" tabIndex={0}>
                            <table className="comparison-table" style={{ '--candidate-count': compared.length }}>
                                <thead>
                                    <tr>
                                        <th scope="col">Criterion</th>
                                        {compared.map(result => (
                                            <th scope="col" key={result.candidate_id}>
                                                <strong>
                                                    <Link to={`/candidates?candidate=${encodeURIComponent(result.candidate_id)}`}>
                                                        {(names.get(result.candidate_id) ?? 'Candidate').replaceAll('_', ' ')}
                                                    </Link>
                                                </strong>
                                            </th>
                                        ))}
                                    </tr>
                                </thead>
                                <tbody>
                                    <tr>
                                        <th scope="row">Screening status</th>
                                        {compared.map(result => (
                                            <td key={result.candidate_id}>
                                                <span className={`badge ${result.status === 'completed' ? 'badge-good' : 'badge-warn'}`}>
                                                    {result.status === 'completed' ? 'Verified' : result.status.replaceAll('_', ' ')}
                                                </span>
                                            </td>
                                        ))}
                                    </tr>
                                    <tr className="comparison-group-label"><th colSpan={compared.length + 1}>Rubric evidence</th></tr>
                                    <CriterionRows details={resumeDetails} results={compared} rubricCriteria={rubricCriteria}/>
                                    <tr className="comparison-group-label"><th colSpan={compared.length + 1}>Resume highlights</th></tr>
                                    <ResumeRow label="Listed skills" details={resumeDetails} field="resume_skills"/>
                                    <ResumeRow label="Reported experience" details={resumeDetails} field="resume_experience"/>
                                </tbody>
                            </table>
                        </div>
                    </Card>
                )}
        </div>
    );
}

function CriterionRows({ details, results, rubricCriteria }) {
    const rubric = results[0]?.rubric_version;
    const matchingDetails = details.map(detail => {
        const current = detail.data?.latest_screening;
        return current && (current.rubric_version == null || current.rubric_version === rubric) ? current.criteria : [];
    });
    const labels = new Map(matchingDetails.flatMap(items => items.map(item => [item.criterion_id, item.name])));
    for (const criterion of rubricCriteria) labels.set(criterion.id, criterion.name);
    const criteria = Array.from(new Set(results.flatMap((result, index) =>
        (result.criterion_scores ?? matchingDetails[index]).map(item => item.criterion_id))));
    return criteria.map((id, criterionIndex) => <tr key={id}>
        <th scope="row">{labels.get(id) ?? `Criterion ${criterionIndex + 1}`}</th>
        {results.map((result, index) => {
            const item = (result.criterion_scores ?? matchingDetails[index]).find(criterion => criterion.criterion_id === id);
            const [quote, ...moreEvidence] = item?.evidence?.filter(citation => citation.quote?.trim()) ?? [];
            const rationale = item?.rationale?.trim();
            return <td key={result.candidate_id} className="comparison-evidence-cell">{item ? <>
                {quote && !item.missing_evidence
                    ? <EvidenceQuote citation={quote} preview/>
                    : <span className="comparison-status-label">{item.missing_evidence ? 'No resume evidence found' : 'No quote recorded'}</span>}
                {(rationale || (quote && !item.missing_evidence)) && <details className="comparison-details">
                    <summary>{quote && !item.missing_evidence ? 'View full evidence' : 'View assessment'}</summary>
                    {rationale && <p>{rationale}</p>}
                    {!item.missing_evidence && moreEvidence.map((citation, i) => <EvidenceQuote key={i} citation={citation}/>)}
                </details>}
            </> : <span className="comparison-muted">Not available under this rubric</span>}</td>;
        })}
    </tr>);
}

function EvidenceQuote({ citation, preview = false }) {
    return <figure className={preview ? 'comparison-citation comparison-citation-preview' : 'comparison-citation'}>
        <blockquote><p>&ldquo;{citation.quote}&rdquo;</p></blockquote>
        <figcaption>{citation.page_number ? 'Resume page ' + citation.page_number : 'Resume text'}</figcaption>
    </figure>;
}

function ResumeRow({ label, details, field }) {
    return <tr>
        <th scope="row">{label}</th>
        {details.map((detail, index) => {
            const value = detail.data?.[field];
            const items = Array.isArray(value) ? value : (value ?? '').split(/[,;|•]+/).map(item => item.trim()).filter(Boolean);
            return <td key={index}>
                {detail.isPending ? <span className="comparison-muted">Loading…</span>
                    : detail.isError ? <span className="comparison-muted">Could not load resume details</span>
                    : items.length ? <ul className="comparison-bullets">{items.map((item, itemIndex) => <li key={itemIndex}>{item}</li>)}</ul>
                    : <span className="comparison-muted">Not listed in resume</span>}
            </td>;
        })}
    </tr>;
}
