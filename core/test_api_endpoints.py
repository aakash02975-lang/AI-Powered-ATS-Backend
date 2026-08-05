"""
End-to-end coverage for every route exposed by core/urls.py and ats_backend/urls.py.

These run in-process against the DRF test client, so they need no live server
and no Redis: settings.py sets CELERY_TASK_ALWAYS_EAGER whenever no broker URL
is configured, and core.tasks falls back to its rule-based NLP analyser
whenever OPENAI_API_KEY is empty. Both paths are deterministic.

Run with:  python -m pytest
"""

import io
import json

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

User = get_user_model()

DOCX_MIME = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'

RESUME_TEXT = (
    "Jane Doe\njane@example.com | 555-0142\n\n"
    "PROFESSIONAL SUMMARY\nBackend engineer with 3 years building Django and React systems.\n\n"
    "TECHNICAL SKILLS\nPython, Django, React, PostgreSQL, Docker, AWS, Git, REST API\n\n"
    "EXPERIENCE\nSoftware Engineer, Acme Corp, 2022-2025\n"
    "Cut API latency 40% and scaled the service to 10000 daily users.\n\n"
    "EDUCATION\nB.E. Computer Science, 2022\n"
)

JD_TEXT = (
    "Senior Backend Engineer. Required: Python, Django, PostgreSQL, Kubernetes, "
    "Terraform, GraphQL. Five years of distributed systems experience."
)


# ───────────────────────────── fixtures ──────────────────────────────────

@pytest.fixture(autouse=True)
def isolated_media(settings, tmp_path):
    """Keep uploaded fixtures out of the real backend/media tree."""
    settings.MEDIA_ROOT = str(tmp_path / 'media')
    return settings.MEDIA_ROOT


@pytest.fixture
def client():
    return APIClient()


def _auth(username, password='StrongPassw0rd!', role='CANDIDATE'):
    """Register + log in through the real endpoints, return an authed client."""
    c = APIClient()
    reg = c.post('/api/auth/register/',
                 {'username': username, 'email': f'{username}@example.com',
                  'password': password, 'role': role}, format='json')
    assert reg.status_code == 201, reg.data

    login = c.post('/api/auth/login/',
                   {'username': username, 'password': password}, format='json')
    assert login.status_code == 200, login.data

    c.credentials(HTTP_AUTHORIZATION=f"Bearer {login.data['access']}")
    c.refresh_token = login.data['refresh']
    return c


@pytest.fixture
def candidate(db):
    return _auth('candidate_one')


@pytest.fixture
def recruiter(db):
    return _auth('recruiter_one', role='RECRUITER')


@pytest.fixture
def resume(candidate):
    """Upload a resume and return its processed detail payload."""
    upload = io.BytesIO(RESUME_TEXT.encode())
    upload.name = 'jane_doe_resume.txt'
    res = candidate.post('/api/resumes/', {'file': upload}, format='multipart')
    assert res.status_code == 201, res.data
    return res.data


def _make_pdf(text):
    """Build a real one-page PDF in memory so PDF extraction is exercised."""
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    y = 800
    for line in text.split('. '):
        c.drawString(50, y, line[:95])
        y -= 18
    c.save()
    buf.seek(0)
    buf.name = 'jd.pdf'
    return buf


# ───────────────────────────── auth ──────────────────────────────────────

class TestAuth:
    def test_register_creates_user_and_hides_password(self, client, db):
        res = client.post('/api/auth/register/',
                          {'username': 'newbie', 'email': 'newbie@example.com',
                           'password': 'StrongPassw0rd!', 'role': 'CANDIDATE'},
                          format='json')
        assert res.status_code == 201
        assert res.data['username'] == 'newbie'
        assert 'password' not in res.data
        # Password must be hashed, never stored in the clear.
        assert User.objects.get(username='newbie').password != 'StrongPassw0rd!'

    def test_register_rejects_duplicate_username(self, client, candidate):
        res = client.post('/api/auth/register/',
                          {'username': 'candidate_one', 'email': 'x@example.com',
                           'password': 'StrongPassw0rd!'}, format='json')
        assert res.status_code == 400

    def test_login_rejects_bad_password(self, client, candidate):
        res = client.post('/api/auth/login/',
                          {'username': 'candidate_one', 'password': 'wrong'},
                          format='json')
        assert res.status_code == 401

    def test_refresh_returns_new_access_token(self, client, candidate):
        res = client.post('/api/auth/refresh/',
                          {'refresh': candidate.refresh_token}, format='json')
        assert res.status_code == 200
        assert 'access' in res.data

    def test_me_returns_profile(self, candidate):
        res = candidate.get('/api/auth/me/')
        assert res.status_code == 200
        assert res.data['username'] == 'candidate_one'
        assert res.data['role'] == 'CANDIDATE'

    def test_me_requires_authentication(self, client):
        assert client.get('/api/auth/me/').status_code == 401


# ───────────────────────────── jobs ──────────────────────────────────────

class TestJobs:
    def test_list_is_public(self, client, db):
        assert client.get('/api/jobs/').status_code == 200

    def test_create_requires_auth(self, client, db):
        res = client.post('/api/jobs/', {'title': 'X', 'description': 'Y'}, format='json')
        assert res.status_code == 401

    def test_full_crud_cycle(self, recruiter):
        created = recruiter.post('/api/jobs/',
                                 {'title': 'Backend Engineer',
                                  'description': 'Build Django services.',
                                  'required_skills': ['Python', 'Django']},
                                 format='json')
        assert created.status_code == 201, created.data
        job_id = created.data['id']
        assert created.data['posted_by']['username'] == 'recruiter_one'

        assert recruiter.get(f'/api/jobs/{job_id}/').status_code == 200

        patched = recruiter.patch(f'/api/jobs/{job_id}/',
                                  {'title': 'Senior Backend Engineer'}, format='json')
        assert patched.status_code == 200
        assert patched.data['title'] == 'Senior Backend Engineer'

        assert recruiter.delete(f'/api/jobs/{job_id}/').status_code == 204
        assert recruiter.get(f'/api/jobs/{job_id}/').status_code == 404


# ───────────────────────── resume upload & analysis ──────────────────────

class TestResumeUploadAndAnalysis:
    def test_upload_is_processed_and_scored_synchronously(self, resume):
        assert resume['is_processed'] is True
        assert resume['original_filename'] == 'jane_doe_resume.txt'
        assert 0 < resume['ats_score'] <= 100

        scores = resume['detailed_scores']
        for key in ('overall', 'strength', 'readability',
                    'formatting', 'keyword_match', 'recruiter_friendliness'):
            assert 0 <= scores[key] <= 100, f'{key} out of range: {scores[key]}'

        # The analyser must actually read the file, not emit a constant.
        assert 'Python' in resume['parsed_data']['skills']
        assert 'Django' in resume['parsed_data']['skills']

        assert isinstance(resume['suggestions'], list) and resume['suggestions']
        assert resume['improved_resume']['summary']

    def test_docx_upload_is_parsed(self, candidate):
        from docx import Document
        doc = Document()
        doc.add_paragraph(RESUME_TEXT)
        buf = io.BytesIO()
        doc.save(buf)
        buf.seek(0)
        buf.name = 'resume.docx'

        res = candidate.post('/api/resumes/', {'file': buf}, format='multipart')
        assert res.status_code == 201, res.data
        assert res.data['is_processed'] is True
        assert 'Python' in res.data['parsed_data']['skills']

    def test_pdf_upload_is_parsed(self, candidate):
        res = candidate.post('/api/resumes/',
                             {'file': _make_pdf(RESUME_TEXT)}, format='multipart')
        assert res.status_code == 201, res.data
        assert res.data['is_processed'] is True

    def test_upload_requires_a_file(self, candidate):
        res = candidate.post('/api/resumes/', {}, format='multipart')
        assert res.status_code == 400

    def test_upload_requires_auth(self, client, db):
        assert client.post('/api/resumes/', {}, format='multipart').status_code == 401

    def test_candidates_cannot_see_each_others_resumes(self, resume, db):
        intruder = _auth('candidate_two')
        assert intruder.get('/api/resumes/').data == []
        assert intruder.get(f"/api/resumes/{resume['id']}/").status_code == 404

    def test_recruiter_sees_all_resumes(self, resume, db):
        rec = _auth('recruiter_two', role='RECRUITER')
        assert len(rec.get('/api/resumes/').data) == 1

    def test_normalized_tables_are_populated(self, candidate, resume):
        rid = resume['id']

        sections = candidate.get(f'/api/resumes/{rid}/sections/')
        assert sections.status_code == 200
        assert {s['section_name'] for s in sections.data} >= {'skills', 'education'}

        analyses = candidate.get(f'/api/resumes/{rid}/analyses/')
        assert analyses.status_code == 200 and len(analyses.data) == 1
        a = analyses.data[0]
        assert a['overall_score'] > 0
        assert a['comparisons'][0]['after_score'] == a['overall_score']

        improved = candidate.get(f'/api/resumes/{rid}/improved/')
        assert improved.status_code == 200 and improved.data[0]['improved_text']

    def test_ats_analyses_list_endpoint(self, candidate, resume):
        res = candidate.get('/api/ats-analyses/')
        assert res.status_code == 200
        payload = res.data['results'] if isinstance(res.data, dict) else res.data
        assert len(payload) == 1
        assert 'missing_keywords' in payload[0]
        assert 'recruiter_feedback' in payload[0]


# ───────────────────────── rewrite & manual edits ────────────────────────

class TestRewriteAndEdits:
    def test_custom_rewrite_applies_instruction(self, candidate, resume):
        rid = resume['id']
        before = resume['detailed_scores']['overall']

        res = candidate.post(f'/api/resumes/{rid}/custom_rewrite/',
                             {'prompt': 'Emphasise Kubernetes and cloud infrastructure'},
                             format='json')
        assert res.status_code == 200, res.data
        assert res.data['improved_resume']['summary']
        assert res.data['detailed_scores']['overall'] >= before

    def test_custom_rewrite_rejects_empty_prompt(self, candidate, resume):
        res = candidate.post(f"/api/resumes/{resume['id']}/custom_rewrite/",
                             {'prompt': '   '}, format='json')
        assert res.status_code == 400

    def test_apply_edits_persists_sections_and_clears_accepted_recs(self, candidate, resume):
        rid = resume['id']
        accepted = resume['suggestions'][0]

        res = candidate.patch(
            f'/api/resumes/{rid}/apply_edits/',
            {'improved_sections': {'summary': 'Hand-written summary by the candidate.'},
             'accepted_recommendations': [accepted]},
            format='json')
        assert res.status_code == 200, res.data
        assert res.data['improved_resume']['summary'] == 'Hand-written summary by the candidate.'
        assert accepted not in res.data['suggestions']

        # Survives a round trip to the database.
        fresh = candidate.get(f'/api/resumes/{rid}/')
        assert fresh.data['improved_resume']['summary'] == 'Hand-written summary by the candidate.'


# ───────────────────────── job descriptions & OCR ────────────────────────

class TestJobDescriptions:
    def test_create_from_text(self, candidate):
        res = candidate.post('/api/job-descriptions/',
                             {'source_type': 'TEXT', 'jd_text': JD_TEXT},
                             format='multipart')
        assert res.status_code == 201, res.data
        assert res.data['jd_text'] == JD_TEXT

    def test_create_from_pdf_extracts_text(self, candidate):
        res = candidate.post('/api/job-descriptions/',
                             {'file': _make_pdf(JD_TEXT)}, format='multipart')
        assert res.status_code == 201, res.data
        assert res.data['source_type'] == 'PDF'
        assert res.data['original_filename'] == 'jd.pdf'
        assert 'Kubernetes' in res.data['jd_text']

    def test_create_with_neither_text_nor_file_is_rejected(self, candidate):
        res = candidate.post('/api/job-descriptions/', {'source_type': 'TEXT'},
                             format='multipart')
        assert res.status_code == 400

    def test_list_is_scoped_to_owner(self, candidate, db):
        candidate.post('/api/job-descriptions/',
                       {'source_type': 'TEXT', 'jd_text': JD_TEXT}, format='multipart')
        assert len(candidate.get('/api/job-descriptions/').data) == 1
        assert _auth('candidate_three').get('/api/job-descriptions/').data == []

    def test_requires_auth(self, client, db):
        assert client.get('/api/job-descriptions/').status_code == 401


# ───────────────────────────── job match ─────────────────────────────────

class TestJobMatch:
    def test_match_against_pasted_text(self, candidate, resume):
        res = candidate.post(f"/api/resumes/{resume['id']}/job_match/",
                             {'jd_text': JD_TEXT}, format='multipart')
        assert res.status_code == 200, res.data

        report = res.data['job_match_report']
        assert 0 <= report['match_percentage'] <= 100
        assert isinstance(report['missing_keywords'], list)
        assert isinstance(report['matched_keywords'], list)
        assert report['hr_feedback']

        tailored = report['tailored_resume']
        assert tailored['summary'] and tailored['technical_skills']

    def test_match_against_pdf_upload(self, candidate, resume):
        res = candidate.post(f"/api/resumes/{resume['id']}/job_match/",
                             {'jd_file': _make_pdf(JD_TEXT)}, format='multipart')
        assert res.status_code == 200, res.data
        assert res.data['job_match_report']['tailored_resume']

    def test_requires_text_or_file(self, candidate, resume):
        res = candidate.post(f"/api/resumes/{resume['id']}/job_match/", {},
                             format='multipart')
        assert res.status_code == 400

    def test_rejects_unsupported_file_type(self, candidate, resume):
        bogus = io.BytesIO(b'not a job description')
        bogus.name = 'jd.exe'
        res = candidate.post(f"/api/resumes/{resume['id']}/job_match/",
                             {'jd_file': bogus}, format='multipart')
        assert res.status_code == 400
        assert 'Unsupported file format' in res.data['error']


# ───────────────────────────── downloads ─────────────────────────────────

class TestDownloads:
    def test_improved_docx(self, candidate, resume):
        res = candidate.get(f"/api/resumes/{resume['id']}/download_docx/")
        assert res.status_code == 200
        assert res['Content-Type'] == DOCX_MIME
        assert 'improved_jane_doe_resume.docx' in res['Content-Disposition']
        body = b''.join(res.streaming_content) if res.streaming else res.content
        assert body[:2] == b'PK'  # a .docx is a zip container
        assert len(body) > 5000

    def test_improved_pdf(self, candidate, resume):
        res = candidate.get(f"/api/resumes/{resume['id']}/download_pdf/")
        assert res.status_code == 200
        assert res['Content-Type'] == 'application/pdf'
        assert res.content[:5] == b'%PDF-'
        assert len(res.content) > 1000

    def test_tailored_downloads_require_a_match_first(self, candidate, resume):
        rid = resume['id']
        assert candidate.get(f'/api/resumes/{rid}/download_tailored_docx/').status_code == 400
        assert candidate.get(f'/api/resumes/{rid}/download_tailored_pdf/').status_code == 400

    def test_tailored_docx_and_pdf_after_match(self, candidate, resume):
        rid = resume['id']
        candidate.post(f'/api/resumes/{rid}/job_match/',
                       {'jd_text': JD_TEXT}, format='multipart')

        docx = candidate.get(f'/api/resumes/{rid}/download_tailored_docx/')
        assert docx.status_code == 200
        assert docx['Content-Type'] == DOCX_MIME
        assert docx.content[:2] == b'PK'

        pdf = candidate.get(f'/api/resumes/{rid}/download_tailored_pdf/')
        assert pdf.status_code == 200
        assert pdf.content[:5] == b'%PDF-'

    def test_download_of_someone_elses_resume_is_404(self, resume, db):
        intruder = _auth('candidate_four')
        assert intruder.get(f"/api/resumes/{resume['id']}/download_pdf/").status_code == 404


# ─────────────────────── analytics, stats, builder ───────────────────────

class TestAnalyticsAndStats:
    def test_analytics_forbidden_for_candidates(self, candidate):
        assert candidate.get('/api/analytics/').status_code == 403

    def test_analytics_for_recruiter(self, recruiter, db):
        res = recruiter.get('/api/analytics/')
        assert res.status_code == 200
        for key in ('total_jobs', 'total_resumes', 'processed_resumes',
                    'total_analyses', 'total_job_descriptions'):
            assert key in res.data

    def test_dashboard_stats_reflect_uploads(self, candidate, resume):
        res = candidate.get('/api/dashboard/stats/')
        assert res.status_code == 200
        assert res.data['total_resumes'] == 1
        assert res.data['processed_resumes'] == 1
        assert res.data['total_analyses'] == 1
        assert res.data['average_ats_score'] > 0

    def test_dashboard_stats_are_per_user(self, resume, db):
        other = _auth('candidate_five')
        assert other.get('/api/dashboard/stats/').data['total_resumes'] == 0

    def test_resume_builder_validates_required_fields(self, candidate):
        res = candidate.post('/api/resume-builder/',
                             {'full_name': '', 'target_role': ''}, format='json')
        # 503 when no OPENAI_API_KEY is configured (checked first), else 400.
        expected = 503 if not settings.OPENAI_API_KEY else 400
        assert res.status_code == expected

    @pytest.mark.skipif(not settings.OPENAI_API_KEY,
                        reason='needs a live OPENAI_API_KEY')
    def test_resume_builder_generates(self, candidate):
        res = candidate.post('/api/resume-builder/',
                             {'full_name': 'Jane Doe', 'target_role': 'Backend Engineer',
                              'skills': 'Python, Django'}, format='json')
        assert res.status_code == 200
        assert len(res.data['resume']) > 200


# ─────────────────────────── schema / docs ───────────────────────────────

class TestSchema:
    def test_openapi_schema_lists_every_route(self, client, db):
        res = client.get('/api/schema/')
        assert res.status_code == 200
        paths = json.loads(res.content)['paths'] if res['Content-Type'].startswith('application/json') \
            else __import__('yaml').safe_load(res.content)['paths']
        for route in ('/api/auth/register/', '/api/auth/login/', '/api/auth/me/',
                      '/api/jobs/', '/api/resumes/', '/api/job-descriptions/',
                      '/api/ats-analyses/', '/api/analytics/',
                      '/api/resume-builder/', '/api/dashboard/stats/'):
            assert route in paths, f'{route} missing from OpenAPI schema'

    def test_swagger_ui_renders(self, client, db):
        assert client.get('/api/docs/').status_code == 200
