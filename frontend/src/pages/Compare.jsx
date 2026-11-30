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
                    <h1>Compare shortlisted candidates</h1>
                    <p>Review resume highlights and screening scores side by side.</p>
                </div>
                <Link className="text-button" to="/shortlist">Open ranked shortlist</Link>
            </header>

            <Card className="compare-controls">
                <label>Hiring role
                    <select value={jobId} disabled={jobs.isLoading} onChange={event => setJobId(event.target.value)}>
                        <option value="">Select a job</option>
                        {jobs.data?.map(job => <option key={job.id} value={job.id}>{job.title}</option>)}
                    </select>
                </label>
                {compared.length >= 2 && <p>Rubric v{compared[0].rubric_version} · {compared[0].screening_mode} mode · {compared.length} candidates</p>}
            </Card>

            {failed ? <EmptyState title="Could not load comparison" detail="Check your connection and refresh the page."/>
                : !jobId ? <EmptyState title="Choose a hiring role" detail="Select a job to compare its shortlisted candidates."/>
                : loading ? <div className="loading" role="status">Loading comparison…</div>
                : compared.length < 2 ? <EmptyState title="Shortlist at least two candidates" detail="Record a Shortlist decision for two or more screened candidates."/>
                : (
                    <Card className="comparison-table-card">
                        <div className="comparison-scroll-note">Scroll sideways to see all candidates</div>
                        <div className="comparison-table-wrap" role="region" aria-label="Candidate comparison" tabIndex={0}>
                            <table className="comparison-table" style={{ '--candidate-count': compared.length }}>
                                <thead>
                                    <tr>
                                        <th scope="col">Candidate overview</th>
                                        {compared.map(result => (
                                            <th scope="col" key={result.candidate_id}>
                                                <span className="table-meta">Screening rank #{result.rank}</span>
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
                                        <th scope="row">Overall score</th>
                                        {compared.map(result => <td key={result.candidate_id}><strong className="comparison-overall">{result.total_score}<small> / 100</small></strong></td>)}
                                    </tr>
                                    <tr>
                                        <th scope="row">Screening status</th>
                                        {compared.map(result => (
                                            <td key={result.candidate_id}>
                                                <span className={`badge ${result.status === 'completed' ? 'badge-good' : 'badge-warn'}`}>
                                                    {result.status.replaceAll('_', ' ')}
                                                </span>
                                            </td>
                                        ))}
                                    </tr>
                                    <tr><th scope="row">Evidence coverage</th>{compared.map(result => <td key={result.candidate_id}><strong>{result.evidence_coverage}%</strong><p>Verified rubric weight</p></td>)}</tr>
                                    <CriterionRows details={resumeDetails}/>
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

function CriterionRows({ details }) {
    const criteria = details.find(detail => detail.data?.latest_screening)?.data?.latest_screening?.criteria ?? [];
    return criteria.map(criterion => <tr key={criterion.criterion_id}>
        <th scope="row">{criterion.name}<small>{criterion.weight}% weight</small></th>
        {details.map((detail, index) => {
            const item = detail.data?.latest_screening?.criteria?.find(candidateCriterion => candidateCriterion.criterion_id === criterion.criterion_id);
            return <td key={index}>{item ? <><strong className="comparison-overall">{item.score}<small> / 100</small></strong><details className="comparison-details"><summary>Assessment details</summary><p>{item.rationale}</p>{item.evidence?.[0] && <blockquote><p>“{item.evidence[0].quote}”</p><small>{item.evidence[0].page_number ? `Page ${item.evidence[0].page_number}` : 'Text extraction'}</small></blockquote>}</details></> : <span className="comparison-muted">Not available under this rubric</span>}</td>;
        })}
    </tr>);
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
