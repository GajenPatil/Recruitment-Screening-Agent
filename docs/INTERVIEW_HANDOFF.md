# Interview handoff

In RecruitAI, open **More tools → Interviews**, select a hiring role and a shortlisted candidate, and wait for the tailored questions. Open **Interview handoff** to review the job title and questions, then choose **Download interview pack**.

The JSON file is created in the browser. No external request is made. The export excludes candidate identifiers, resumes, scores, citations, and rationales. Review the free-text questions before sharing.

## Export format (version 1)

```json
{
  "schema_version": 1,
  "job_title": "Software Engineer",
  "questions": [
    { "category": "technical", "question": "How do you test an API?" },
    { "category": "behavioral", "question": "How do you handle feedback?" }
  ]
}
```

Choose **Start interview session** to use the same pack inside RecruitAI. Record answers one question at a time, then review and download the notes. Session notes are not saved to the database, sent to an external provider, or scored automatically.