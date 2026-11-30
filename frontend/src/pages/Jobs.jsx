import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { BriefcaseBusiness, FileUp, Plus, Search, Trash2 } from 'lucide-react';
import { Card, EmptyState } from '../components/ui';
import { api } from '../lib/api';
const emptyCriterion = () => ({ name: '', description: '', weight: 0 });

function JobDescription({ description }) {
    const blocks = [];
    for (const line of description.split(/\r?\n/)) {
        const text = line.trim();
        if (!text) continue;
        const bullet = text.match(/^[-*•]\s+(.+)$/);
        const heading = text.match(/^#{1,6}\s+(.+)$/);
        if (bullet) {
            if (blocks.at(-1)?.type !== 'list') blocks.push({ type: 'list', items: [] });
            blocks.at(-1).items.push(bullet[1]);
        } else {
            blocks.push({ type: heading ? 'heading' : 'text', text: heading?.[1] ?? text });
        }
    }

    return <details className="job-description">
        <summary>Job description</summary>
        <div className="job-description-body">
            {blocks.map((block, index) => {
                if (block.type === 'heading') return <h4 key={index}>{block.text}</h4>;
                if (block.type === 'list') {
                    return <ul key={index}>{block.items.map((item, itemIndex) => <li key={itemIndex}>{item}</li>)}</ul>;
                }
                return <p key={index}>{block.text}</p>;
            })}
        </div>
    </details>;
}
function RubricEditor({ job, close }) {
    const queryClient = useQueryClient();
    const [criteria, setCriteria] = useState([
        { name: 'Required skills', description: 'Required technical capabilities.', weight: 50 },
        { name: 'Relevant experience', description: 'Depth of demonstrated delivery experience.', weight: 30 },
        { name: 'Role alignment', description: 'Experience relevant to the role responsibilities.', weight: 20 },
    ]);
    const rubrics = useQuery({
        queryKey: ['rubrics', job.id],
        queryFn: () => api(`/jobs/${job.id}/rubrics`),
    });
    const create = useMutation({
        mutationFn: () => api(`/jobs/${job.id}/rubrics`, {
            method: 'POST', body: JSON.stringify({ criteria }),
        }),
        onSuccess: () => queryClient.invalidateQueries({ queryKey: ['rubrics', job.id] }),
    });
    const approve = useMutation({
        mutationFn: (rubricId) => api(`/jobs/${job.id}/rubrics/${rubricId}/approve`, { method: 'POST' }),
        onSuccess: () => queryClient.invalidateQueries({ queryKey: ['rubrics', job.id] }),
    });
    const suggest = useMutation({
        mutationFn: () => api(`/jobs/${job.id}/rubric-suggestion`, { method: 'POST' }),
        onSuccess: result => setCriteria(result.criteria.map(criterion => ({
            name: criterion.name,
            description: criterion.description,
            weight: Number(criterion.weight),
        }))),
    });
    const total = criteria.reduce((sum, item) => sum + Number(item.weight || 0), 0);
    const update = (index, patch) => setCriteria(items => items.map((item, itemIndex) => itemIndex === index ? { ...item, ...patch } : item));
    return <Card className="form-card">
    <div className="section-title"><div>
      <h2>{job.title}</h2><p>Generate a draft from the job description or edit criteria manually. Weights must total exactly 100%.</p></div>
      <div className="record-actions"><button className="text-button" disabled={suggest.isPending} onClick={() => suggest.mutate()}>{suggest.isPending ? 'Generating…' : 'Generate rubric'}</button><button className="text-button" onClick={close}>Close</button></div>
    </div>
    <div className="rubric-grid">{criteria.map((criterion, index) => <div className="criterion-row" key={index}>
        <label>Criterion<input value={criterion.name} maxLength={120} onChange={event => update(index, { name: event.target.value })}/></label>
        <label>What to look for<input value={criterion.description} maxLength={1000} onChange={event => update(index, { description: event.target.value })}/></label>
        <label>Weight<input type="number" min="1" max="100" value={criterion.weight || ''} onChange={event => update(index, { weight: Number(event.target.value) })}/></label>
        <button aria-label="Remove criterion" className="icon-button" disabled={criteria.length === 1} onClick={() => setCriteria(items => items.filter((_, itemIndex) => itemIndex !== index))}>
          <Trash2 size={17}/>
        </button>
      </div>)}</div>
    <div className="rubric-actions">
      <button className="text-button" onClick={() => setCriteria(items => [...items, emptyCriterion()])}>
        <Plus size={15}/>Add criterion
      </button>
      <span className={`weight-total ${total === 100 ? 'valid' : ''}`}>Total: {total}%</span>
      <button className="button" disabled={total !== 100 || criteria.some(item => !item.name || !item.description) || create.isPending} onClick={() => create.mutate()}>{create.isPending ? 'Saving…' : 'Save draft'}</button>
    </div>
    {create.isError && <div className="form-error">The rubric could not be saved.</div>}
    {suggest.isError && <div className="form-error">AI rubric generation is unavailable. Check the configured provider, or continue editing manually.</div>}
    <div className="rubric-history"><h3>Version history</h3>
      {!rubrics.data?.length ? <p>No rubric versions yet.</p> : rubrics.data.map(rubric => <div className="rubric-version" key={rubric.id}><div><strong>Version {rubric.version}</strong>
          <small>{rubric.criteria.length} criteria · 100% total</small></div>
          <span className={`badge ${rubric.status === 'approved' ? 'badge-good' : 'badge-warn'}`}>{rubric.status}</span>
          {rubric.status === 'draft' && <button className="button" disabled={approve.isPending} onClick={() => approve.mutate(rubric.id)}>Approve</button>}
        </div>)}</div>
  </Card>;
}
export default function Jobs() {
    const queryClient = useQueryClient();
    const [creating, setCreating] = useState(false);
    const [selected, setSelected] = useState(null);
    const [search, setSearch] = useState('');
    const [description, setDescription] = useState('');
    const [descriptionFile, setDescriptionFile] = useState('');
    const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => api('/jobs') });
    const createJob = useMutation({
        mutationFn: (job) => api('/jobs', {
            method: 'POST', body: JSON.stringify(job),
        }),
        onSuccess: () => {
            queryClient.invalidateQueries({ queryKey: ['jobs'] });
            setCreating(false);
            setDescription('');
            setDescriptionFile('');
        },
    });
    const extractDescription = useMutation({
        mutationFn: (file) => {
            const body = new FormData();
            body.append('file', file);
            return api('/jobs/description/extract', { method: 'POST', body });
        },
        onSuccess: result => {
            setDescription(result.description);
            setDescriptionFile(result.filename);
        },
    });
    const deleteJob = useMutation({
        mutationFn: (jobId) => api(`/jobs/${jobId}`, { method: 'DELETE' }),
        onSuccess: (_, jobId) => {
            if (selected?.id === jobId)
                setSelected(null);
            queryClient.invalidateQueries();
        },
    });
    const visible = (jobs.data ?? []).filter(job => `${job.title} ${job.description}`.toLowerCase().includes(search.toLowerCase()));
    function submit(event) {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        createJob.mutate({ title: String(form.get('title')), description });
    }
    function closeCreateForm() {
        setCreating(false);
        setDescription('');
        setDescriptionFile('');
        extractDescription.reset();
    }
    function confirmDelete(job) {
        if (window.confirm(`Delete “${job.title}” and all its resumes, candidates, scores, and decisions? This cannot be undone.`)) {
            deleteJob.mutate(job.id);
        }
    }
    return <><div className="page-head"><div>
    <h1>Job management</h1><p>Create roles and approve weighted screening rubrics.</p></div>
    <button className="button" onClick={() => setCreating(true)}><Plus size={17}/>Create job</button>
  </div>
  {creating && <Card className="form-card"><div className="section-title"><div><h2>New role</h2>
    <p>Start with the exact job description used for screening.</p></div>
    <button className="text-button" onClick={closeCreateForm}>Cancel</button></div>
    <form onSubmit={submit} className="stack-form"><label>Role title<input name="title" required maxLength={200}/></label>
      <label>Import job description (optional)<input type="file" accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" onChange={event => {
                const file = event.target.files?.[0];
                if (file)
                    extractDescription.mutate(file);
            }}/></label>
      {extractDescription.isPending && <small><FileUp size={14}/> Extracting document text…</small>}
      {descriptionFile && !extractDescription.isPending && <small><FileUp size={14}/> Loaded {descriptionFile}</small>}
      {extractDescription.isError && <div className="form-error">Could not read this file. Upload a valid PDF or DOCX containing selectable text.</div>}
      <label>Job description
        <small className="job-description-hint">Paste text or import a PDF or DOCX. Review and edit the description before saving.</small>
        <textarea name="description" required maxLength={50000} rows={12} value={description} onChange={event => setDescription(event.target.value)} placeholder={'Role summary\n\nResponsibilities\n\nRequired skills and experience'}/>
      </label>
      <button className="button" disabled={createJob.isPending || extractDescription.isPending || !description.trim()}>
        Create job
      </button></form></Card>}
  {selected && <RubricEditor job={selected} close={() => setSelected(null)}/>}
  {deleteJob.isError && <div className="form-error">The job could not be deleted. Wait for active processing to finish.</div>}
  <Card><div className="toolbar"><label><Search size={17}/><input value={search} onChange={event => setSearch(event.target.value)} aria-label="Search jobs" placeholder="Search roles…"/></label>
    <span className="badge">{visible.length} roles</span></div>
    {jobs.isLoading ? <div className="loading" role="status">Loading jobs…</div> : jobs.isError ? <EmptyState title="Could not load jobs" detail="Check your connection and refresh the page."/> : !visible.length
            ? <EmptyState title={search ? "No matching roles" : "No roles yet"} detail={search ? "Try a different job title." : "Create a role to configure its screening rubric."}/>
            : <div className="record-grid">{visible.map(job => <article className="record" key={job.id}>
        <span className="record-icon"><BriefcaseBusiness size={19}/></span>
        <div><h3>{job.title}</h3></div>
        <div className="record-actions"><button className="text-button" onClick={() => setSelected(job)}>Configure rubric</button>
          <button className="delete-button" disabled={deleteJob.isPending} onClick={() => confirmDelete(job)}>
            <Trash2 size={16}/>Delete
          </button></div>
        <JobDescription description={job.description}/>
      </article>)}</div>}
  </Card></>;
}
