import { useEffect, useRef } from 'react';
import { ArrowRight } from 'lucide-react';
import { Link, useSearchParams } from 'react-router-dom';
import Login from './Login';
import { Brand } from '../components/ui';
import './Welcome.css';

export default function Welcome() {
    const [params, setParams] = useSearchParams();
    const account = params.get('account');
    const authOpen = account === 'signup' || account === 'signin';
    const signupLink = useRef(null);
    const signinLink = useRef(null);
    const lastTrigger = useRef(null);
    useEffect(() => {
        if (authOpen) {
            lastTrigger.current ??= account;
        } else if (lastTrigger.current) {
            const link = lastTrigger.current === 'signup' ? signupLink : signinLink;
            link.current?.focus({ preventScroll: true });
            lastTrigger.current = null;
        }
    }, [account, authOpen]);

    function closeAccount() {
        const next = new URLSearchParams(params);
        next.delete('account');
        setParams(next, { replace: true });
    }

    return (
        <div className="welcome">
            <header className="welcome-header">
                <div className="welcome-frame"><Brand/></div>
            </header>
            <main className="welcome-frame welcome-main">
                {authOpen ? <Login embedded onDismiss={closeAccount}/> : <div className="welcome-intro" data-enter>
                    <h1>Screen resumes.<br/>See the evidence.</h1>
                    <p>Score candidates against your hiring rubric, see the resume evidence behind each result, and decide who makes the shortlist.</p>
                    <div className="welcome-actions">
                        <Link ref={signupLink} className="welcome-primary" to="/?account=signup">Create account <ArrowRight size={18} aria-hidden="true"/></Link>
                        <Link ref={signinLink} className="welcome-secondary" to="/?account=signin">Sign in</Link>
                    </div>
                </div>}
                <img className="welcome-illustration" src={`${import.meta.env.BASE_URL}resume-evidence.svg`}
                    width="560" height="480" alt=""/>
            </main>
        </div>
    );
}
