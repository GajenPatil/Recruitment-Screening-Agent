from recruitment_agent.ingestion.portfolio import portfolio_links


def test_portfolio_review_only_lists_explicit_non_github_https_links() -> None:
    resume = """
**Portfolio:** [Projects](https://example.com/work)
Personal website: https://example.com/work
Project site: https://sample.example/projects
Other links: https://unlabeled.example/profile
Portfolio: https://github.com/example/repo
Portfolio: https://sample.github.io/projects
Portfolio: http://insecure.example/page
Portfolio: https://person@example.com/private
Portfolio: https://127.0.0.1/page
"""
    assert portfolio_links(resume) == ["https://example.com/work", "https://sample.example/projects"]


def test_portfolio_review_caps_list_at_three() -> None:
    resume = "\n".join(f"Portfolio: https://example.com/project/{index}" for index in range(5))
    assert len(portfolio_links(resume)) == 3
