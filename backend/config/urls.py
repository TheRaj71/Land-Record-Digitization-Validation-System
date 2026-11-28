from django.contrib import admin
from django.urls import include, path
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response


@api_view(["GET"])
@permission_classes([AllowAny])
def health_view(request):
    return Response({"status": "ok"})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/health/", health_view, name="api-health"),
    path("api/", include("accounts.urls")),
    path("api/", include("audit.urls")),
    path("api/", include("cases.urls")),
    path("api/", include("documents.urls")),
    path("api/", include("ai.urls")),
    path("api/", include("lands.urls")),
    path("api/", include("complaints.urls")),
]
