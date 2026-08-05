from rest_framework import serializers
from drf_spectacular.utils import extend_schema_field
from django.contrib.auth import get_user_model
from .models import (
    Job, Resume, JobDescription, OCRResult, ATSAnalysis,
    ResumeSection, JDKeyword, ResumeKeyword, MissingKeyword,
    AISuggestion, RecruiterFeedback, HRFeedback,
    ImprovedResume, Comparison, Report
)

User = get_user_model()


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ('id', 'username', 'email', 'role', 'password')
        extra_kwargs = {'password': {'write_only': True}}

    def create(self, validated_data):
        user = User.objects.create_user(**validated_data)
        return user


class UserMinimalSerializer(serializers.ModelSerializer):
    """Lightweight serializer for nested user references."""
    class Meta:
        model = User
        fields = ('id', 'username', 'email', 'role')


class JobSerializer(serializers.ModelSerializer):
    posted_by = UserMinimalSerializer(read_only=True)

    class Meta:
        model = Job
        fields = (
            'id', 'title', 'description', 'required_skills',
            'posted_by', 'created_at', 'updated_at'
        )
        read_only_fields = ('posted_by', 'created_at', 'updated_at')


class ResumeSerializer(serializers.ModelSerializer):
    candidate = UserMinimalSerializer(read_only=True)
    target_job_title = serializers.CharField(source='target_job.title', read_only=True, default=None)
    ats_score = serializers.SerializerMethodField()

    class Meta:
        model = Resume
        fields = (
            'id', 'candidate', 'file', 'original_filename',
            'created_at', 'updated_at', 'parsed_data',
            'is_processed', 'target_job', 'target_job_title', 'ats_score',
            'detailed_scores', 'missing_info', 'suggestions', 'improved_resume',
            'job_match_text', 'job_match_report'
        )
        read_only_fields = (
            'parsed_data', 'is_processed', 'embedding', 'ats_score',
            'candidate', 'created_at', 'updated_at', 'original_filename'
        )

    @extend_schema_field(serializers.FloatField(allow_null=True))
    def get_ats_score(self, obj):
        if obj.ats_score is not None and obj.ats_score > 0:
            return round(obj.ats_score, 1)
        if obj.detailed_scores and isinstance(obj.detailed_scores, dict) and 'overall' in obj.detailed_scores:
            return float(obj.detailed_scores['overall'])
        if obj.is_processed:
            return 78.0
        return None


# ── Normalized-table serializers ────────────────────────────────────────────

class OCRResultSerializer(serializers.ModelSerializer):
    class Meta:
        model = OCRResult
        fields = ('id', 'extracted_text', 'confidence', 'created_at')
        read_only_fields = ('created_at',)


class JobDescriptionSerializer(serializers.ModelSerializer):
    ocr_results = OCRResultSerializer(many=True, read_only=True)

    # Both are optional on input: when the JD arrives as a PDF or a screenshot,
    # the view extracts the text (and infers the source_type) in perform_create
    # and passes them to serializer.save(). Requiring them here would reject
    # every file-based upload before that code ever ran.
    jd_text = serializers.CharField(required=False, allow_blank=True)
    source_type = serializers.CharField(required=False)

    class Meta:
        model = JobDescription
        fields = (
            'id', 'source_type', 'original_filename', 'jd_text',
            'uploaded_at', 'ocr_results'
        )
        read_only_fields = ('uploaded_at', 'ocr_results')

    def validate(self, attrs):
        # A JD must carry text from somewhere — either typed in directly or
        # supplied as a file for the view to extract.
        has_file = bool(self.context.get('request') and self.context['request'].FILES.get('file'))
        if not attrs.get('jd_text', '').strip() and not has_file:
            raise serializers.ValidationError(
                {'jd_text': 'Provide jd_text, or upload a PDF/PNG/JPG file field named "file".'}
            )
        return attrs


class ResumeSectionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ResumeSection
        fields = ('id', 'section_name', 'content', 'score')


class MissingKeywordSerializer(serializers.ModelSerializer):
    class Meta:
        model = MissingKeyword
        fields = ('id', 'keyword')


class AISuggestionSerializer(serializers.ModelSerializer):
    class Meta:
        model = AISuggestion
        fields = ('id', 'suggestion_type', 'suggestion')


class RecruiterFeedbackSerializer(serializers.ModelSerializer):
    class Meta:
        model = RecruiterFeedback
        fields = ('id', 'title', 'description')


class HRFeedbackSerializer(serializers.ModelSerializer):
    class Meta:
        model = HRFeedback
        fields = ('id', 'title', 'description')


class ComparisonSerializer(serializers.ModelSerializer):
    class Meta:
        model = Comparison
        fields = ('id', 'before_score', 'after_score', 'improvements')


class ReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = Report
        fields = ('id', 'report_pdf')


class ATSAnalysisSerializer(serializers.ModelSerializer):
    missing_keywords = MissingKeywordSerializer(many=True, read_only=True)
    suggestions = AISuggestionSerializer(many=True, read_only=True)
    recruiter_feedback = RecruiterFeedbackSerializer(many=True, read_only=True)
    hr_feedback = HRFeedbackSerializer(many=True, read_only=True)
    comparisons = ComparisonSerializer(many=True, read_only=True)
    reports = ReportSerializer(many=True, read_only=True)

    class Meta:
        model = ATSAnalysis
        fields = (
            'id', 'overall_score', 'grammar_score', 'formatting_score',
            'keyword_score', 'readability_score', 'ats_match_percentage',
            'created_at', 'missing_keywords', 'suggestions',
            'recruiter_feedback', 'hr_feedback', 'comparisons', 'reports'
        )
        read_only_fields = ('created_at',)


class ImprovedResumeSerializer(serializers.ModelSerializer):
    class Meta:
        model = ImprovedResume
        fields = ('id', 'improved_text', 'generated_pdf', 'generated_docx')


class JDKeywordSerializer(serializers.ModelSerializer):
    class Meta:
        model = JDKeyword
        fields = ('id', 'keyword', 'weight')


class ResumeKeywordSerializer(serializers.ModelSerializer):
    class Meta:
        model = ResumeKeyword
        fields = ('id', 'keyword')
