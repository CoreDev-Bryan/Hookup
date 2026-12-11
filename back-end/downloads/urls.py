from django.urls import path

from . import views

urlpatterns = [
    path("", views.MyFilesView.as_view(), name="my-files"),
    path("get/<str:signed>/", views.GetFileView.as_view(), name="file-get"),
    path("<str:token>/", views.FileInfoView.as_view(), name="file-info"),
    path("<str:token>/download/", views.StartDownloadView.as_view(), name="file-download"),
]
