import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { FileArchive, FileText, Trash2, UploadCloud } from 'lucide-react';
import { Card, EmptyState } from '../components/ui';
import { api } from '../lib/api';
export default function Uploads() {
    const queryClient = useQueryClient();
    const [showForm, setShowForm] = useState(false);
    const jobs = useQuery({ queryKey: ['jobs'], queryFn: () => api('/jobs') });
    const batches = useQuery({
        queryKey: ['batches'],
        queryFn: () => api('/upload-batches'),
        refetchInterval: query => query.state.data?.some(batch => batch.status === 'processing') ? 2000 : false,
    });
    const upload = useMutation({
        mutationFn: async ({ jobId, name, files }) => {
            const batch = await api('/upload-batches', { method: 'POST', body: JSON.stringify({ job_id: jobId, name }) });
            const body = new FormData();
            files.forEach(file => body.append('files', file));
            await api(`/upload-batches/${batch.id}/documents`, { method: 'POST', body });
            return api(`/upload-batches/${batch.id}/process`, { method: 'POST' });
        },
        onSuccess: () => { queryClient.invalidateQueries({ queryKey: ['batches'] }); setShowForm(false); },
    });
    const remove = useMutation({
        mutationFn: (batchId) => api(`/upload-batches/${batchId}`, { method: 'DELETE' }),
        onSuccess: () => queryClient.invalidateQueries({ queryKey: ['batches'] }),
    });
    function submit(event) {
        event.preventDefault();
        const form = new FormData(event.currentTarget);
        const input = event.currentTarget.elements.namedItem('files');
        upload.mutate({ jobId: String(form.get('jobId')), name: String(form.get('name')), files: Array.from(input.files ?? []) });
    }
    function deleteBatch(batch) {
        remove.reset();
        if (window.confirm(`Delete batch “${batch.name}” and all of its uploaded resumes?`))
            remove.mutate(batch.id);
    }
    const jobNames = new Map((jobs.data ?? []).map(job => [job.id, job.title]));
    return <><div className="page-head"><div><h1>Resume uploads</h1><p>Upload individual PDF/DOCX resumes or a ZIP archive for bulk processing.</p></div><button className="button" onClick={() => setShowForm(true)}><UploadCloud size={17}/>Upload resumes</button></div>{showForm && <Card className="form-card"><div className="section-title"><div><h2>New upload batch</h2><p>Files are signature-validated and treated as untrusted content.</p></div><button className="text-button" onClick={() => setShowForm(false)}>Cancel</button></div><form className="stack-form" onSubmit={submit}><label>Job<select name="jobId" required defaultValue=""><option value="" disabled>Select a role</option>{jobs.data?.map(job => <option key={job.id} value={job.id}>{job.title}</option>)}</select></label><label>Batch name<input name="name" required maxLength={200} placeholder="December applicants"/></label><label>Resume files or ZIP archive<input name="files" type="file" accept=".pdf,.docx,.zip,application/pdf,application/zip,application/vnd.openxmlformats-officedocument.wordprocessingml.document" multiple required/></label><small><FileArchive size={14}/> ZIP archives may contain up to 100 PDF/DOCX resumes.</small>{upload.isError && <div className="form-error">Upload failed. Confirm file types, size limits, and API availability.</div>}<button className="button" disabled={upload.isPending || !jobs.data?.length}>{upload.isPending ? 'Uploading and processing…' : 'Upload and process'}</button></form></Card>}<Card>{batches.isLoading ? <div className="loading">Loading batches…</div> : batches.isError ? <EmptyState title="Could not load upload batches" detail="Check your session and API connection."/> : !batches.data?.length ? <EmptyState title="No resume batches yet" detail="Create a job, then upload the first set of candidate resumes."/> : <div className="record-grid">{batches.data.map(batch => <article className="record" key={batch.id}><span className="record-icon"><FileText size={19}/></span><div><h3>{batch.name}</h3><p>{jobNames.get(batch.job_id) ?? 'Job'} · {batch.document_count} documents</p><small>{batch.id}</small></div><span className={`badge ${batch.status === 'completed' ? 'badge-good' : ''}`}>{batch.status.replace('_', ' ')}</span><button className="icon-button" aria-label={`Delete ${batch.name}`} title="Delete batch" disabled={remove.isPending || batch.status === 'processing'} onClick={() => deleteBatch(batch)}><Trash2 size={17}/></button></article>)}</div>}{remove.isError && <div className="form-error">The batch could not be deleted. Processing batches must finish first.</div>}</Card></>;
}
