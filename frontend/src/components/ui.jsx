import clsx from 'clsx';

export function Brand({ className }) {
    return (
        <div className={clsx('brand', className)}>
            <img className="brand-mark" src={`${import.meta.env.BASE_URL}recruitai-mark.svg`} width="36" height="36" alt=""/>
            <div><strong>RecruitAI</strong></div>
        </div>
    );
}
export function Button({ className, ...props }) {
    return <button className={clsx('button', className)} {...props}/>;
}
export function Card({ children, className }) {
    return <section className={clsx('card', className)}>{children}</section>;
}
export function Badge({ children, tone = 'neutral' }) {
    return <span className={`badge badge-${tone}`}>{children}</span>;
}
export function EmptyState({ title, detail }) {
    return <Card className="empty"><h3>{title}</h3><p>{detail}</p></Card>;
}
