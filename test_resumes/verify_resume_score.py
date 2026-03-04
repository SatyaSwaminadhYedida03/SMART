"""
Test Script: Verify test resume scores against the Smart Hiring scoring system.
Usage: python test_resumes/verify_resume_score.py
"""

import sys
import os

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.scoring_config import ScoringConfig
from backend.utils.matching import extract_skills, calculate_skill_match, compute_overall_score, analyze_candidate


def load_resume():
    resume_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'test_max_score_resume.txt')
    with open(resume_path, 'r', encoding='utf-8') as f:
        return f.read()


# ── Sample job descriptions to test against ────────────────────────────────────

JOB_DESCRIPTIONS = {
    "Senior Full-Stack Developer": {
        "description": (
            "We are looking for a Senior Full-Stack Developer with experience in "
            "Python, JavaScript, React, Node.js, Django, and cloud platforms (AWS/Azure/GCP). "
            "The ideal candidate has 5+ years of experience building scalable web applications, "
            "REST APIs, microservices, and CI/CD pipelines. Experience with Docker, Kubernetes, "
            "SQL databases (PostgreSQL, MySQL), NoSQL (MongoDB, Redis), and agile/scrum "
            "methodologies is required. Machine learning experience is a plus."
        ),
        "skills": [
            "python", "javascript", "react", "node.js", "django", "aws", "azure", "gcp",
            "rest api", "microservices", "ci/cd", "docker", "kubernetes",
            "postgresql", "mysql", "mongodb", "redis", "agile", "scrum",
            "machine learning"
        ],
        "experience_required": "5",
        "education_requirement": "bachelor"
    },
    "ML Engineer": {
        "description": (
            "Seeking an ML Engineer to build and deploy machine learning models in production. "
            "Must have strong skills in Python, TensorFlow, PyTorch, Scikit-learn, and deep learning. "
            "Experience with NLP, computer vision, MLOps, Docker, Kubernetes, and cloud platforms "
            "(AWS/GCP) required. Knowledge of data engineering tools like Spark, Kafka, and Airflow "
            "is a plus. Master's degree in CS or related field preferred."
        ),
        "skills": [
            "python", "tensorflow", "pytorch", "scikit-learn", "deep learning",
            "machine learning", "nlp", "computer vision", "mlops", "docker",
            "kubernetes", "aws", "gcp", "spark", "kafka", "airflow",
            "data science", "neural networks"
        ],
        "experience_required": "3",
        "education_requirement": "master"
    },
    "DevOps Engineer": {
        "description": (
            "Looking for a DevOps Engineer experienced in CI/CD, Docker, Kubernetes, "
            "Terraform, Ansible, AWS, Azure, GCP, Linux, and monitoring tools. "
            "Must have experience with Jenkins, GitHub Actions, GitLab CI, Helm, "
            "Prometheus, Grafana, and infrastructure as code. Security experience preferred."
        ),
        "skills": [
            "ci/cd", "docker", "kubernetes", "terraform", "ansible", "aws", "azure",
            "gcp", "linux", "jenkins", "github actions", "gitlab ci", "helm",
            "prometheus", "grafana", "devops", "git", "nginx", "security"
        ],
        "experience_required": "4",
        "education_requirement": "bachelor"
    },
    "Entry-Level React Developer": {
        "description": (
            "Hiring a React Developer with skills in React, JavaScript, TypeScript, "
            "HTML, CSS, REST API, Git, and Node.js. Knowledge of Redux, testing (Jest, Cypress), "
            "and agile development is a plus."
        ),
        "skills": [
            "react", "javascript", "typescript", "html", "css", "rest api",
            "git", "node.js", "redux", "jest", "cypress", "agile"
        ],
        "experience_required": "1",
        "education_requirement": "bachelor"
    },
}


def main():
    resume_text = load_resume()
    resume_skills = extract_skills(resume_text)

    print("=" * 80)
    print("  SMART HIRING SYSTEM — Test Resume Verification")
    print("=" * 80)
    print(f"\nScoring Weights: {ScoringConfig.WEIGHTS}")
    print(f"Decision Thresholds: {ScoringConfig.THRESHOLDS}")
    print(f"\nResume skills extracted: {len(resume_skills)}")
    print(f"Skills: {', '.join(sorted(resume_skills)[:30])}... (+{max(0, len(resume_skills)-30)} more)")
    print()

    for job_title, job in JOB_DESCRIPTIONS.items():
        job_skills = job["skills"]
        skill_match = calculate_skill_match(job_skills, resume_skills)
        result = analyze_candidate(
            job_description=job["description"],
            job_skills=job_skills,
            resume_text=resume_text,
            resume_skills=resume_skills,
            cci_score=85  # Simulate good career consistency
        )

        matched = set(s.lower() for s in job_skills) & set(s.lower() for s in resume_skills)
        missing = set(s.lower() for s in job_skills) - set(s.lower() for s in resume_skills)

        print("-" * 80)
        print(f"  JOB: {job_title}")
        print("-" * 80)
        print(f"  Skill Match:     {skill_match*100:.1f}%  ({len(matched)}/{len(job_skills)} skills)")
        print(f"  TF-IDF Score:    {result['tfidf_score']*100:.1f}%")
        print(f"  Overall Score:   {result['overall_score']:.1f} / 100")
        print(f"  Decision:        {result['decision']}")
        if missing:
            print(f"  Missing Skills:  {', '.join(sorted(missing))}")
        else:
            print(f"  Missing Skills:  None — PERFECT skill match!")
        print()

    print("=" * 80)
    print("  Test complete. Resume is in: test_resumes/test_max_score_resume.txt")
    print("=" * 80)


if __name__ == '__main__':
    main()
