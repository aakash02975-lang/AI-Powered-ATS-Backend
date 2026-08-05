from rest_framework import viewsets, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.decorators import action
from django.contrib.auth import get_user_model
from django.db.models import Count, Q
from django.http import HttpResponse
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers as drf_serializers
import logging
import os

logger = logging.getLogger(__name__)

from .models import (
    Job, Resume, JobDescription, OCRResult, ATSAnalysis,
    ResumeSection, JDKeyword, ResumeKeyword, MissingKeyword,
    AISuggestion, RecruiterFeedback, HRFeedback,
    ImprovedResume, Comparison, Report
)
from .serializers import (
    UserSerializer, JobSerializer, ResumeSerializer,
    JobDescriptionSerializer, ATSAnalysisSerializer,
    ImprovedResumeSerializer, ResumeSectionSerializer,
)

User = get_user_model()


# ── Auth ──────────────────────────────────────────────────────────────────

@extend_schema(
    request=UserSerializer,
    responses={201: UserSerializer},
    summary='Register a new user account',
)
class RegisterView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        serializer = UserSerializer(data=request.data)
        if serializer.is_valid():
            user = serializer.save()
            return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(
    responses={200: UserSerializer},
    summary='Return the authenticated user profile',
)
class UserProfileView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)


# ── Jobs ──────────────────────────────────────────────────────────────────

from .tasks import process_job_description, process_resume


class JobViewSet(viewsets.ModelViewSet):
    serializer_class = JobSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    def get_queryset(self):
        return Job.objects.select_related('posted_by').order_by('-created_at')

    def perform_create(self, serializer):
        job = serializer.save(posted_by=self.request.user)
        process_job_description.delay(job.id)


# ── Resumes ───────────────────────────────────────────────────────────────

class ResumeViewSet(viewsets.ModelViewSet):
    serializer_class = ResumeSerializer
    permission_classes = [permissions.IsAuthenticated]
    # Declared only so drf-spectacular can introspect the pk type when it walks
    # the router without a real request. get_queryset() below is what actually
    # serves traffic, and it always scopes rows to the requesting user.
    queryset = Resume.objects.none()

    def get_queryset(self):
        user = self.request.user
        qs = Resume.objects.select_related('candidate', 'target_job').order_by('-created_at')
        if user.role in ['ADMIN', 'RECRUITER']:
            return qs
        return qs.filter(candidate=user)

    def perform_create(self, serializer):
        file_obj = self.request.FILES.get('file')
        original_name = file_obj.name if file_obj else 'unknown'
        resume = serializer.save(candidate=self.request.user, original_filename=original_name)

        # Analyse inline so the client gets scores back on the very first GET.
        # If that fails we hand the job to the broker instead, and if there is
        # no broker either we still return 201 — the upload itself succeeded and
        # the resume simply stays is_processed=False for a later retry.
        try:
            process_resume(resume.id)
        except Exception as inline_err:
            logger.warning("Inline processing failed for resume %s: %s", resume.id, inline_err)
            try:
                process_resume.delay(resume.id)
            except Exception as queue_err:
                logger.error("Could not queue resume %s for processing: %s", resume.id, queue_err)

        # process_resume() loads and saves its own copy of the row, so the
        # instance the serializer is about to render is stale. Without this the
        # 201 body reports is_processed=false with null scores even though the
        # analysis already finished, and the dashboard shows an unscored card
        # until the user reloads the page.
        resume.refresh_from_db()

    # ── Job Match (text / PDF / image) ────────────────────────────────────
    @action(detail=True, methods=['post'])
    def job_match(self, request, pk=None):
        resume = self.get_object()
        jd_text = request.data.get('jd_text', '').strip()
        jd_file = request.FILES.get('jd_file')

        if not jd_text and not jd_file:
            return Response({"error": "Provide either jd_text or jd_file (PDF/Image)."}, status=status.HTTP_400_BAD_REQUEST)

        jd_image_path = None
        jd_pdf_path = None

        if jd_file:
            from django.core.files.storage import default_storage
            file_name = default_storage.save(f"tmp/jd_{resume.id}_{jd_file.name}", jd_file)
            file_path = default_storage.path(file_name)
            ext = os.path.splitext(file_name)[1].lower()
            if ext == '.pdf':
                jd_pdf_path = file_path
            elif ext in ['.png', '.jpg', '.jpeg']:
                jd_image_path = file_path
            else:
                return Response({"error": "Unsupported file format. Use PDF, PNG, JPG."}, status=status.HTTP_400_BAD_REQUEST)

        from .tasks import match_job_to_resume_task
        try:
            match_job_to_resume_task(
                resume_id=resume.id,
                jd_text=jd_text,
                jd_image_path=jd_image_path,
                jd_pdf_path=jd_pdf_path
            )
        except Exception as match_err:
            logger.exception("Job match failed for resume %s: %s", resume.id, match_err)
            return Response(
                {"error": "Job match could not be completed. Please try again."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        resume.refresh_from_db()
        if not resume.job_match_report:
            # The task returns early when no text could be pulled out of the
            # supplied JD (empty PDF, unreadable screenshot, OCR unavailable).
            return Response(
                {"error": "No readable text could be extracted from the job description."},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        return Response({"message": "Job match completed.", "job_match_report": resume.job_match_report})

    # ── Custom AI Rewrite with User Prompt ────────────────────────────────
    @action(detail=True, methods=['post'])
    def custom_rewrite(self, request, pk=None):
        resume = self.get_object()
        user_prompt = request.data.get('prompt', '').strip()

        if not user_prompt:
            return Response({"error": "Prompt is required."}, status=status.HTTP_400_BAD_REQUEST)

        from .tasks import apply_custom_resume_rewrite
        apply_custom_resume_rewrite(resume.id, user_prompt)
        resume.refresh_from_db()
        return Response({
            "message": "Resume updated successfully according to your request!",
            "improved_resume": resume.improved_resume,
            "ats_score": resume.ats_score,
            "detailed_scores": resume.detailed_scores,
            "missing_info": resume.missing_info,
            "suggestions": resume.suggestions
        })

    # ── Apply Manual Section Edits + Accepted AI Recommendations ─────────
    @action(detail=True, methods=['patch'])
    def apply_edits(self, request, pk=None):
        resume = self.get_object()
        improved_sections = request.data.get('improved_sections', {})
        accepted_recs = request.data.get('accepted_recommendations', [])

        # Merge manually edited sections into improved_resume JSON
        current = resume.improved_resume or {}
        if improved_sections:
            for field in ['summary', 'objective', 'technical_skills', 'soft_skills', 'experience', 'education']:
                if field in improved_sections:
                    current[field] = improved_sections[field]
        resume.improved_resume = current

        # Remove accepted recommendations from suggestions (they have been actioned)
        if accepted_recs:
            remaining = [s for s in (resume.suggestions or []) if s not in accepted_recs]
            remaining_missing = [m for m in (resume.missing_info or []) if m not in accepted_recs]
            resume.suggestions = remaining
            resume.missing_info = remaining_missing

        resume.save(update_fields=['improved_resume', 'suggestions', 'missing_info'])
        return Response({
            "message": "Resume edits saved successfully!",
            "improved_resume": resume.improved_resume,
            "suggestions": resume.suggestions,
            "missing_info": resume.missing_info,
        })

    # ── Download Improved DOCX ────────────────────────────────────────────
    @action(detail=True, methods=['get'])
    def download_docx(self, request, pk=None):
        resume = self.get_object()
        if not resume.is_processed or not resume.improved_resume:
            return Response({"error": "Resume is not processed or optimized yet."}, status=status.HTTP_400_BAD_REQUEST)
        from .exporter import generate_improved_docx
        docx_data = generate_improved_docx(resume)
        response = HttpResponse(docx_data, content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
        clean_name = resume.original_filename.rsplit('.', 1)[0]
        response['Content-Disposition'] = f'attachment; filename="improved_{clean_name}.docx"'
        return response

    # ── Download Improved PDF ─────────────────────────────────────────────
    @action(detail=True, methods=['get'])
    def download_pdf(self, request, pk=None):
        resume = self.get_object()
        if not resume.is_processed or not resume.improved_resume:
            return Response({"error": "Resume is not processed or optimized yet."}, status=status.HTTP_400_BAD_REQUEST)
        from .exporter import generate_improved_pdf
        pdf_data = generate_improved_pdf(resume)
        response = HttpResponse(pdf_data, content_type='application/pdf')
        clean_name = resume.original_filename.rsplit('.', 1)[0]
        response['Content-Disposition'] = f'attachment; filename="improved_{clean_name}.pdf"'
        return response

    # ── Download Tailored DOCX (JD-specific) ──────────────────────────────
    @action(detail=True, methods=['get'])
    def download_tailored_docx(self, request, pk=None):
        resume = self.get_object()
        if not resume.job_match_report or 'tailored_resume' not in resume.job_match_report:
            return Response({"error": "No tailored resume report available."}, status=status.HTTP_400_BAD_REQUEST)
        from .exporter import generate_improved_docx
        docx_data = generate_improved_docx(resume, tailored=True)
        response = HttpResponse(docx_data, content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document')
        clean_name = resume.original_filename.rsplit('.', 1)[0]
        response['Content-Disposition'] = f'attachment; filename="tailored_{clean_name}.docx"'
        return response

    # ── Download Tailored PDF (JD-specific) ───────────────────────────────
    @action(detail=True, methods=['get'])
    def download_tailored_pdf(self, request, pk=None):
        resume = self.get_object()
        if not resume.job_match_report or 'tailored_resume' not in resume.job_match_report:
            return Response({"error": "No tailored resume report available."}, status=status.HTTP_400_BAD_REQUEST)
        from .exporter import generate_improved_pdf
        pdf_data = generate_improved_pdf(resume, tailored=True)
        response = HttpResponse(pdf_data, content_type='application/pdf')
        clean_name = resume.original_filename.rsplit('.', 1)[0]
        response['Content-Disposition'] = f'attachment; filename="tailored_{clean_name}.pdf"'
        return response

    # ── Resume Sections ───────────────────────────────────────────────────
    @action(detail=True, methods=['get'])
    def sections(self, request, pk=None):
        resume = self.get_object()
        qs = ResumeSection.objects.filter(resume=resume)
        return Response(ResumeSectionSerializer(qs, many=True).data)

    # ── ATS Analyses (normalized table) ──────────────────────────────────
    @action(detail=True, methods=['get'])
    def analyses(self, request, pk=None):
        resume = self.get_object()
        qs = ATSAnalysis.objects.filter(resume=resume).order_by('-created_at')
        return Response(ATSAnalysisSerializer(qs, many=True).data)

    # ── Improved Resumes (normalized table) ───────────────────────────────
    @action(detail=True, methods=['get'])
    def improved(self, request, pk=None):
        resume = self.get_object()
        qs = ImprovedResume.objects.filter(resume=resume).order_by('-id')
        return Response(ImprovedResumeSerializer(qs, many=True).data)


# ── Job Descriptions ──────────────────────────────────────────────────────

class JobDescriptionViewSet(viewsets.ModelViewSet):
    serializer_class = JobDescriptionSerializer
    permission_classes = [permissions.IsAuthenticated]
    queryset = JobDescription.objects.none()  # schema introspection only

    def get_queryset(self):
        return JobDescription.objects.filter(user=self.request.user).order_by('-uploaded_at')

    def perform_create(self, serializer):
        jd_file = self.request.FILES.get('file')
        source_type = self.request.data.get('source_type', 'TEXT')
        jd_text = self.request.data.get('jd_text', '')
        original_filename = jd_file.name if jd_file else None

        # Handle file extraction inline (PDF / Image via OCR)
        extracted_text = jd_text
        confidence = 100.0

        if jd_file:
            ext = os.path.splitext(jd_file.name)[1].lower()
            if ext == '.pdf':
                from pypdf import PdfReader
                import io
                reader = PdfReader(io.BytesIO(jd_file.read()))
                extracted_text = "\n".join(p.extract_text() or '' for p in reader.pages)
                source_type = 'PDF'
            elif ext in ['.png', '.jpg', '.jpeg']:
                source_type = 'IMAGE'
                # Saved for Vision OCR
                from django.core.files.storage import default_storage
                fname = default_storage.save(f"tmp/jd_{jd_file.name}", jd_file)
                fpath = default_storage.path(fname)
                # Try Vision OCR
                from django.conf import settings
                from openai import OpenAI
                import base64, json as _json
                api_key = getattr(settings, 'OPENAI_API_KEY', None)
                if api_key:
                    try:
                        with open(fpath, 'rb') as img:
                            b64 = base64.b64encode(img.read()).decode('utf-8')
                        client = OpenAI(api_key=api_key)
                        res = client.chat.completions.create(
                            model="gpt-4o",
                            messages=[{"role": "user", "content": [
                                {"type": "text", "text": "Extract all text from this job description screenshot accurately."},
                                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}
                            ]}]
                        )
                        extracted_text = res.choices[0].message.content
                        confidence = 98.0
                    except Exception as e:
                        extracted_text = ''
                        confidence = 0.0

        jd = serializer.save(user=self.request.user, source_type=source_type,
                             jd_text=extracted_text, original_filename=original_filename)
        # Store OCR result if image
        if source_type == 'IMAGE':
            OCRResult.objects.create(
                job_description=jd,
                extracted_text=extracted_text,
                confidence=confidence
            )


# ── ATS Analyses ──────────────────────────────────────────────────────────

class ATSAnalysisViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ATSAnalysisSerializer
    permission_classes = [permissions.IsAuthenticated]
    queryset = ATSAnalysis.objects.none()  # schema introspection only

    def get_queryset(self):
        user = self.request.user
        return ATSAnalysis.objects.filter(resume__candidate=user).order_by('-created_at')


# ── Analytics ─────────────────────────────────────────────────────────────

@extend_schema(
    responses={200: inline_serializer('AnalyticsResponse', {
        'total_jobs': drf_serializers.IntegerField(),
        'total_resumes': drf_serializers.IntegerField(),
        'processed_resumes': drf_serializers.IntegerField(),
        'total_analyses': drf_serializers.IntegerField(),
        'total_job_descriptions': drf_serializers.IntegerField(),
    })},
    summary='Platform-wide analytics (ADMIN / RECRUITER only)',
)
class AnalyticsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        if request.user.role not in ['ADMIN', 'RECRUITER']:
            return Response({"error": "Unauthorized"}, status=status.HTTP_403_FORBIDDEN)

        resume_agg = Resume.objects.aggregate(
            total=Count('id'),
            processed=Count('id', filter=Q(is_processed=True))
        )
        return Response({
            "total_jobs": Job.objects.count(),
            "total_resumes": resume_agg['total'],
            "processed_resumes": resume_agg['processed'],
            "total_analyses": ATSAnalysis.objects.count(),
            "total_job_descriptions": JobDescription.objects.count(),
        })


# ── Resume Builder ────────────────────────────────────────────────────────

@extend_schema(
    request=inline_serializer('ResumeBuilderRequest', {
        'full_name': drf_serializers.CharField(),
        'target_role': drf_serializers.CharField(),
        'email': drf_serializers.CharField(required=False),
        'phone': drf_serializers.CharField(required=False),
        'linkedin': drf_serializers.CharField(required=False),
        'target_company': drf_serializers.CharField(required=False),
        'skills': drf_serializers.CharField(required=False),
        'experience': drf_serializers.CharField(required=False),
        'education': drf_serializers.CharField(required=False),
    }),
    responses={200: inline_serializer('ResumeBuilderResponse', {
        'resume': drf_serializers.CharField(),
    })},
    summary='Generate an ATS-optimised resume from scratch (requires OPENAI_API_KEY)',
)
class ResumeBuilderView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from django.conf import settings
        api_key = getattr(settings, 'OPENAI_API_KEY', None)
        if not api_key:
            return Response({"error": "OPENAI_API_KEY not configured on server."}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        from openai import OpenAI
        client = OpenAI(api_key=api_key)

        full_name = request.data.get('full_name', '').strip()
        email = request.data.get('email', '').strip()
        phone = request.data.get('phone', '').strip()
        linkedin = request.data.get('linkedin', '').strip()
        target_role = request.data.get('target_role', '').strip()
        target_co = request.data.get('target_company', '').strip()
        skills = request.data.get('skills', '').strip()
        experience = request.data.get('experience', '').strip()
        education = request.data.get('education', '').strip()

        if not full_name or not target_role:
            return Response({"error": "full_name and target_role are required."}, status=status.HTTP_400_BAD_REQUEST)

        target_company_line = f"- Target Company: {target_co}" if target_co else ""

        prompt = f"""You are an expert resume writer and ATS optimization specialist.
Generate a professional, ATS-optimized resume in plain text format for the following candidate.
Make it polished, impactful, and tailored to the target role. Use strong action verbs.

Candidate Details:
- Name: {full_name}
- Email: {email}
- Phone: {phone}
- LinkedIn: {linkedin}
- Target Role: {target_role}
{target_company_line}
- Skills: {skills}
- Work Experience:
{experience}
- Education: {education}

Output the resume in the following sections:
1. Header (Name, Contact, LinkedIn)
2. Professional Summary (2-3 sentences, tailored to {target_role})
3. Technical Skills (well-organized)
4. Professional Experience (with bullet points using strong action verbs and quantified results where possible)
5. Education

Make it ATS-friendly by naturally incorporating key skills from the target role.
"""
        try:
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": prompt}],
                max_tokens=1500,
                temperature=0.7
            )
            generated = response.choices[0].message.content
            return Response({"resume": generated})
        except Exception as e:
            return Response({"error": f"AI generation failed: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


# ── Dashboard Stats (per-user) ────────────────────────────────────────────

@extend_schema(
    responses={200: inline_serializer('DashboardStatsResponse', {
        'total_resumes': drf_serializers.IntegerField(),
        'processed_resumes': drf_serializers.IntegerField(),
        'total_analyses': drf_serializers.IntegerField(),
        'total_jds': drf_serializers.IntegerField(),
        'average_ats_score': drf_serializers.FloatField(allow_null=True),
    })},
    summary='Per-user dashboard counters',
)
class DashboardStatsView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        user = request.user
        resumes = Resume.objects.filter(candidate=user)
        analyses = ATSAnalysis.objects.filter(resume__candidate=user)
        jds = JobDescription.objects.filter(user=user)

        avg_score = None
        if analyses.exists():
            from django.db.models import Avg
            avg_score = analyses.aggregate(avg=Avg('overall_score'))['avg']

        return Response({
            "total_resumes": resumes.count(),
            "processed_resumes": resumes.filter(is_processed=True).count(),
            "total_analyses": analyses.count(),
            "total_jds": jds.count(),
            "average_ats_score": round(avg_score, 1) if avg_score is not None else None,
        })
