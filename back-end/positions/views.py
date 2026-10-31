"""
API endpoints for positions and applications.

    GET  /api/positions/                 -> public  active positions (Careers page, landing page)
    GET  /api/positions/<id>/            -> public  one position
    GET  /api/positions/applications/    -> login   my applications (hiring progress, qualification test)
    POST /api/positions/applications/    -> login   the Apply form (multipart: resume file)
    POST /api/positions/applications/<id>/test-opened/  -> login  the applicant clicked "Start the test"
                                                           (logged as "Form opened" on the admin pages)
"""

from django.db.models import F
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Application, Position
from .serializers import ApplicationSerializer, PositionSerializer


class PositionListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        positions = Position.objects.filter(is_active=True)
        return Response(PositionSerializer(positions, many=True).data)


class PositionDetailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, pk):
        position = get_object_or_404(Position, pk=pk, is_active=True)
        return Response(PositionSerializer(position).data)


class ApplicationListView(APIView):
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get(self, request):
        applications = Application.objects.filter(user=request.user).select_related("position", "user")
        return Response(ApplicationSerializer(applications, many=True, context={"request": request}).data)

    def post(self, request):
        serializer = ApplicationSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        application = serializer.save()
        return Response(
            ApplicationSerializer(application, context={"request": request}).data, status=status.HTTP_201_CREATED
        )


class TestOpenedView(APIView):
    """Logs that the applicant opened their qualification test (the Google Form opens in a new tab)."""

    def post(self, request, pk):
        application = get_object_or_404(Application, pk=pk, user=request.user)
        Application.objects.filter(pk=application.pk).update(test_opened_count=F("test_opened_count") + 1)
        Application.objects.filter(pk=application.pk, test_opened_at__isnull=True).update(test_opened_at=timezone.now())
        return Response(status=status.HTTP_204_NO_CONTENT)
