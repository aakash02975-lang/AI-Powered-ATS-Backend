from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from .views import (
    RegisterView, UserProfileView,
    JobViewSet, ResumeViewSet,
    JobDescriptionViewSet, ATSAnalysisViewSet,
    AnalyticsView, ResumeBuilderView, DashboardStatsView
)

router = DefaultRouter()
router.register(r'jobs', JobViewSet, basename='job')
router.register(r'resumes', ResumeViewSet, basename='resume')
router.register(r'job-descriptions', JobDescriptionViewSet, basename='jobdescription')
router.register(r'ats-analyses', ATSAnalysisViewSet, basename='atsanalysis')

urlpatterns = [
    # ── Authentication ─────────────────────────────────────────────────────
    path('auth/register/', RegisterView.as_view(), name='auth_register'),
    path('auth/login/', TokenObtainPairView.as_view(), name='token_obtain_pair'),
    path('auth/refresh/', TokenRefreshView.as_view(), name='token_refresh'),
    path('auth/me/', UserProfileView.as_view(), name='auth_me'),

    # ── Application Endpoints ──────────────────────────────────────────────
    path('analytics/', AnalyticsView.as_view(), name='analytics'),
    path('resume-builder/', ResumeBuilderView.as_view(), name='resume_builder'),
    path('dashboard/stats/', DashboardStatsView.as_view(), name='dashboard_stats'),

    # ── Router-based ViewSets ──────────────────────────────────────────────
    path('', include(router.urls)),
]
