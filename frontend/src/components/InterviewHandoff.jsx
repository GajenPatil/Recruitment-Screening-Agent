import { Download } from 'lucide-react';
import { useId } from 'react';

const categories = {
    technical: 'Technical',
    behavioral: 'HR and behavioral',
};

export default function InterviewHandoff({ jobTitle, questions, onStart }) {
    const headingId = useId();
    const title = jobTitle?.trim();
    const items = questions.filter(item => Object.hasOwn(categories, item.category) && item.question?.trim());
    if (!title || !items.length) return null;

    const pack = {
        schema_version: 1,
        job_title: title,
        questions: items.map(item => ({ category: item.category, question: item.question.trim() })),
    };
    const href = 'data:application/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(pack, null, 2));

    return (
        <details className="card interview-handoff" aria-labelledby={headingId}>
            <summary id={headingId}>Interview handoff</summary>
            <p className="analytics-note">
                Review the job title and questions, then start the interview in RecruitAI or download a copy.
                Nothing is sent outside the app.
            </p>
            <div className="handoff-preview">
                <p><strong>Job title:</strong> {pack.job_title}</p>
                <ol>
                    {pack.questions.map(({ category, question }, index) => (
                        <li key={index}>
                            <small>{categories[category]}</small>
                            <p>{question}</p>
                        </li>
                    ))}
                </ol>
            </div>
            <p className="analytics-note">Check the wording for personal details before sharing the file.</p>
            <div className="session-actions">
                {onStart && <button type="button" className="button" onClick={() => onStart(pack)}>
                    Start interview session
                </button>}
                <a className="text-button" href={href} download="interview-handoff.json">
                    <Download size={16} aria-hidden="true"/> Download interview pack
                </a>
            </div>
        </details>
    );
}