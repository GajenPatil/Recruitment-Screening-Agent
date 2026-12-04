import { ArrowLeft, ArrowRight, Eye, EyeOff, X } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Brand, Button } from '../components/ui';
import { api, saveTokens } from '../lib/api';
import './Login.css';
export default function Login({ embedded = false, onDismiss }) {
    const navigate = useNavigate();
    const title = useRef(null);
    const [params, setParams] = useSearchParams();
    const modeKey = embedded ? 'account' : 'mode';
    const registering = params.get(modeKey) === 'signup';

    useEffect(() => {
        if (embedded) title.current?.focus({ preventScroll: true });
    }, [embedded]);
    const [showPassword, setShowPassword] = useState(false);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    async function submit(event) {
        event.preventDefault();
        setBusy(true);
        setError('');
        const form = new FormData(event.currentTarget);
        try {
            const tokens = await api(registering ? '/auth/register' : '/auth/login', {
                method: 'POST',
                body: JSON.stringify({ email: form.get('email'), password: form.get('password') }),
            });
            saveTokens(tokens);
            navigate('/');
        }
        catch (failure) {
            const status = failure?.status;
            if (status === 401 && !registering) {
                setError('Invalid email or password.');
            } else if (status === 409 && registering) {
                setError('This email is already registered. Sign in instead.');
            } else if (status === 403 && registering) {
                setError('New accounts are disabled in this workspace.');
            } else if (status === 422) {
                setError(registering
                    ? 'Enter a valid email address and a password of 12 to 128 characters.'
                    : 'Check that the email and password are entered correctly.');
            } else {
                setError('RecruitAI could not complete the request. Try again in a moment.');
            }
        }
        finally {
            setBusy(false);
        }
    }
    const panel = (
        <section className="sign-in-panel" aria-labelledby="sign-in-title">
            {embedded && <button type="button" className="sign-in-embedded-close" aria-label="Close account form"
                onClick={onDismiss}><X size={20} aria-hidden="true"/></button>}
            <h1 id="sign-in-title" ref={title} tabIndex={-1}>{registering ? 'Create an account' : 'Sign in'}</h1>
            <p className="sign-in-description">
                {registering ? 'Set up access to your recruiting workspace.' : 'Access your RecruitAI workspace.'}
            </p>
            <form className="sign-in-form" onSubmit={submit} aria-busy={busy}>
                <div className="sign-in-field">
                    <label htmlFor="login-email">Email address</label>
                    <input id="login-email" name="email" type="email" required autoComplete="email" autoCapitalize="none" spellCheck={false}/>
                </div>
                <div className="sign-in-field">
                    <label htmlFor="login-password">Password</label>
                    <div className="sign-in-password">
                        <input id="login-password" name="password" type={showPassword ? 'text' : 'password'}
                            minLength={registering ? 12 : undefined} maxLength={registering ? 128 : undefined}
                            required aria-describedby={registering ? 'password-hint' : undefined}
                            autoComplete={registering ? 'new-password' : 'current-password'}/>
                        <button type="button" className="sign-in-reveal" aria-label={showPassword ? 'Hide password' : 'Show password'}
                            aria-controls="login-password" onClick={() => setShowPassword(value => !value)}>
                            {showPassword ? <EyeOff size={19} aria-hidden="true"/> : <Eye size={19} aria-hidden="true"/>}
                        </button>
                    </div>
                    {registering && <small id="password-hint">Use 12 to 128 characters.</small>}
                </div>
                {error && <div className="form-error sign-in-error" role="alert">{error}</div>}
                <Button type="submit" className="sign-in-submit" disabled={busy}>
                    {busy ? (registering ? 'Creating account\u2026' : 'Signing in\u2026') : registering ? 'Create account' : 'Sign in'}
                    {!busy && <ArrowRight size={18} aria-hidden="true"/>}
                </Button>
            </form>
            <div className="sign-in-switch">
                <span>{registering ? 'Already have an account?' : 'New to RecruitAI?'}</span>
                <button type="button" disabled={busy} onClick={() => {
                    setParams(embedded ? { account: registering ? 'signin' : 'signup' } : registering ? {} : { mode: 'signup' }, { replace: true });
                    setShowPassword(false);
                    setError('');
                }}>{registering ? 'Sign in' : 'Create an account'}</button>
            </div>
        </section>
    );

    if (embedded) {
        return (
            <div className="sign-in sign-in-embedded" onKeyDown={event => {
                if (event.key === 'Escape') onDismiss();
            }}>
                {panel}
            </div>
        );
    }

    return (
        <main className="sign-in">
            <header className="sign-in-header">
                <div className="sign-in-header-inner">
                    <Brand className="sign-in-brand"/>
                    <Link className="sign-in-home" to="/"><ArrowLeft size={16} aria-hidden="true"/> Back to home</Link>
                </div>
            </header>
            <div className="sign-in-stage">
                {panel}
                <aside className="sign-in-editorial" aria-label="About RecruitAI">
                    <h2>Review resumes with evidence in view.</h2>
                    <img src={`${import.meta.env.BASE_URL}resume-evidence.svg`} width="560" height="480" alt=""/>
                </aside>
            </div>
        </main>
    );
}
