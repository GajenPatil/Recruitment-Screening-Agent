import { useQuery } from '@tanstack/react-query';
import { CheckCircle2, Link2, Server, ShieldCheck, TriangleAlert } from 'lucide-react';
import { Card, EmptyState } from '../components/ui';
import { api } from '../lib/api';
export default function Settings() {
    const settings = useQuery({ queryKey: ['runtime-settings'], queryFn: () => api('/settings/runtime') });
    if (settings.isLoading)
        return <div className="loading">Loading runtime settings…</div>;
    if (!settings.data)
        return <EmptyState title="Settings unavailable" detail="Check your session and API connection."/>;
    const value = settings.data;
    return <><div className="page-head"><div><h1>Runtime settings</h1><p>Review security limits, provider selection, and integration readiness. Secrets are never exposed.</p></div><span className="badge badge-good">{value.environment}</span></div><div className="settings-grid"><Card><div className="settings-title"><Server /><div><h2>Agent runtime</h2><p>Active inference configuration.</p></div></div><dl className="settings-list"><div><dt>Provider</dt><dd>{value.llm_provider}</dd></div><div><dt>Model</dt><dd>{value.llm_model}</dd></div><div><dt>Timeout</dt><dd>{value.agent_timeout_seconds}s</dd></div><div><dt>Retries</dt><dd>{value.agent_max_retries}</dd></div></dl></Card><Card><div className="settings-title"><ShieldCheck /><div><h2>Security limits</h2><p>Upload and account controls.</p></div></div><dl className="settings-list"><div><dt>Public registration</dt><dd>{value.public_registration ? 'Enabled' : 'Disabled'}</dd></div><div><dt>Maximum upload</dt><dd>{value.max_upload_megabytes} MB</dd></div><div><dt>Environment</dt><dd>{value.environment}</dd></div></dl></Card><Card className="integration-card"><div className="settings-title"><Link2 /><div><h2>Integrations</h2><p>Configuration presence only; credentials remain private.</p></div></div><div className="integration-list">{value.integrations.map(item => <div key={item.name}>{item.configured ? <CheckCircle2 className="integration-ok"/> : <TriangleAlert className="integration-warn"/>}<div><strong>{item.name}</strong><small>{item.detail}</small></div><span className={`badge ${item.configured ? 'badge-good' : 'badge-warn'}`}>{item.configured ? 'Configured' : 'Not configured'}</span></div>)}</div></Card></div></>;
}
