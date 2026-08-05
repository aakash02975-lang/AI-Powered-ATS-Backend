from django.db import models
from django.contrib.auth.models import AbstractUser

# Embeddings are stored as JSON on every backend (SQLite and PostgreSQL alike).
#
# A pgvector VectorField was considered, but is deliberately not used:
#   * Nothing in this project issues vector-distance queries — similarity is
#     computed in numpy by core.tasks.calculate_ats_score, which reads the
#     embedding as a plain Python list either way.
#   * Migrations 0001-0004 declare these columns as JSONField and no migration
#     runs `CREATE EXTENSION vector`, so swapping the field type based on the
#     DATABASE_URL made the model diverge from the migration state and broke
#     writes as soon as the app was pointed at PostgreSQL.
# Keeping one field type keeps SQLite and PostgreSQL behaviour identical.
EMBEDDING_HELP = '1536-dim embedding stored as a JSON array of floats'


class UserRole(models.TextChoices):
    ADMIN = 'ADMIN', 'Admin'
    RECRUITER = 'RECRUITER', 'Recruiter'
    CANDIDATE = 'CANDIDATE', 'Candidate'


class User(AbstractUser):
    role = models.CharField(
        max_length=20,
        choices=UserRole.choices,
        default=UserRole.CANDIDATE,
    )

    def __str__(self):
        return self.username


class Job(models.Model):
    title = models.CharField(max_length=255)
    description = models.TextField()
    required_skills = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    posted_by = models.ForeignKey(User, on_delete=models.CASCADE, related_name='jobs_posted')

    embedding = models.JSONField(null=True, blank=True, help_text=EMBEDDING_HELP)

    def __str__(self):
        return self.title


class Resume(models.Model):
    candidate = models.ForeignKey(User, on_delete=models.CASCADE, related_name='resumes')
    file = models.FileField(upload_to='resumes/%Y/%m/%d/')
    original_filename = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Parsed data from AI
    parsed_data = models.JSONField(null=True, blank=True, help_text='Structured data extracted by AI')
    is_processed = models.BooleanField(default=False)

    embedding = models.JSONField(null=True, blank=True, help_text=EMBEDDING_HELP)

    # Optional relation to a specific job
    target_job = models.ForeignKey(
        Job, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='applications'
    )

    # ATS Score and Detailed Analysis
    ats_score = models.FloatField(null=True, blank=True)
    detailed_scores = models.JSONField(null=True, blank=True, help_text='JSON containing Readability, Formatting, Strength, etc.')
    missing_info = models.JSONField(null=True, blank=True, help_text='JSON containing missing sections and weaknesses')
    suggestions = models.JSONField(null=True, blank=True, help_text='JSON containing actionable improvement suggestions')
    improved_resume = models.JSONField(null=True, blank=True, help_text='JSON containing the fully rewritten resume')
    
    # JD Matching
    job_match_text = models.TextField(null=True, blank=True, help_text='Text of the specific Job Description for tailoring')
    job_match_report = models.JSONField(null=True, blank=True, help_text='JSON containing JD match score, missing keywords, etc.')

    def __str__(self):
        return f'{self.candidate.username} - {self.original_filename}'


class JobDescription(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='job_descriptions')
    source_type = models.CharField(max_length=50) # 'TEXT', 'PDF', 'IMAGE'
    original_filename = models.CharField(max_length=255, blank=True, null=True)
    jd_text = models.TextField()
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"JD {self.id} for {self.user.username}"


class OCRResult(models.Model):
    job_description = models.ForeignKey(JobDescription, on_delete=models.CASCADE, related_name='ocr_results')
    extracted_text = models.TextField()
    confidence = models.DecimalField(max_digits=5, decimal_places=2, default=100.00)
    created_at = models.DateTimeField(auto_now_add=True)


class ATSAnalysis(models.Model):
    resume = models.ForeignKey(Resume, on_delete=models.CASCADE, related_name='ats_analyses')
    job_description = models.ForeignKey(JobDescription, on_delete=models.SET_NULL, null=True, blank=True)
    overall_score = models.IntegerField()
    grammar_score = models.IntegerField(default=100)
    formatting_score = models.IntegerField()
    keyword_score = models.IntegerField()
    readability_score = models.IntegerField()
    ats_match_percentage = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)


class ResumeSection(models.Model):
    resume = models.ForeignKey(Resume, on_delete=models.CASCADE, related_name='sections')
    section_name = models.CharField(max_length=100)
    content = models.TextField()
    score = models.IntegerField(default=100)


class Keyword(models.Model):
    keyword = models.CharField(max_length=255, unique=True)


class JDKeyword(models.Model):
    jd = models.ForeignKey(JobDescription, on_delete=models.CASCADE, related_name='keywords')
    keyword = models.CharField(max_length=255)
    weight = models.DecimalField(max_digits=5, decimal_places=2, default=1.00)


class ResumeKeyword(models.Model):
    resume = models.ForeignKey(Resume, on_delete=models.CASCADE, related_name='keywords')
    keyword = models.CharField(max_length=255)


class MissingKeyword(models.Model):
    analysis = models.ForeignKey(ATSAnalysis, on_delete=models.CASCADE, related_name='missing_keywords')
    keyword = models.CharField(max_length=255)


class AISuggestion(models.Model):
    analysis = models.ForeignKey(ATSAnalysis, on_delete=models.CASCADE, related_name='suggestions')
    suggestion_type = models.CharField(max_length=100)
    suggestion = models.TextField()


class RecruiterFeedback(models.Model):
    analysis = models.ForeignKey(ATSAnalysis, on_delete=models.CASCADE, related_name='recruiter_feedback')
    title = models.CharField(max_length=255)
    description = models.TextField()


class HRFeedback(models.Model):
    analysis = models.ForeignKey(ATSAnalysis, on_delete=models.CASCADE, related_name='hr_feedback')
    title = models.CharField(max_length=255)
    description = models.TextField()


class ImprovedResume(models.Model):
    resume = models.ForeignKey(Resume, on_delete=models.CASCADE, related_name='improved_resumes')
    improved_text = models.TextField()
    generated_pdf = models.CharField(max_length=255, blank=True, null=True)
    generated_docx = models.CharField(max_length=255, blank=True, null=True)


class Comparison(models.Model):
    analysis = models.ForeignKey(ATSAnalysis, on_delete=models.CASCADE, related_name='comparisons')
    before_score = models.IntegerField()
    after_score = models.IntegerField()
    improvements = models.TextField()


class Report(models.Model):
    analysis = models.ForeignKey(ATSAnalysis, on_delete=models.CASCADE, related_name='reports')
    report_pdf = models.CharField(max_length=255, blank=True, null=True)

