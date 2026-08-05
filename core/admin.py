from django.contrib import admin
from .models import (
    User, Job, Resume, JobDescription, OCRResult,
    ATSAnalysis, ResumeSection, Keyword, JDKeyword, ResumeKeyword,
    MissingKeyword, AISuggestion, RecruiterFeedback, HRFeedback,
    ImprovedResume, Comparison, Report
)


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ('username', 'email', 'role', 'is_active', 'date_joined')
    list_filter = ('role', 'is_active', 'is_staff')
    search_fields = ('username', 'email')
    ordering = ('-date_joined',)


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ('title', 'posted_by', 'created_at', 'has_embedding')
    list_filter = ('created_at',)
    search_fields = ('title', 'description')
    raw_id_fields = ('posted_by',)
    ordering = ('-created_at',)

    @admin.display(boolean=True, description='Has Embedding')
    def has_embedding(self, obj):
        return obj.embedding is not None


@admin.register(Resume)
class ResumeAdmin(admin.ModelAdmin):
    list_display = ('original_filename', 'candidate', 'is_processed', 'ats_score', 'created_at')
    list_filter = ('is_processed', 'created_at')
    search_fields = ('original_filename', 'candidate__username')
    raw_id_fields = ('candidate', 'target_job')
    ordering = ('-created_at',)
    readonly_fields = ('ats_score', 'is_processed', 'parsed_data', 'detailed_scores',
                       'missing_info', 'suggestions', 'improved_resume',
                       'job_match_text', 'job_match_report', 'created_at', 'updated_at')


@admin.register(JobDescription)
class JobDescriptionAdmin(admin.ModelAdmin):
    list_display = ('id', 'user', 'source_type', 'original_filename', 'uploaded_at')
    list_filter = ('source_type', 'uploaded_at')
    search_fields = ('user__username', 'jd_text', 'original_filename')
    ordering = ('-uploaded_at',)


@admin.register(OCRResult)
class OCRResultAdmin(admin.ModelAdmin):
    list_display = ('id', 'job_description', 'confidence', 'created_at')
    ordering = ('-created_at',)


@admin.register(ATSAnalysis)
class ATSAnalysisAdmin(admin.ModelAdmin):
    list_display = ('id', 'resume', 'overall_score', 'keyword_score', 'readability_score', 'ats_match_percentage', 'created_at')
    list_filter = ('created_at',)
    search_fields = ('resume__original_filename', 'resume__candidate__username')
    ordering = ('-created_at',)


@admin.register(ResumeSection)
class ResumeSectionAdmin(admin.ModelAdmin):
    list_display = ('id', 'resume', 'section_name', 'score')
    search_fields = ('resume__original_filename', 'section_name')


@admin.register(Keyword)
class KeywordAdmin(admin.ModelAdmin):
    list_display = ('keyword',)
    search_fields = ('keyword',)


@admin.register(JDKeyword)
class JDKeywordAdmin(admin.ModelAdmin):
    list_display = ('id', 'jd', 'keyword', 'weight')
    search_fields = ('keyword',)


@admin.register(ResumeKeyword)
class ResumeKeywordAdmin(admin.ModelAdmin):
    list_display = ('id', 'resume', 'keyword')
    search_fields = ('keyword',)


@admin.register(MissingKeyword)
class MissingKeywordAdmin(admin.ModelAdmin):
    list_display = ('id', 'analysis', 'keyword')
    search_fields = ('keyword',)


@admin.register(AISuggestion)
class AISuggestionAdmin(admin.ModelAdmin):
    list_display = ('id', 'analysis', 'suggestion_type')
    list_filter = ('suggestion_type',)


@admin.register(RecruiterFeedback)
class RecruiterFeedbackAdmin(admin.ModelAdmin):
    list_display = ('id', 'analysis', 'title')


@admin.register(HRFeedback)
class HRFeedbackAdmin(admin.ModelAdmin):
    list_display = ('id', 'analysis', 'title')


@admin.register(ImprovedResume)
class ImprovedResumeAdmin(admin.ModelAdmin):
    list_display = ('id', 'resume', 'generated_pdf', 'generated_docx')


@admin.register(Comparison)
class ComparisonAdmin(admin.ModelAdmin):
    list_display = ('id', 'analysis', 'before_score', 'after_score')


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    list_display = ('id', 'analysis', 'report_pdf')
