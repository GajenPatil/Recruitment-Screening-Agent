import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Brand, Button, Card } from '../components/ui';
import { api, saveTokens } from '../lib/api';
export default function Login() {
    const navigate = useNavigate();
    const [registering, setRegistering] = useState(false);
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
        catch {
            setError(registering
                ? 'Could not create the account. The email may already be registered.'
                : 'Invalid email or password.');
        }
        finally {
            setBusy(false);
        }
    }
    return (<main className="login">
      <Card>
        <Brand className="login-brand"/>
        <h1>{registering ? 'Create account' : 'Recruiter sign in'}</h1>
        <p>{registering ? 'Set up your recruitment workspace.' : 'Sign in to review candidates and screening results.'}</p>
        <form onSubmit={submit} aria-busy={busy}>
          <label htmlFor="login-email">Email</label>
          <input id="login-email" name="email" type="email" required autoComplete="email"/>
          <label htmlFor="login-password">Password</label>
          <div className="password-field">
            <input id="login-password" name="password" type={showPassword ? 'text' : 'password'} minLength={registering ? 12 : undefined} required aria-describedby={registering ? 'password-hint' : undefined} autoComplete={registering ? 'new-password' : 'current-password'}/>
            <button type="button" className="text-button" onClick={() => setShowPassword(value => !value)}>
              {showPassword ? 'Hide password' : 'Show password'}
            </button>
          </div>
          {registering && <small id="password-hint">Use at least 12 characters.</small>}
          {error && <div className="form-error" role="alert">{error}</div>}
          <Button type="submit" disabled={busy}>
            {busy ? (registering ? 'Creating account…' : 'Signing in…') : registering ? 'Create account' : 'Sign in'}
          </Button>
        </form>
        <button type="button" className="text-button login-switch" disabled={busy} onClick={() => {
            setRegistering(value => !value);
            setShowPassword(false);
            setError('');
        }}>
          {registering ? 'Already have an account? Sign in' : 'Create a recruiter account'}
        </button>
      </Card>
    </main>);
}
