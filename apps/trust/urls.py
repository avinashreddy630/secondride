from django.urls import path

from apps.trust.views import (
    AdminTrustDashboardView,
    CreateSellerReviewView,
    DashboardModerateReportView,
    ManageListingDocumentsView,
    ReplyToReviewView,
    ReportListingView,
    ReportUserView,
    SafetyTipsView,
    ServePrivateDocumentView,
    VerifyDocumentView,
)

app_name = "trust"

urlpatterns = [
    path("safety-tips/", SafetyTipsView.as_view(), name="safety_tips"),
    path("report/listing/<int:pk>/", ReportListingView.as_view(), name="report_listing"),
    path("report/user/<int:user_id>/", ReportUserView.as_view(), name="report_user"),
    path(
        "listings/<int:listing_id>/documents/",
        ManageListingDocumentsView.as_view(),
        name="manage_documents",
    ),
    path(
        "documents/<int:pk>/download/",
        ServePrivateDocumentView.as_view(),
        name="serve_document",
    ),
    path(
        "documents/<int:pk>/verify/",
        VerifyDocumentView.as_view(),
        name="verify_document",
    ),
    path(
        "listings/<int:listing_id>/review/",
        CreateSellerReviewView.as_view(),
        name="create_review",
    ),
    path("reviews/<int:pk>/reply/", ReplyToReviewView.as_view(), name="reply_review"),
    path("admin-dashboard/", AdminTrustDashboardView.as_view(), name="admin_dashboard"),
    path(
        "admin-dashboard/reports/<int:pk>/<str:action>/",
        DashboardModerateReportView.as_view(),
        name="moderate_report",
    ),
]
